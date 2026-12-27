"""MCP server settings. Only this process holds the employee/ticket database credentials."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True, extra="ignore")

    mcp_database_url: SecretStr = SecretStr("postgresql://hr_mcp:local-mcp-only@localhost:5432/helpdesk")
    mcp_auth_token: SecretStr | None = None
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8001
    # Comma-separated Host header values accepted (DNS-rebinding protection).
    mcp_allowed_hosts: str = "localhost:*,127.0.0.1:*,mcp-server:*"
    environment: str = "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()
