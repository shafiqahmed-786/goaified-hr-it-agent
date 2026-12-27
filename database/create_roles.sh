#!/bin/sh
# Runs once, when the PostgreSQL volume is first initialised. Passwords come from the environment.
# Safe to source: the postgres entrypoint sources scripts that lost their executable bit.
set -e

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -v agent_password="$AGENT_DB_PASSWORD" -v mcp_password="$MCP_DB_PASSWORD" <<'SQL'
CREATE ROLE hr_agent LOGIN PASSWORD :'agent_password';
CREATE ROLE hr_mcp LOGIN PASSWORD :'mcp_password';
SQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --file /opt/database/grants.sql
