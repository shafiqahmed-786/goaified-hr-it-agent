#!/usr/bin/env python
"""Re-index the policy documents into pgvector.

    python scripts/ingest_policies.py [--force]

In Docker: docker compose exec backend python -m app.rag.ingestion --force
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.rag.ingestion import cli  # noqa: E402

if __name__ == "__main__":
    cli()
