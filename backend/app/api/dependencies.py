"""Objects shared by request handlers."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from app.agent.graph import HelpdeskAgent
from app.db import Database
from app.rag.retrieval import Retriever
from app.services.mcp_client import McpToolClient
from app.services.voice import Synthesizer, Transcriber


@dataclass
class Services:
    agent: HelpdeskAgent
    db: Database
    retriever: Retriever
    tools: McpToolClient
    transcriber: Transcriber | None
    synthesizer: Synthesizer | None
    mode: str


def _services(request: Request) -> Services:
    return request.app.state.services


ServicesDep = Annotated[Services, Depends(_services)]
