import asyncpg
from fastapi import APIRouter

from app.api.dependencies import ServicesDep
from app.models.schemas import Health

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=Health)
async def health(services: ServicesDep) -> Health:
    database = await services.db.ping()
    chunks = 0
    if database:
        try:
            chunks = await services.retriever.chunk_count()
        except asyncpg.PostgresError:
            database = False
    try:
        tools = await services.tools.list_tool_names()
    except Exception:  # any transport failure means "MCP is down"
        tools = []
    return Health(
        status="ok" if database and chunks and tools else "degraded",
        mode=services.mode,
        model=services.agent.model,
        database=database,
        knowledge_base_chunks=chunks,
        mcp_tools=tools,
        server_speech=services.transcriber is not None,
    )
