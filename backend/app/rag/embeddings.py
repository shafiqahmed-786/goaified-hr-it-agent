"""Embedding providers. Vectors from different models are never mixed (see ingestion).

Groq has no embeddings API, so Groq mode uses HashingEmbedder (deterministic lexical pgvector
retrieval) alongside Groq chat. OpenAI mode uses OpenAIEmbedder with text-embedding-3-small.
"""

import hashlib
import math
from typing import Protocol

from openai import AsyncOpenAI

from app.rag.text import terms

DIMENSIONS = 1536


class Embedder(Protocol):
    name: str
    default_min_similarity: float

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class OpenAIEmbedder:
    default_min_similarity = 0.2

    def __init__(self, client: AsyncOpenAI, model: str) -> None:
        self._client = client
        self.name = model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        response = await self._client.embeddings.create(model=self.name, input=texts)
        vectors = [item.embedding for item in response.data]
        if any(len(vector) != DIMENSIONS for vector in vectors):
            raise ValueError(f"{self.name} must return {DIMENSIONS}-dimensional vectors")
        return vectors


class HashingEmbedder:
    """Deterministic feature-hashed bag of words for offline mode and tests.

    It matches vocabulary, not meaning. It exists so the pgvector path can run without an API key.
    """

    name = "offline-lexical-hashing-v1"
    default_min_similarity = 0.05

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        words = terms(text)
        vector = [0.0] * DIMENSIONS
        features = [(word, 1.0) for word in words]
        features += [(f"{first} {second}", 0.5) for first, second in zip(words, words[1:])]
        for feature, weight in features:
            digest = hashlib.sha256(feature.encode()).digest()
            vector[int.from_bytes(digest[:4], "big") % DIMENSIONS] += weight if digest[4] % 2 else -weight
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            vector[0], norm = 1.0, 1.0  # pgvector cosine distance is undefined for a zero vector
        return [value / norm for value in vector]


def to_pgvector(vector: list[float]) -> str:
    return "[" + ",".join(f"{value:.8f}" for value in vector) + "]"
