"""Dedicated pgvector table; no Mem0 or schema-memory rows are modified."""
import asyncio
import math
from dataclasses import dataclass, replace
from typing import Any

from .chunking import KnowledgeChunk
from .config import BusinessKnowledgeConfig
from .embedding import BgeEmbedder
from .lexical import LEXICAL_VERSION, identifier_terms, index_terms, keyword_terms


@dataclass
class KnowledgeHit:
    id: str
    document_id: str
    title: str
    content: str
    metadata: dict[str, Any]
    similarity: float
    rrf_score: float = 0.0
    retrieval_sources: tuple[str, ...] = ()
    vector_rank: int | None = None
    keyword_rank: int | None = None
    keyword_score: float = 0.0


def fuse_rrf(vector_hits, keyword_hits, *, rank_constant=60):
    """Fuse ranks, not incompatible cosine/lexical scores; deduplicate by chunk."""
    fused = {}
    for channel, hits in (('vector', vector_hits), ('keyword', keyword_hits)):
        seen = set()
        for rank, hit in enumerate(hits, start=1):
            if hit.id in seen:
                continue
            seen.add(hit.id)
            previous = fused.get(hit.id, replace(hit))
            fused[hit.id] = replace(
                previous,
                rrf_score=previous.rrf_score + 1.0 / (rank_constant + rank),
                retrieval_sources=(*previous.retrieval_sources, channel),
                vector_rank=rank if channel == 'vector' else previous.vector_rank,
                keyword_rank=rank if channel == 'keyword' else previous.keyword_rank,
                keyword_score=hit.keyword_score if channel == 'keyword' else previous.keyword_score,
            )
    return sorted(fused.values(), key=lambda hit: (-hit.rrf_score, hit.id))


