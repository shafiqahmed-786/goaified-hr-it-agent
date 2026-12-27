"""FastAPI application factory."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.agent.graph import HelpdeskAgent
from app.agent.nodes import AgentNodes
from app.api import chat, health, voice
from app.api.dependencies import Services
from app.config import Settings, get_settings
from app.db import Database
from app.logging_config import configure_logging
from app.rag.embeddings import Embedder
from app.rag.ingestion import ingest
from app.rag.retrieval import Retriever
from app.services import factory
from app.services.mcp_client import McpToolClient

logger = logging.getLogger(__name__)


def build_services(settings: Settings) -> tuple[Services, Embedder]:
    client = factory.build_openai_client(settings) if settings.use_openai else None
    db = Database(settings.database_url.get_secret_value())
    embedder = factory.build_embedder(settings, client)
    threshold = settings.rag_min_similarity
    retriever = Retriever(
        db,
        embedder,
        top_k=settings.rag_top_k,
        min_similarity=embedder.default_min_similarity if threshold is None else threshold,
    )
    token = settings.mcp_auth_token.get_secret_value() if settings.mcp_auth_token else None
    tools = McpToolClient(settings.mcp_server_url, token)
    llm = factory.build_language_model(settings, client)
    transcriber, synthesizer = factory.build_speech(settings, client)
    services = Services(
        agent=HelpdeskAgent(AgentNodes(llm, retriever, tools)),
        db=db,
        retriever=retriever,
        tools=tools,
        transcriber=transcriber,
        synthesizer=synthesizer,
        mode="openai" if client else "offline",
    )
    return services, embedder


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        services, embedder = build_services(settings)
        app.state.services = services
        if services.mode == "offline":
            logger.warning("OFFLINE MODE: deterministic rules and lexical search; no AI model is called")
        if await services.db.wait_until_ready():
            try:
                await ingest(services.db, embedder, settings.policy_dir)
            except Exception:  # serve anyway; /api/health reports the empty index
                logger.exception("policy ingestion failed")
        yield
        await services.db.close()

    configure_logging()
    app = FastAPI(title="GoAified HR & IT Agent", version="1.0.0", lifespan=lifespan)
    for module in (chat, voice, health):
        app.include_router(module.router)
    return app


app = create_app()
