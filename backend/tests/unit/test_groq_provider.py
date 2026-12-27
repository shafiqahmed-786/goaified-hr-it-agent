"""Unit tests for Groq default provider routing, voice STT/no-TTS, no-embeddings, and 10 demo routes."""

import json
import re
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai import AsyncOpenAI

from app.agent.graph import HelpdeskAgent
from app.agent.nodes import AgentNodes
from app.api.dependencies import Services
from app.api.voice import router as voice_router
from app.config import Settings
from app.rag.embeddings import HashingEmbedder, OpenAIEmbedder
from app.rag.ingestion import load_chunks
from app.rag.retrieval import RetrievedChunk
from app.services import factory
from app.services.llm import OfflineLanguageModel, OpenAILanguageModel
from app.services.voice import OpenAITranscriber
from tests.fake_openai import build_fake_openai

ROOT = Path(__file__).resolve().parents[3]
POLICIES = ROOT / "data" / "policies"
CASES = json.loads((ROOT / "data" / "demo_cases.json").read_text())


@pytest.fixture(autouse=True)
def _clean_provider_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("GROQ_API_KEY", "OPENAI_API_KEY", "LLM_PROVIDER", "LLM_MODE", "GROQ_BASE_URL", "OPENAI_BASE_URL"):
        monkeypatch.delenv(var, raising=False)


def _fake_async_openai(fake_app: FastAPI) -> AsyncOpenAI:
    transport = httpx.ASGITransport(app=fake_app)
    http_client = httpx.AsyncClient(transport=transport, base_url="http://fake.local/v1")
    return AsyncOpenAI(api_key="test-key", base_url="http://fake.local/v1", http_client=http_client)


class _InMemoryRetriever:
    """In-memory cosine search using HashingEmbedder over the real 25 policy chunks (no Postgres needed)."""

    def __init__(self) -> None:
        self._embedder = HashingEmbedder()
        self._chunks = load_chunks(POLICIES)
        self._vectors: list[list[float]] | None = None

    async def search(self, query: str) -> list[RetrievedChunk]:
        if self._vectors is None:
            self._vectors = await self._embedder.embed([c.embedding_text for c in self._chunks])
        [qvec] = await self._embedder.embed([query])
        scored = []
        for idx, (chunk, vec) in enumerate(zip(self._chunks, self._vectors, strict=True), start=1):
            sim = sum(a * b for a, b in zip(qvec, vec, strict=True))
            if sim >= self._embedder.default_min_similarity:
                scored.append(
                    RetrievedChunk(
                        id=idx,
                        source=chunk.source,
                        title=chunk.title,
                        section=chunk.section,
                        content=chunk.content,
                        similarity=sim,
                    )
                )
        scored.sort(key=lambda item: item.similarity, reverse=True)
        return scored[:4]

    async def chunk_count(self) -> int:
        return len(self._chunks)


class _FakeMcpClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def list_tool_names(self) -> list[str]:
        return ["get_leave_balance", "create_ticket"]

    async def call(self, name: str, arguments: dict) -> dict:
        self.calls.append((name, arguments))
        if name == "get_leave_balance":
            return {
                "employee_id": arguments["employee_id"],
                "remaining_leave_days": 11.0,
                "annual_leave_entitlement": 24.0,
            }
        if name == "create_ticket":
            return {
                "ticket_id": "HD-1001",
                "status": "open",
                "message": "Ticket HD-1001 was created with medium priority.",
            }
        raise AssertionError(f"unexpected tool {name}")


def test_provider_selection_defaults_to_groq_when_key_set() -> None:
    assert Settings(_env_file=None).active_provider == "offline"
    assert Settings(_env_file=None, groq_api_key="gsk-test").active_provider == "groq"
    assert Settings(_env_file=None, openai_api_key="sk-test").active_provider == "openai"
    assert Settings(_env_file=None, groq_api_key="gsk-test", openai_api_key="sk-test").active_provider == "groq"
    assert (
        Settings(_env_file=None, llm_provider="openai", groq_api_key="gsk-test", openai_api_key="sk-test").active_provider
        == "openai"
    )
    assert (
        Settings(_env_file=None, llm_provider="offline", groq_api_key="gsk-test", openai_api_key="sk-test").active_provider
        == "offline"
    )


def test_explicit_provider_requires_its_api_key() -> None:
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        _ = Settings(_env_file=None, llm_provider="groq").active_provider
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        _ = Settings(_env_file=None, llm_provider="openai").active_provider


def test_factory_builds_groq_without_embeddings_reasoning_or_tts() -> None:
    settings = Settings(_env_file=None, groq_api_key="gsk-test")
    client = factory.build_llm_client(settings)
    assert client is not None
    assert str(client.base_url).rstrip("/") == "https://api.groq.com/openai/v1"

    embedder = factory.build_embedder(settings, client)
    assert isinstance(embedder, HashingEmbedder)

    llm = factory.build_language_model(settings, client)
    assert isinstance(llm, OpenAILanguageModel)
    assert llm.name == "llama-3.3-70b-versatile"
    assert llm._options == {}
    assert llm._use_json_schema is False

    transcriber, synthesizer = factory.build_speech(settings, client)
    assert isinstance(transcriber, OpenAITranscriber)
    assert transcriber._model == "whisper-large-v3-turbo"
    assert synthesizer is None