class PgVectorKnowledgeStore:
    def __init__(self, config: BusinessKnowledgeConfig, embedder=None):
        self.config = config
        self.embedder = embedder or BgeEmbedder(config)

    def _connect(self, readonly=False):
        import psycopg2
        conn = psycopg2.connect(host=self.config.host, port=self.config.port,
            dbname=self.config.database, user=self.config.username, password=self.config.password,
            connect_timeout=5, options='-c statement_timeout=10000 -c lock_timeout=5000')
        conn.set_session(readonly=readonly)
        return conn

    def _table(self):
        from psycopg2 import sql
        return sql.Identifier('public', self.config.table)

    def _initialize(self):
        from psycopg2 import sql
        conn = self._connect()
        try:
            with conn, conn.cursor() as cur:  #准备知识库需要的数据库扩展和数据表，并检查已有数据是否与当前向量配置兼容。
                cur.execute('CREATE EXTENSION IF NOT EXISTS vector')  #在当前连接的数据库中启用 pgvector：
                cur.execute(sql.SQL('''CREATE TABLE IF NOT EXISTS {} (
                    namespace text NOT NULL, chunk_id text NOT NULL, document_id text NOT NULL,
                    title text NOT NULL, content text NOT NULL, content_hash text NOT NULL,
                    metadata jsonb NOT NULL, allowed_groups text[] NOT NULL,
                    embedding vector({}) NOT NULL, embedding_fingerprint text NOT NULL,
                    active boolean NOT NULL DEFAULT true,
                    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(namespace, chunk_id))''').format(self._table(), sql.Literal(self.config.dimensions)))
                cur.execute('''SELECT format_type(a.atttypid,a.atttypmod) FROM pg_attribute a
                    WHERE a.attrelid=to_regclass(%s) AND a.attname='embedding' AND NOT a.attisdropped''',
                    ('public.' + self.config.table,))
                if cur.fetchone()[0] != f'vector({self.config.dimensions})':
                    raise ValueError('Existing business index has a different embedding dimension; use a new table')
                cur.execute(sql.SQL('SELECT DISTINCT embedding_fingerprint FROM {} WHERE namespace=%s').format(self._table()), (self.config.namespace,))
                if any(row[0] != self.config.fingerprint for row in cur.fetchall()):
                    raise ValueError('Business namespace uses another embedding model; use a new namespace')
                # Additive, rerunnable migration. Existing vectors and content
                # hashes are unchanged: backfill only the new lexical columns.
                cur.execute(sql.SQL('''ALTER TABLE {}
                    ADD COLUMN IF NOT EXISTS search_terms text[] NOT NULL DEFAULT '{{}}',
                    ADD COLUMN IF NOT EXISTS field_terms text[] NOT NULL DEFAULT '{{}}',
                    ADD COLUMN IF NOT EXISTS lexical_version integer NOT NULL DEFAULT 0''').format(self._table()))
                cur.execute(sql.SQL('''SELECT chunk_id,title,content,metadata FROM {}
                    WHERE namespace=%s AND embedding_fingerprint=%s AND lexical_version<>%s''').format(self._table()),
                    (self.config.namespace, self.config.fingerprint, LEXICAL_VERSION))
                for chunk_id, title, content, metadata in cur.fetchall():
                    terms, fields = index_terms(title, content, metadata)
                    cur.execute(sql.SQL('''UPDATE {} SET search_terms=%s,field_terms=%s,lexical_version=%s
                        WHERE namespace=%s AND chunk_id=%s''').format(self._table()),
                        (terms, fields, LEXICAL_VERSION, self.config.namespace, chunk_id))
                for column, suffix in (('search_terms', '_kw_gin'), ('field_terms', '_field_gin')):
                    cur.execute(sql.SQL('CREATE INDEX IF NOT EXISTS {} ON {} USING gin ({})').format(
                        sql.Identifier(self.config.table + suffix), self._table(), sql.Identifier(column)))
        finally:
            conn.close()

    def _existing_hashes(self):  #读取数据库中已有知识片段的编号和内容哈希，返回一个字典，供后续判断哪些片段需要更新。
        from psycopg2 import sql
        conn = self._connect(readonly=True)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(sql.SQL('SELECT chunk_id,content_hash FROM {} WHERE namespace=%s AND active AND embedding_fingerprint=%s').format(self._table()), (self.config.namespace,self.config.fingerprint))
                return dict(cur.fetchall())  #将查询结果转换为字典
        finally:
            conn.close()

    def _vector(self, values):
        if len(values) != self.config.dimensions or not all(math.isfinite(v) for v in values) or not any(values):
            raise ValueError('Invalid vector supplied to business index')
        return '[' + ','.join(str(float(v)) for v in values) + ']'

    #将新增或变化的知识片段及其向量写入数据库，并停用源资料中已经移除的片段
    def _save(self, changed, vectors, all_ids):
        from psycopg2 import sql
        from psycopg2.extras import Json
        conn = self._connect()
        try:
            with conn, conn.cursor() as cur:
                for chunk, vector in zip(changed, vectors):
                    terms, fields = index_terms(chunk.title, chunk.content, chunk.metadata)
                    cur.execute(sql.SQL('''INSERT INTO {} (namespace,chunk_id,document_id,title,content,
                        content_hash,metadata,allowed_groups,embedding,embedding_fingerprint,
                        search_terms,field_terms,lexical_version)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::vector,%s,%s,%s,%s)
                        ON CONFLICT(namespace,chunk_id) DO UPDATE SET
                        document_id=EXCLUDED.document_id,title=EXCLUDED.title,content=EXCLUDED.content,
                        content_hash=EXCLUDED.content_hash,metadata=EXCLUDED.metadata,
                        allowed_groups=EXCLUDED.allowed_groups,embedding=EXCLUDED.embedding,
                        embedding_fingerprint=EXCLUDED.embedding_fingerprint,
                        search_terms=EXCLUDED.search_terms,field_terms=EXCLUDED.field_terms,
                        lexical_version=EXCLUDED.lexical_version,active=true,updated_at=CURRENT_TIMESTAMP''').format(self._table()),
                        (self.config.namespace,chunk.id,chunk.document_id,chunk.title,chunk.content,chunk.content_hash,
                         Json(chunk.metadata),sorted(set(chunk.metadata['allowed_groups'])),self._vector(vector),self.config.fingerprint,
                         terms,fields,LEXICAL_VERSION))
                # Indexing a complete source deactivates removed chunks atomically,
                # keeping their contents recoverable instead of deleting rows.
                cur.execute(sql.SQL('UPDATE {} SET active=false,updated_at=CURRENT_TIMESTAMP WHERE namespace=%s AND active AND NOT(chunk_id=ANY(%s))').format(self._table()), (self.config.namespace,all_ids))
                return cur.rowcount
        finally:
            conn.close()

    #是知识库入库的总调度方法：检查片段、找出变化、分批向量化，最后统一保存到 pgvector。
    async def index(self, chunks: list[KnowledgeChunk], batch_size=8):
        if not 1 <= batch_size <= 32:
            raise ValueError('Embedding batch size must be between 1 and 32')
        if not chunks or len({c.id for c in chunks}) != len(chunks):
            raise ValueError('Index requires a non-empty set of unique chunks')
        for chunk in chunks:
            if not chunk.metadata.get('allowed_groups'):
                raise ValueError('Business index requires explicit document access groups')
        await asyncio.to_thread(self._initialize)  #在线程中初始化数据库存储
        existing = await asyncio.to_thread(self._existing_hashes)  #读取已有片段的哈希
        #这个字典用于判断新片段是否需要重新处理
        changed = [chunk for chunk in chunks if existing.get(chunk.id) != chunk.content_hash]
        vectors = []
        for start in range(0, len(changed), batch_size):  #分批处理变化片段
            batch = changed[start:start+batch_size]
            result = await self.embedder.embed([chunk.content for chunk in batch])
            if len(result) != len(batch):
                raise ValueError('Embedding batch count mismatch')
            vectors.extend(result)  #将这批向量逐个加入总列表。
        # No index contents are replaced unless every embedding batch succeeds.
        #全部向量生成成功后，统一保存
        deactivated = await asyncio.to_thread(self._save, changed, vectors, [c.id for c in chunks])
        return {'namespace':self.config.namespace,'table':self.config.table,'chunks':len(chunks),
                'embedded':len(changed),'unchanged':len(chunks)-len(changed),'deactivated':deactivated,
                'model':self.config.model,'dimensions':self.config.dimensions}

    #这三个方法组成了知识库的检索流程：先检查用户是否有可访问的知识，再将问题向量化，最后检索相似片段并筛选结果。
    def _has_access(self, groups):
        from psycopg2 import sql
        conn = self._connect(readonly=True)
        try:
            with conn, conn.cursor() as cur:  #&& 是 PostgreSQL 的数组重叠运算符，判断两个数组是否至少有一个相同元素。
                cur.execute(sql.SQL('SELECT EXISTS(SELECT 1 FROM {} WHERE namespace=%s AND embedding_fingerprint=%s AND active AND allowed_groups && %s::text[])').format(self._table()), (self.config.namespace,self.config.fingerprint,groups))
                return cur.fetchone()[0]
        finally:
            conn.close()

    #在有权限的知识中进行向量检索
    def _search(self, vector, groups, limit):
        from psycopg2 import sql
        conn = self._connect(readonly=True)
        try:
            with conn, conn.cursor() as cur:  #是 pgvector 的余弦距离运算符，用于比较：数据库中知识片段的向量 ↔ 用户问题的向量
                cur.execute(sql.SQL('''SELECT chunk_id,document_id,title,content,metadata,
                    1-(embedding <=> %s::vector) AS similarity FROM {}
                    WHERE namespace=%s AND embedding_fingerprint=%s AND active AND allowed_groups && %s::text[]
                    ORDER BY embedding <=> %s::vector,chunk_id LIMIT %s''').format(self._table()),
                    (self._vector(vector),self.config.namespace,self.config.fingerprint,groups,self._vector(vector),limit))
                return [KnowledgeHit(*row) for row in cur.fetchall()]
        finally:
            conn.close()

    def _search_keywords(self, query, vector, groups, limit):
        from psycopg2 import sql
        terms, fields = keyword_terms(query), identifier_terms(query)
        if not terms:
            return []
        conn = self._connect(readonly=True)
        try:
            with conn, conn.cursor() as cur:
                # GIN array overlap supplies candidates. Exact field/table names
                # carry extra lexical weight, never an artificial cosine score.
                cur.execute(sql.SQL('''SELECT chunk_id,document_id,title,content,metadata,
                    1-(embedding <=> %s::vector) AS similarity,
                    (SELECT COUNT(*) FROM unnest(field_terms) term WHERE term=ANY(%s::text[]))*4.0
                    + (SELECT COUNT(*) FROM unnest(search_terms) term WHERE term=ANY(%s::text[]))::float
                      / sqrt(GREATEST(cardinality(search_terms),1)) AS keyword_score
                    FROM {} WHERE namespace=%s AND embedding_fingerprint=%s AND active
                      AND allowed_groups && %s::text[] AND lexical_version=%s
                      AND (search_terms && %s::text[] OR field_terms && %s::text[])
                    ORDER BY keyword_score DESC,chunk_id LIMIT %s''').format(self._table()),
                    (self._vector(vector), fields, terms, self.config.namespace, self.config.fingerprint,
                     groups, LEXICAL_VERSION, terms, fields, limit))
                return [KnowledgeHit(*row[:6], keyword_score=float(row[6])) for row in cur.fetchall()]
        finally:
            conn.close()

    #这部分实现的是带用户组权限过滤的向量检索
    async def search(self, query: str, groups: list[str]) -> list[KnowledgeHit]:
        groups = sorted({g.strip() for g in groups if isinstance(g,str) and g.strip()})
        if not query.strip() or not groups:
            return []
        if not await asyncio.to_thread(self._has_access, groups):
            return []
        vector = (await self.embedder.embed([query]))[0]
        vector_hits, keyword_hits = await asyncio.gather(
            asyncio.to_thread(self._search, vector, groups, self.config.top_k*4),
            asyncio.to_thread(self._search_keywords, query, vector, groups, self.config.top_k*4),
        )
        # Only cosine candidates use a cosine threshold. Exact lexical matches
        # must survive even if semantic similarity is below that threshold.
        vector_hits = [hit for hit in vector_hits if hit.similarity >= self.config.min_similarity]
        candidates = fuse_rrf(vector_hits, keyword_hits, rank_constant=self.config.rrf_k)
        hits, families = [], {}
        for hit in candidates:
            family = hit.metadata.get('definition_id') or hit.document_id
            if families.get(family,0) >= 2:
                continue
            families[family] = families.get(family,0)+1
            hits.append(hit)
            if len(hits) == self.config.top_k:
                break
        return hits

    def _status(self):
        from psycopg2 import sql
        conn = self._connect(readonly=True)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(sql.SQL('''SELECT COUNT(*),COUNT(*) FILTER(WHERE active),COUNT(DISTINCT document_id),
                    MIN(vector_dims(embedding)),MAX(vector_dims(embedding)),
                    COUNT(*) FILTER(WHERE active AND lexical_version=%s) FROM {}
                    WHERE namespace=%s AND embedding_fingerprint=%s''').format(self._table()),
                    (LEXICAL_VERSION,self.config.namespace,self.config.fingerprint))
                rows,active,docs,minimum,maximum,lexical=cur.fetchone()
                return dict(table=self.config.table,namespace=self.config.namespace,rows=rows,active_chunks=active,
                            documents=docs,min_dimensions=minimum,max_dimensions=maximum,model=self.config.model,
                            retrieval_mode='hybrid_rrf',lexical_indexed_chunks=lexical,
                            lexical_version=LEXICAL_VERSION,rrf_k=self.config.rrf_k)
        finally:
            conn.close()

    async def status(self):
        return await asyncio.to_thread(self._status)
