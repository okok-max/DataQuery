"""Use the existing BGE-M3 endpoint through its OpenAI-compatible protocol."""
import math
from .config import BusinessKnowledgeConfig

#调用 BGE-M3 的向量接口，把多段文本转换为向量，并检查返回的向量是否有效。
class BgeEmbedder:
    def __init__(self, config: BusinessKnowledgeConfig):
        self.config = config

    async def embed(self, texts: list[str]) -> list[list[float]]:
        from openai import AsyncOpenAI
        if not self.config.api_key:
            raise ValueError('Business embedding API key is not configured')
        if not texts or any(not text.strip() for text in texts):
            raise ValueError('Embedding input cannot be empty')
        async with AsyncOpenAI(api_key=self.config.api_key, base_url=self.config.base_url,
                               timeout=45.0, max_retries=2) as client:
            # BGE-M3 has a fixed output dimension; do not send the unsupported
            # `dimensions` argument to SiliconFlow's BGE endpoint.
            response = await client.embeddings.create(model=self.config.model, input=texts, encoding_format='float')
        items = sorted(response.data, key=lambda item: item.index)
        if [item.index for item in items] != list(range(len(texts))):
            raise ValueError('Embedding response indexes do not match input')
        vectors = [item.embedding for item in items]
        for vector in vectors:
            if len(vector) != self.config.dimensions or any(not math.isfinite(v) for v in vector) or not any(vector):
                raise ValueError('Embedding response has wrong dimension or invalid values')
        return vectors