def test_factory_keeps_openai_fallback() -> None:
    settings = Settings(_env_file=None, openai_api_key="sk-test")
    client = factory.build_llm_client(settings)
    assert client is not None
    assert str(client.base_url).rstrip("/") == "https://api.openai.com/v1"
    assert isinstance(factory.build_embedder(settings, client), OpenAIEmbedder)

    llm = factory.build_language_model(settings, client)
    assert isinstance(llm, OpenAILanguageModel)
    assert llm.name == "gpt-6-luna"
    assert llm._options == {"reasoning_effort": "none"}
    assert llm._use_json_schema is True

    transcriber, synthesizer = factory.build_speech(settings, client)
    assert isinstance(transcriber, OpenAITranscriber)
    assert synthesizer is not None


async def test_groq_chat_and_stt_against_standin_server() -> None:
    fake_app = build_fake_openai()
    settings = Settings(_env_file=None, llm_provider="groq", groq_api_key="gsk-test")
    client = _fake_async_openai(fake_app)
    llm = factory.build_language_model(settings, client)
    transcriber, synthesizer = factory.build_speech(settings, client)
    assert synthesizer is None

    retriever = _InMemoryRetriever()
    mcp = _FakeMcpClient()
    agent = HelpdeskAgent(AgentNodes(llm, retriever, mcp))

    reply = await agent.run("How do I reset my password? My email is jane@example.com", channel="text")
    assert reply.status == "answered"
    assert reply.model == "llama-3.3-70b-versatile"
    assert "jane@example.com" not in reply.answer

    chat_requests = [body for kind, body in fake_app.state.requests if kind == "chat"]
    assert len(chat_requests) == 2
    for req in chat_requests:
        assert "reasoning_effort" not in req
        assert req["response_format"] == {"type": "json_object"}
        assert "jane@example.com" not in json.dumps(req)
    assert [body for kind, body in fake_app.state.requests if kind == "embeddings"] == []

    # Verify /api/voice uses Groq STT and returns no fake audio when synthesizer is None.
    fake_app.state.script["transcript"] = "How many leave days does E102 have left?"
    api_app = FastAPI()
    api_app.include_router(voice_router)
    api_app.state.services = Services(
        agent=agent,
        db=None,  # type: ignore[arg-type]
        retriever=retriever,  # type: ignore[arg-type]
        tools=mcp,  # type: ignore[arg-type]
        transcriber=transcriber,
        synthesizer=synthesizer,
        mode="groq",
    )
    with TestClient(api_app) as test_client:
        voice = test_client.post("/api/voice", files={"audio": ("speech.webm", b"abc", "audio/webm")}).json()
    assert voice["status"] == "answered"
    assert voice["channel"] == "voice"
    assert voice["answer"] == "E102 has 11 of 24 annual leave days remaining."
    assert voice["audio_base64"] is None
    assert voice["audio_mime"] is None
    assert voice["audio_error"] is None
    assert [body for kind, body in fake_app.state.requests if kind == "transcription"] == [
        {"model": "whisper-large-v3-turbo", "bytes": 3}
    ]
    await client.close()


@pytest.mark.parametrize("provider", ["offline", "groq"])
@pytest.mark.parametrize("case", CASES, ids=[f"q{case['id']}" for case in CASES])
async def test_ten_demo_routes_unchanged(provider: str, case: dict) -> None:
    retriever = _InMemoryRetriever()
    mcp = _FakeMcpClient()
    client: AsyncOpenAI | None = None
    if provider == "offline":
        llm = OfflineLanguageModel()
    else:
        fake_app = build_fake_openai()
        settings = Settings(_env_file=None, llm_provider="groq", groq_api_key="gsk-test")
        client = _fake_async_openai(fake_app)
        llm = factory.build_language_model(settings, client)

    agent = HelpdeskAgent(AgentNodes(llm, retriever, mcp))
    reply = await agent.run(case["question"], channel="text")

    assert reply.status == case["status"]
    assert reply.answer_type == case["answer_type"]
    assert case["node"] in reply.trace
    assert case["must_contain"] in reply.answer
    assert reply.trace[-3:] == ["validate_output", "redact_pii", "finalize"]

    expected_tools = [case["tool"]] if "tool" in case else []
    assert [name for name, _ in mcp.calls] == expected_tools
    assert [call.name for call in reply.tool_calls] == expected_tools

    if "source" in case:
        assert len(reply.sources) == 1
        assert (reply.sources[0].source, reply.sources[0].section) == (case["source"], case["section"])
    else:
        assert reply.sources == []
    if case["status"] == "unanswerable":
        assert not re.search(r"\d", reply.answer)
    if client is not None:
        await client.close()
