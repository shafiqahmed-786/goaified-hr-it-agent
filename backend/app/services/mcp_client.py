"""MCP client. The agent's only route to employee and ticket data."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

logger = logging.getLogger(__name__)

# The agent refuses to call anything else, even if the server were to advertise more.
ALLOWED_TOOLS = frozenset({"get_leave_balance", "create_ticket"})


class ToolCallError(Exception):
    """The tool could not complete the request."""


class EmployeeNotFoundError(ToolCallError):
    pass


class McpToolClient:
    def __init__(self, url: str, token: str | None, *, timeout: float = 10.0) -> None:
        self._url = url
        self._headers = {"Authorization": f"Bearer {token}"} if token else {}
        self._timeout = timeout

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[Client]:
        # trust_env=False: service-to-service traffic must not be routed through an outbound proxy.
        async with httpx2.AsyncClient(headers=self._headers, timeout=self._timeout, trust_env=False) as http:
            async with Client(streamable_http_client(self._url, http_client=http)) as client:
                yield client

    async def list_tool_names(self) -> list[str]:
        async with asyncio.timeout(self._timeout), self._session() as client:
            return sorted(tool.name for tool in (await client.list_tools()).tools)

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in ALLOWED_TOOLS:
            raise ToolCallError(f"tool {name!r} is not allowed")
        try:
            async with asyncio.timeout(self._timeout), self._session() as client:
                result = await client.call_tool(name, arguments)
        except Exception as error:  # transport failures arrive as many types, including ExceptionGroup
            logger.exception("MCP transport failure", extra={"tool": name})
            raise ToolCallError("MCP server unavailable") from error
        if result.is_error:
            detail = " ".join(getattr(block, "text", "") for block in result.content)
            if "EMPLOYEE_NOT_FOUND" in detail:
                raise EmployeeNotFoundError(name)
            raise ToolCallError("tool reported an error")
        if not isinstance(result.structured_content, dict):
            raise ToolCallError("tool returned no structured result")
        return result.structured_content
