"""Standalone MCP server exposing two narrowly scoped HR/IT tools over Streamable HTTP.

`MCPServer` is the official Python SDK's high-level server. It was called `FastMCP` in SDK 1.x
and was renamed in 2.0; the decorator API is the same.
"""

import hmac
import logging
import os

import asyncpg
import uvicorn
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from mcp_server.config import Settings, get_settings
from mcp_server.db import Database
from mcp_server.tools.leave import fetch_leave_balance
from mcp_server.tools.schemas import (
    Category,
    EmployeeId,
    LeaveBalance,
    Priority,
    TicketCreated,
    TicketDescription,
    TicketTitle,
)
from mcp_server.tools.tickets import insert_ticket

logger = logging.getLogger("mcp_server")

# Stable error codes the client can act on. Nothing else about a failure leaves this process.
EMPLOYEE_NOT_FOUND = "EMPLOYEE_NOT_FOUND"
SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"

_DB_ERRORS = (asyncpg.PostgresError, asyncpg.InterfaceError, OSError, TimeoutError)


class BearerTokenMiddleware:
    """Require the shared service token on every HTTP request except the health check."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        self.app = app
        self.expected = f"Bearer {token}".encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"] != "/health":
            supplied = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(supplied, self.expected):
                await PlainTextResponse("Unauthorized", status_code=401)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def build_server(db: Database) -> MCPServer:
    server = MCPServer("hr-it-helpdesk")

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def get_leave_balance(employee_id: EmployeeId) -> LeaveBalance:
        """Return remaining annual leave and entitlement for one employee."""
        try:
            balance = await fetch_leave_balance(db, employee_id)
        except _DB_ERRORS:
            logger.exception("get_leave_balance database failure")
            raise ToolError(SERVICE_UNAVAILABLE) from None
        if balance is None:
            raise ToolError(EMPLOYEE_NOT_FOUND)
        return balance

    @server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
    async def create_ticket(
        title: TicketTitle,
        description: TicketDescription,
        category: Category,
        priority: Priority,
        employee_id: EmployeeId | None = None,
    ) -> TicketCreated:
        """Create a helpdesk ticket and return its ID."""
        try:
            return await insert_ticket(
                db,
                employee_id=employee_id,
                title=title,
                description=description,
                category=category,
                priority=priority,
            )
        except asyncpg.ForeignKeyViolationError:
            raise ToolError(EMPLOYEE_NOT_FOUND) from None
        except _DB_ERRORS:
            logger.exception("create_ticket database failure")
            raise ToolError(SERVICE_UNAVAILABLE) from None

    @server.custom_route("/health", methods=["GET"])
    async def health(_: Request) -> JSONResponse:
        healthy = await db.ping()
        return JSONResponse({"status": "ok" if healthy else "degraded"}, status_code=200 if healthy else 503)

    return server


def build_app(settings: Settings) -> ASGIApp:
    db = Database(settings.mcp_database_url.get_secret_value())
    allowed_hosts = [host.strip() for host in settings.mcp_allowed_hosts.split(",") if host.strip()]
    for env_key in ("RENDER_EXTERNAL_HOSTNAME", "RENDER_SERVICE_NAME"):
        host = os.environ.get(env_key, "").strip()
        if host:
            allowed_hosts.extend([host, f"{host}:*"])
    app: ASGIApp = build_server(db).streamable_http_app(
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=allowed_hosts
        ),
    )
    token = settings.mcp_auth_token.get_secret_value() if settings.mcp_auth_token else ""
    if token:
        return BearerTokenMiddleware(app, token)
    if settings.environment != "development":
        raise RuntimeError("MCP_AUTH_TOKEN is required outside development")
    logger.warning("MCP_AUTH_TOKEN is not set; accepting unauthenticated local requests")
    return app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = get_settings()
    uvicorn.run(build_app(settings), host=settings.mcp_host, port=settings.mcp_port, log_level="info")


if __name__ == "__main__":
    main()
