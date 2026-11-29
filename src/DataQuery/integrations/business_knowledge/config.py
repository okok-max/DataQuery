"""Configuration for a separate, versioned business-knowledge index."""
from dataclasses import dataclass, field
import hashlib
import os
import re


def _env(*names: str, default: str = '') -> str:
    return next((os.environ[name] for name in names if os.environ.get(name)), default)


def env_enabled(name: str = 'BUSINESS_KNOWLEDGE_ENABLED', default: bool = True) -> bool:
    value = os.getenv(name)
    return default if value is None else value.strip().lower() in {'1', 'true', 'yes', 'on'}


@dataclass(frozen=True)
class BusinessKnowledgeConfig:
    model: str = 'BAAI/bge-m3'
    dimensions: int = 1024
    base_url: str = 'https://api.siliconflow.cn/v1'
    api_key: str = field(default='', repr=False)
    host: str = 'localhost'
    port: int = 5432
    database: str = 'mem0'
    username: str = 'postgres'
    password: str = field(default='', repr=False)
    table: str = 'querymind_business_knowledge'
    namespace: str = 'adventureworks'
    top_k: int = 4
    min_similarity: float = 0.40
    max_context_chars: int = 6500
    rrf_k: int = 60

    def __post_init__(self):
        if not re.fullmatch(r'[a-z_][a-z0-9_]{0,50}', self.table):
            raise ValueError('Business knowledge table must be a simple lowercase identifier')
        if not 1 <= self.dimensions <= 2000:
            raise ValueError('Unsupported business embedding dimension')
        if not 1 <= self.top_k <= 10 or not 0 <= self.min_similarity <= 1:
            raise ValueError('Invalid business retrieval limits')
        if self.max_context_chars < 500:
            raise ValueError('Business context budget must be at least 500 characters')
        if not 1 <= self.rrf_k <= 1000:
            raise ValueError('Business RRF rank constant must be between 1 and 1000')

    @property
    def fingerprint(self) -> str:
        value = f'{self.base_url.rstrip("/")}|{self.model}|{self.dimensions}'
        return hashlib.sha256(value.encode()).hexdigest()

    @classmethod
    def from_env(cls):
        return cls(
            model=_env('BUSINESS_KNOWLEDGE_EMBEDDING_MODEL', 'EMBEDDING_MODEL', 'MEM0_EMBEDDER_MODEL', default='BAAI/bge-m3'),
            dimensions=int(_env('BUSINESS_KNOWLEDGE_EMBEDDING_DIM', 'EMBEDDING_DIM', 'MEM0_EMBEDDING_DIM', default='1024')),
            base_url=_env('BUSINESS_KNOWLEDGE_EMBEDDING_BASE_URL', 'EMBEDDING_BASE_URL', 'MEM0_EMBEDDER_BASE_URL', default='https://api.siliconflow.cn/v1'),
            api_key=_env('BUSINESS_KNOWLEDGE_EMBEDDING_API_KEY', 'EMBEDDING_API_KEY', 'OPENAI_API_KEY'),
            host=_env('BUSINESS_KNOWLEDGE_PG_HOST', 'PGVECTOR_HOST', 'MEM0_PGVECTOR_HOST', default='localhost'),
            port=int(_env('BUSINESS_KNOWLEDGE_PG_PORT', 'PGVECTOR_PORT', 'MEM0_PGVECTOR_PORT', default='5432')),
            database=_env('BUSINESS_KNOWLEDGE_PG_DATABASE', 'PGVECTOR_DATABASE', 'MEM0_PGVECTOR_DATABASE', default='mem0'),
            username=_env('BUSINESS_KNOWLEDGE_PG_USER', 'PGVECTOR_USERNAME', 'MEM0_PGVECTOR_USERNAME', default='postgres'),
            password=_env('BUSINESS_KNOWLEDGE_PG_PASSWORD', 'PGVECTOR_PASSWORD', 'MEM0_PGVECTOR_PASSWORD'),
            table=_env('BUSINESS_KNOWLEDGE_TABLE', default='querymind_business_knowledge'),
            namespace=_env('BUSINESS_KNOWLEDGE_NAMESPACE', default='adventureworks'),
            top_k=int(_env('BUSINESS_KNOWLEDGE_TOP_K', default='4')),
            min_similarity=float(_env('BUSINESS_KNOWLEDGE_MIN_SIMILARITY', default='0.40')),
            max_context_chars=int(_env('BUSINESS_KNOWLEDGE_MAX_CONTEXT_CHARS', default='6500')),
            rrf_k=int(_env('BUSINESS_KNOWLEDGE_RRF_K', default='60')),
        )
