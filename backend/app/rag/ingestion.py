"""Load, chunk, screen, embed and store the policy documents.

    python -m app.rag.ingestion            # re-index only if documents or embedding model changed
    python -m app.rag.ingestion --force    # always re-index
"""

import argparse
import asyncio
import hashlib
import json
import logging
from pathlib import Path

from app.db import Database
from app.guardrails.injection import detect_injection
from app.rag.chunking import Chunk, chunk_markdown
from app.rag.embeddings import Embedder, to_pgvector

logger = logging.getLogger(__name__)
_INGESTION_LOCK = 727_001  # arbitrary advisory-lock key


def load_chunks(policy_dir: Path) -> list[Chunk]:
    """Chunk every Markdown file, quarantining any chunk that reads like an instruction to the model."""
    documents = sorted(policy_dir.glob("*.md"))
    if not documents:
        raise FileNotFoundError(f"no policy documents in {policy_dir}")
    accepted: list[Chunk] = []
    for path in documents:
        for chunk in chunk_markdown(path.read_text(encoding="utf-8"), path.name):
            rule = detect_injection(chunk.content) or detect_injection(chunk.section)
            if rule:
                logger.warning("quarantined chunk %s / %s", chunk.source, chunk.section, extra={"rule": rule})
                continue
            accepted.append(chunk)
    return accepted


def _fingerprint(chunks: list[Chunk], model: str) -> str:
    digest = hashlib.sha256(model.encode())
    for chunk in chunks:
        digest.update(f"\x00{chunk.source}\x00{chunk.section}\x00{chunk.content}".encode())
    return digest.hexdigest()


async def ingest(db: Database, embedder: Embedder, policy_dir: Path, *, force: bool = False) -> int:
    """Replace the index atomically when needed. Returns the number of stored chunks."""
    chunks = load_chunks(policy_dir)
    fingerprint = _fingerprint(chunks, embedder.name)
    pool = await db.pool()
    async with pool.acquire() as connection, connection.transaction():
        await connection.execute("SELECT pg_advisory_xact_lock($1)", _INGESTION_LOCK)
        stored = await connection.fetchrow(
            "SELECT count(*) AS total, count(*) FILTER (WHERE metadata->>'fingerprint' = $1) AS current "
            "FROM policy_chunks",
            fingerprint,
        )
        if not force and stored["total"] == stored["current"] == len(chunks):
            logger.info("policy index already current (%d chunks)", len(chunks))
            return len(chunks)

        vectors = await embedder.embed([chunk.embedding_text for chunk in chunks])
        await connection.execute("DELETE FROM policy_chunks")
        await connection.executemany(
            "INSERT INTO policy_chunks (content, embedding, source, section, metadata) "
            "VALUES ($1, $2::vector, $3, $4, $5::jsonb)",
            [
                (
                    chunk.content,
                    to_pgvector(vector),
                    chunk.source,
                    chunk.section,
                    json.dumps(
                        {
                            "title": chunk.title,
                            "chunk_index": chunk.chunk_index,
                            "embedding_model": embedder.name,
                            "fingerprint": fingerprint,
                        }
                    ),
                )
                for chunk, vector in zip(chunks, vectors, strict=True)
            ],
        )
    logger.info("indexed %d policy chunks with %s", len(chunks), embedder.name)
    return len(chunks)


async def _main(force: bool) -> None:
    from app.config import get_settings
    from app.logging_config import configure_logging
    from app.services.factory import build_embedder, build_openai_client

    configure_logging()
    settings = get_settings()
    client = build_openai_client(settings) if settings.use_openai else None
    db = Database(settings.database_url.get_secret_value())
    try:
        count = await ingest(db, build_embedder(settings, client), settings.policy_dir, force=force)
        print(f"{count} chunks indexed")
    finally:
        await db.close()


def cli() -> None:
    parser = argparse.ArgumentParser(description="Index the HR/IT policy documents into pgvector.")
    parser.add_argument("--force", action="store_true", help="re-embed even if nothing changed")
    asyncio.run(_main(parser.parse_args().force))


if __name__ == "__main__":
    cli()
