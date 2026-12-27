"""API request and response shapes."""

from typing import Literal

from pydantic import BaseModel, Field

Channel = Literal["text", "voice"]
Status = Literal["answered", "blocked", "out_of_scope", "unanswerable", "needs_info", "invalid", "error"]
AnswerType = Literal["policy", "employee_record", "ticket", "none"]


class ChatRequest(BaseModel):
    # A hard cap on payload size; the graph applies the real limit with a friendly message.
    message: str = Field(max_length=8000)
    # "voice" is used when the browser did the speech recognition. It changes nothing but the label.
    channel: Channel = "text"


class Source(BaseModel):
    source: str
    section: str
    title: str
    excerpt: str
    similarity: float


class ToolCall(BaseModel):
    name: str
    protocol: Literal["mcp"] = "mcp"
    status: Literal["success", "not_found", "error"]
    arguments: dict[str, str]


class ChatResponse(BaseModel):
    request_id: str
    channel: Channel
    status: Status
    answer_type: AnswerType
    answer: str
    sources: list[Source]
    tool_calls: list[ToolCall]
    trace: list[str]
    redactions: dict[str, int]
    model: str


class VoiceResponse(ChatResponse):
    transcript: str
    audio_base64: str | None = None
    audio_mime: str | None = None
    audio_error: str | None = None


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    mode: Literal["groq", "openai", "offline"]
    model: str
    database: bool
    knowledge_base_chunks: int
    mcp_tools: list[str]
    server_speech: bool
