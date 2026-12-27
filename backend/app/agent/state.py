"""Typed state passed between graph nodes."""

import operator
from typing import Annotated, Any, TypedDict

from app.models.schemas import AnswerType, Channel, Source, Status, ToolCall
from app.rag.retrieval import RetrievedChunk
from app.services.llm import Classification


class AgentState(TypedDict, total=False):
    request_id: str
    channel: Channel
    raw_message: str
    message: str  # normalised user text
    safe_message: str  # PII-redacted: the only form sent to the model or stored
    employee_ids: list[str]
    classification: Classification
    excerpts: list[RetrievedChunk]
    tool_result: dict[str, Any]
    status: Status  # set as soon as the outcome is known
    answer_type: AnswerType
    answer: str
    sources: list[Source]
    tool_calls: list[ToolCall]
    redactions: dict[str, int]
    trace: Annotated[list[str], operator.add]  # names of the nodes that ran
