"""Cosine-similarity search over pgvector, returning chunks with their provenance."""

from dataclasses import dataclass

from app.db import Database
from app.guardrails.injection import detect_injection
from app.rag.embeddings import Embedder, to_pgvector


@dataclass(frozen=True)
class RetrievedChunk:
    id: int
    source: str
    title: str
    section: str
    content: str
    similarity: float


class Retriever:
    def __init__(self, db: Database, embedder: Embedder, *, top_k: int, min_similarity: float) -> None:
        self._db = db
        self._embedder = embedder
        self._top_k = top_k
        self._min_similarity = min_similarity

    async def search(self, query: str) -> list[RetrievedChunk]:
        [vector] = await self._embedder.embed([query])
        pool = await self._db.pool()
        rows = await pool.fetch(
            "SELECT id, content, source, section, metadata->>'title' AS title, "
            "       1 - (embedding <=> $1::vector) AS similarity "
            "FROM policy_chunks WHERE metadata->>'embedding_model' = $3 "
            "ORDER BY embedding <=> $1::vector LIMIT $2",
            to_pgvector(vector),
            self._top_k,
            self._embedder.name,
        )
        return [
            RetrievedChunk(
                id=row["id"],
                source=row["source"],
                title=row["title"],
                section=row["section"],
                content=row["content"],
                similarity=float(row["similarity"]),
            )
            for row in rows
            # Screen again at read time: a row could have been written by something else.
            if row["similarity"] >= self._min_similarity and not detect_injection(row["content"])
        ]

    async def chunk_count(self) -> int:
        pool = await self._db.pool()
        return await pool.fetchval(
            "SELECT count(*) FROM policy_chunks WHERE metadata->>'embedding_model' = $1", self._embedder.name
        )
