"""Split reviewed-source JSONL at semantic headings, never inside SQL or tables."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from typing import Any


@dataclass
class KnowledgeChunk:
    id: str
    document_id: str
    title: str
    content: str
    metadata: dict[str, Any]

    @property
    def content_hash(self) -> str:#像访问字段一样获取计算结果
        # ACL, provenance or review changes must also invalidate the stored row.
        payload = json.dumps([self.title, self.content, self.metadata], sort_keys=True, ensure_ascii=False)
        #将标题、正文、元数据转换为 JSON 字符串
        return hashlib.sha256(payload.encode()).hexdigest()#计算 SHA-256 内容指纹

    def as_dict(self):
        return {**self.__dict__, 'content_hash': self.content_hash}


def _sections(text: str):
    current_title, lines, fenced = '', [], False
    for line in text.splitlines():
        if line.startswith('```'):
            fenced = not fenced
        if not fenced and line.startswith('## '):
            if current_title:
                yield current_title, '\n'.join(lines).strip()
            current_title, lines = line[3:].strip(), []
        elif current_title:
            lines.append(line)
    if current_title:
        yield current_title, '\n'.join(lines).strip()

#读取知识库文件，检查每条知识记录，将内容按章节切分，最后生成一组 KnowledgeChunk 对象。
def load_chunks(source: Path, max_chars: int = 4000) -> list[KnowledgeChunk]:
    records = [json.loads(line) for line in source.read_text(encoding='utf-8').splitlines() if line.strip()]
    chunks, document_ids = [], set()
    for record in records:
        document_id = record['id']
        if document_id in document_ids:#读取文件中的知识记录
            raise ValueError(f'Duplicate knowledge document ID: {document_id}')
        document_ids.add(document_id)
        metadata = dict(record['metadata'])
        groups = metadata.get('allowed_groups')
        if not isinstance(groups, list) or not groups or any(not isinstance(g, str) or not g.strip() for g in groups):
            raise ValueError(f'Explicit non-empty allowed_groups required: {document_id}')
        title = record['title']
        prefix = (f'业务主题：{title}\n业务域：{metadata.get("domain", "shared")}\n'
                  f'适用数据库：{metadata.get("database", "adventureworks")} / {metadata.get("dialect", "postgres")}\n'
                  f'别名：{"、".join(metadata.get("aliases", []))}\n'
                  f'版本：{metadata.get("version", "unknown")}；审核状态：{metadata.get("review_status", "draft")}\n'
                  '本资料包含待确认口径；不得将示例约定当作已批准政策。\n')
        if metadata.get('knowledge_type') == 'sql_example':
            parts = [('完整 SQL 示例及适用口径', record['content'])]
        else:
            parts = []
            for heading, body in _sections(record['content']):
                if heading in {'SQL 示例与验证状态', '证据与维护'}:
                    break
                if body:
                    parts.append((heading, body))
        if not parts:
            raise ValueError(f'No semantic sections found: {document_id}')
        for heading, body in parts:
            content = prefix + f'\n## {heading}\n{body}'
            if len(content) > max_chars:
                raise ValueError(f'Knowledge section exceeds {max_chars} characters; split it by meaning: {document_id}/{heading}')
            if content.count('```') % 2:
                raise ValueError(f'Unclosed code block: {document_id}/{heading}')
            suffix = hashlib.sha256(heading.encode()).hexdigest()[:12]
            chunks.append(KnowledgeChunk(
                id=f'{document_id}:{suffix}', document_id=document_id, title=f'{title} / {heading}',
                content=content, metadata={**metadata, 'section': heading, 'chunking_version': 1},
            ))
    if len({c.id for c in chunks}) != len(chunks):
        raise ValueError('Repeated heading produces duplicate chunk ID')
    return chunks


def write_chunks(chunks: list[KnowledgeChunk], target: Path):
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(''.join(json.dumps(c.as_dict(), ensure_ascii=False) + '\n' for c in chunks), encoding='utf-8')
