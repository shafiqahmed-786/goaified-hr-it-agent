"""Environment-driven settings. No secret has a usable default."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_POLICY_DIR = Path(__file__).resolve().parents[2] / "data" / "policies"


class Settings(BaseSettings):
    # env_ignore_empty: a blank line in .env (OPENAI_CHAT_MODEL=) keeps the default below.
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), env_ignore_empty=True, extra="ignore")

    environment: str = "development"
    # auto: use OpenAI when OPENAI_API_KEY is set, otherwise the deterministic offline mode.
    llm_mode: Literal["auto", "openai", "offline"] = "auto"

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

    @property
    def use_openai(self) -> bool:
        if self.llm_mode == "offline":
            return False
        has_key = bool(self.openai_api_key and self.openai_api_key.get_secret_value())
        if self.llm_mode == "openai" and not has_key:
            raise RuntimeError("LLM_MODE=openai requires OPENAI_API_KEY")
        return has_key


@lru_cache
def get_settings() -> Settings:
    return Settings()
