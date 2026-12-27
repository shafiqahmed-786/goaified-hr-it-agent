#!/usr/bin/env python
"""Idempotent PostgreSQL bootstrap for managed hosts (e.g. Render PostgreSQL).

Applies database/init.sql (including pgvector), database/seed.sql, creates or configures
least-privilege roles (hr_agent and hr_mcp), and applies database/grants.sql.

On managed PostgreSQL without CREATEROLE (such as Render Postgres), create the `hr_agent`
and `hr_mcp` credentials in the Render Dashboard first (or pass --agent-role / --mcp-role),
then run this script against the External Database URL to apply schema, seed data, and grants.

Usage (from repo root, with the project venv active):
    python scripts/bootstrap_db.py --database-url "postgresql://..."
"""

import argparse
import asyncio
import os
import re
import secrets
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

import asyncpg

ROOT = Path(__file__).resolve().parents[1]
DATABASE_DIR = ROOT / "database"
_VALID_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


def _connect_kwargs(dsn: str) -> dict[str, object]:
    parts = urlsplit(dsn)
    hostname = parts.hostname or ""
    if hostname.endswith(".render.com") and "sslmode=" not in parts.query:
        return {"ssl": "require"}
    return {}


def _role_dsn(admin_dsn: str, username: str, password: str) -> str:
    parts = urlsplit(admin_dsn)
    host_port = parts.netloc.rsplit("@", 1)[-1]
    netloc = f"{quote(username, safe='')}:{quote(password, safe='')}@{host_port}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def _grants_for_roles(grants_sql: str, agent_role: str, mcp_role: str) -> str:
    sql = grants_sql
    if agent_role != "hr_agent":
        sql = re.sub(r"\bhr_agent\b", agent_role, sql)
    if mcp_role != "hr_mcp":
        sql = re.sub(r"\bhr_mcp\b", mcp_role, sql)
    return sql


async def bootstrap(
    admin_dsn: str,
    agent_role: str,
    mcp_role: str,
    agent_password: str | None,
    mcp_password: str | None,
) -> tuple[bool, str | None, str | None]:
    for ident in (agent_role, mcp_role):
        if not _VALID_IDENT.match(ident):
            raise ValueError(f"invalid role identifier: {ident!r}")

    init_sql = (DATABASE_DIR / "init.sql").read_text(encoding="utf-8")
    seed_sql = (DATABASE_DIR / "seed.sql").read_text(encoding="utf-8")
    grants_sql = _grants_for_roles((DATABASE_DIR / "grants.sql").read_text(encoding="utf-8"), agent_role, mcp_role)

    conn = await asyncpg.connect(admin_dsn, **_connect_kwargs(admin_dsn))
    try:
        await conn.execute(init_sql)
        await conn.execute(seed_sql)

        db_name = await conn.fetchval("SELECT current_database()")
        roles_ready = True
        created_passwords: dict[str, str | None] = {agent_role: None, mcp_role: None}

        for role, explicit_pw in ((agent_role, agent_password), (mcp_role, mcp_password)):
            exists = await conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", role)
            if exists:
                if explicit_pw:
                    try:
                        quoted_pw = await conn.fetchval("SELECT quote_literal($1::text)", explicit_pw)
                        await conn.execute(f"ALTER ROLE {role} WITH LOGIN PASSWORD {quoted_pw}")
                        created_passwords[role] = explicit_pw
                    except asyncpg.InsufficientPrivilegeError:
                        print(
                            f"Note: role {role!r} exists; skipping password change (no CREATEROLE privilege).",
                            file=sys.stderr,
                        )
            else:
                pw = explicit_pw or secrets.token_urlsafe(24)
                try:
                    quoted_pw = await conn.fetchval("SELECT quote_literal($1::text)", pw)
                    await conn.execute(f"CREATE ROLE {role} LOGIN PASSWORD {quoted_pw}")
                    created_passwords[role] = pw
                except asyncpg.InsufficientPrivilegeError:
                    roles_ready = False
                    print(
                        f"Warning: cannot CREATE ROLE {role!r} on this managed database (no CREATEROLE privilege).",
                        file=sys.stderr,
                    )

        if roles_ready:
            for role in (agent_role, mcp_role):
                await conn.execute(f'GRANT CONNECT ON DATABASE "{db_name}" TO {role}')
            await conn.execute(grants_sql)
            agent_dsn = (
                _role_dsn(admin_dsn, agent_role, created_passwords[agent_role])
                if created_passwords[agent_role]
                else None
            )
            mcp_dsn = (
                _role_dsn(admin_dsn, mcp_role, created_passwords[mcp_role])
                if created_passwords[mcp_role]
                else None
            )
            return True, agent_dsn, mcp_dsn

        return False, None, None
    finally:
        await conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Idempotently bootstrap PostgreSQL for GoAified HR & IT Agent.")
    parser.add_argument(
        "--database-url",
        default=os.environ.get("BOOTSTRAP_DATABASE_URL") or os.environ.get("DATABASE_URL"),
        help="Admin/owner PostgreSQL connection URL (e.g. Render External Database URL).",
    )
    parser.add_argument("--agent-role", default="hr_agent", help="Role name for backend RAG access (default: hr_agent).")
    parser.add_argument("--mcp-role", default="hr_mcp", help="Role name for MCP leave/ticket access (default: hr_mcp).")
    parser.add_argument(
        "--agent-password",
        default=os.environ.get("AGENT_DB_PASSWORD"),
        help="Password for hr_agent when creating/updating roles locally.",
    )
    parser.add_argument(
        "--mcp-password",
        default=os.environ.get("MCP_DB_PASSWORD"),
        help="Password for hr_mcp when creating/updating roles locally.",
    )
    args = parser.parse_args()

    if not args.database_url:
        print("Error: pass --database-url or set BOOTSTRAP_DATABASE_URL / DATABASE_URL.", file=sys.stderr)
        return 2

    roles_ready, agent_dsn, mcp_dsn = asyncio.run(
        bootstrap(args.database_url, args.agent_role, args.mcp_role, args.agent_password, args.mcp_password)
    )
    print("Applied database/init.sql (pgvector + schema) and database/seed.sql.")
    if roles_ready:
        print(f"Applied database/grants.sql for least-privilege roles {args.agent_role!r} and {args.mcp_role!r}.")
        if agent_dsn or mcp_dsn:
            print("\nRole connection strings (replace host with Render internal host in Render Dashboard):")
            if agent_dsn:
                print(f"  Backend DATABASE_URL:     {agent_dsn}")
            if mcp_dsn:
                print(f"  MCP     MCP_DATABASE_URL: {mcp_dsn}")
    else:
        print(
            "\nNext step for Render Postgres (which disables SQL CREATE ROLE):\n"
            "  1. In Render Dashboard -> goaified-db -> Credentials, create two users:\n"
            f"     `{args.agent_role}` and `{args.mcp_role}`.\n"
            "  2. Re-run this script so database/grants.sql is applied to both roles.\n"
            "  3. Update DATABASE_URL (backend) and MCP_DATABASE_URL (mcp-server) to those credentials."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
