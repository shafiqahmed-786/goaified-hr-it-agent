"""Real PostgreSQL + pgvector and a real MCP server process, one fresh database per test module.

TEST_ADMIN_DATABASE_URL must point at a superuser connection (CREATE DATABASE, CREATE ROLE).
"""

import asyncio
import os
import secrets
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import httpx2
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[3]
ADMIN_URL = os.environ.get("TEST_ADMIN_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/postgres")
PASSWORDS = {
    "hr_agent": os.environ.get("AGENT_DB_PASSWORD", "local-agent-only"),
    "hr_mcp": os.environ.get("MCP_DB_PASSWORD", "local-mcp-only"),
}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "integration" in item.path.parts:
            item.add_marker(pytest.mark.integration)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _url(database: str, user: str | None = None) -> str:
    parts = urlsplit(ADMIN_URL)
    netloc = parts.netloc
    if user:
        netloc = f"{user}:{PASSWORDS[user]}@{netloc.rsplit('@', 1)[-1]}"
    return urlunsplit((parts.scheme, netloc, f"/{database}", parts.query, ""))


@dataclass
class ScratchDatabase:
    name: str

    def url(self, user: str | None = None) -> str:
        return _url(self.name, user)

    def query(self, sql: str, *args: object, user: str | None = None) -> list[asyncpg.Record]:
        async def run() -> list[asyncpg.Record]:
            connection = await asyncpg.connect(self.url(user))
            try:
                return await connection.fetch(sql, *args)
            finally:
                await connection.close()

        return asyncio.run(run())


async def _create_database(name: str) -> None:
    admin = await asyncpg.connect(ADMIN_URL)
    try:
        for role, password in PASSWORDS.items():
            if not await admin.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", role):
                literal = await admin.fetchval("SELECT quote_literal($1::text)", password)
                await admin.execute(f"CREATE ROLE {role} LOGIN PASSWORD {literal}")
        await admin.execute(f'CREATE DATABASE "{name}"')
    finally:
        await admin.close()
    connection = await asyncpg.connect(_url(name))
    try:
        for script in ("init.sql", "seed.sql", "grants.sql"):
            await connection.execute((ROOT / "database" / script).read_text())
    finally:
        await connection.close()


async def _drop_database(name: str) -> None:
    admin = await asyncpg.connect(ADMIN_URL)
    try:
        await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    finally:
        await admin.close()


@pytest.fixture(scope="module")
def database() -> Iterator[ScratchDatabase]:
    name = f"helpdesk_test_{secrets.token_hex(4)}"
    asyncio.run(_create_database(name))
    yield ScratchDatabase(name)
    asyncio.run(_drop_database(name))


@dataclass
class McpServer:
    url: str
    token: str


@pytest.fixture(scope="module")
def mcp_server(database: ScratchDatabase, tmp_path_factory: pytest.TempPathFactory) -> Iterator[McpServer]:
    port, token = free_port(), secrets.token_urlsafe(16)
    log = tmp_path_factory.mktemp("mcp") / "server.log"
    environment = os.environ | {
        "MCP_DATABASE_URL": database.url("hr_mcp"),
        "MCP_AUTH_TOKEN": token,
        "MCP_PORT": str(port),
        "MCP_HOST": "127.0.0.1",
    }
    with log.open("w") as output:
        process = subprocess.Popen(
            [sys.executable, "-m", "mcp_server.server"], cwd=ROOT, env=environment, stdout=output, stderr=output
        )
        try:
            deadline = time.monotonic() + 20
            while True:
                try:
                    if httpx2.get(f"http://127.0.0.1:{port}/health", trust_env=False).status_code == 200:
                        break
                except httpx2.TransportError:
                    pass
                if process.poll() is not None or time.monotonic() > deadline:
                    pytest.fail(f"MCP server did not start:\n{log.read_text()}")
                time.sleep(0.2)
            yield McpServer(f"http://127.0.0.1:{port}/mcp", token)
        finally:
            process.terminate()
            process.wait(timeout=10)


def make_settings(database: ScratchDatabase, mcp_server: McpServer, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "llm_mode": "offline",
        "database_url": database.url("hr_agent"),
        "mcp_server_url": mcp_server.url,
        "mcp_auth_token": mcp_server.token,
        "policy_dir": ROOT / "data" / "policies",
        "rag_min_similarity": None,
    }
    return Settings(_env_file=None, **(values | overrides))


@pytest.fixture(scope="module")
def client(database: ScratchDatabase, mcp_server: McpServer) -> Iterator[TestClient]:
    with TestClient(create_app(make_settings(database, mcp_server))) as test_client:
        yield test_client


@pytest.fixture
def tool_calls(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict]]:
    """Record every MCP call while still making it for real."""
    calls: list[tuple[str, dict]] = []
    tools = client.app.state.services.tools
    original = tools.call

    async def spy(name: str, arguments: dict) -> dict:
        calls.append((name, arguments))
        return await original(name, arguments)

    monkeypatch.setattr(tools, "call", spy)
    return calls
