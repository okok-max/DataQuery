"""Independent business-document RAG using BGE embeddings and pgvector."""
from .config import BusinessKnowledgeConfig
from .chunking import KnowledgeChunk, load_chunks, write_chunks
from .store import KnowledgeHit, PgVectorKnowledgeStore

__all__ = ['BusinessKnowledgeConfig', 'KnowledgeChunk', 'KnowledgeHit', 'PgVectorKnowledgeStore', 'load_chunks', 'write_chunks']
