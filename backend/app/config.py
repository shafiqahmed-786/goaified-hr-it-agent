"""Environment-driven settings. No secret has a usable default."""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_POLICY_DIR = Path(__file__).resolve().parents[2] / "data" / "policies"


class Settings(BaseSettings):
    # env_ignore_empty: a blank line in .env (GROQ_CHAT_MODEL=) keeps the default below.
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), env_ignore_empty=True, extra="ignore")

    environment: str = "development"
    # auto: use Groq when GROQ_API_KEY is set, else OpenAI if OPENAI_API_KEY is set, else offline.
    llm_provider: Literal["auto", "groq", "openai", "offline"] = "auto"
    # Legacy alias kept for existing callers/tests; llm_provider takes precedence when set.
    llm_mode: Literal["auto", "groq", "openai", "offline"] | None = None

    groq_api_key: SecretStr | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    # llama-3.3-70b-versatile was retired on Groq; openai/gpt-oss-120b is active on the free tier.
    groq_chat_model: str = "openai/gpt-oss-120b"
    groq_stt_model: str = "whisper-large-v3-turbo"

    openai_api_key: SecretStr | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_chat_model: str = "gpt-6-luna"
    # "default" omits the parameter, for compatible providers that do not accept it.
    openai_reasoning_effort: str = "none"
    openai_embedding_model: str = "text-embedding-3-small"
    openai_stt_model: str = "gpt-transcribe"
    openai_tts_model: str = "gpt-realtime-2.1-mini"
    openai_tts_voice: str = "marin"
    # "realtime" for gpt-realtime-* models; "speech" for providers that serve /audio/speech.
    openai_tts_api: Literal["realtime", "speech"] = "realtime"

    database_url: SecretStr = SecretStr("postgresql://hr_agent:local-agent-only@localhost:5432/helpdesk")
    mcp_server_url: str = "http://localhost:8001/mcp"
    mcp_auth_token: SecretStr | None = None

    policy_dir: Path = _REPO_POLICY_DIR
    rag_top_k: int = 4
    # Unset: a default suited to the active embedding model is used.
    rag_min_similarity: float | None = None

    @field_validator("mcp_server_url", mode="after")
    @classmethod
    def _ensure_mcp_path(cls, value: str) -> str:
        """Append /mcp when a bare origin is supplied (e.g. Render fromService RENDER_EXTERNAL_URL)."""
        parts = urlsplit(value.strip())
        if parts.scheme and parts.netloc and parts.path in ("", "/"):
            return urlunsplit((parts.scheme, parts.netloc, "/mcp", parts.query, parts.fragment))
        return value

    @property
    def active_provider(self) -> Literal["groq", "openai", "offline"]:
        requested = self.llm_provider
        if requested == "auto" and self.llm_mode is not None and self.llm_mode != "auto":
            requested = self.llm_mode

        if requested == "offline":
            return "offline"

        has_groq = bool(self.groq_api_key and self.groq_api_key.get_secret_value())
        has_openai = bool(self.openai_api_key and self.openai_api_key.get_secret_value())

        if requested == "groq":
            if not has_groq:
                raise RuntimeError("LLM_PROVIDER=groq requires GROQ_API_KEY")
            return "groq"
        if requested == "openai":
            if not has_openai:
                raise RuntimeError("LLM_PROVIDER=openai requires OPENAI_API_KEY")
            return "openai"

        if has_groq:
            return "groq"
        if has_openai:
            return "openai"
        return "offline"

    @property
    def use_openai(self) -> bool:
        return self.active_provider == "openai"

    @property
    def use_llm(self) -> bool:
        return self.active_provider != "offline"


@lru_cache
def get_settings() -> Settings:
    return Settings()
