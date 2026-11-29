from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
_APP_ROOT = Path(__file__).resolve().parents[2]
PROMPTS_DIR = _APP_ROOT / "prompts" if (_APP_ROOT / "prompts").exists() else REPO_ROOT / "prompts"
DEMOS_DIR = _APP_ROOT / "data" / "demos" if (_APP_ROOT / "data" / "demos").exists() else REPO_ROOT / "data" / "demos"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    app_env: str = "development"
    database_url: str = "postgresql+asyncpg://localhost:5432/forgeai"

    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    agent_model: str = "llama-3.1-8b-instant"
    judge_base_url: str = ""
    judge_api_key: str = ""
    judge_model: str = "qwen/qwen3-32b"
    llm_rpm_limit: int = 30
    llm_tpm_limit: int = 60000
    eval_concurrency: int = 3
    llm_timeout_seconds: float = 60.0
    # "openai" for real providers, "fake" only for unit tests (refused in production)
    llm_provider: str = "openai"

    embedding_model: str = "BAAI/bge-small-en-v1.5"

    cors_origins: str = "http://localhost:3000"
    forge_access_code: str = "change-me"
    max_concurrent_builds: int = 2
    rate_limit_builds_per_hour: int = 6
    rate_limit_chat_per_minute: int = 20

    budget_max_calls: int = 400
    budget_max_tokens: int = 900_000
    budget_max_minutes: int = 25

    upload_max_mb: int = 10
    upload_max_build_mb: int = 30
    upload_max_files: int = 15
    intake_timeout_seconds: int = 600

    worker_enabled: bool = True
    max_optimize_iterations: int = Field(default=3, le=3)

    @property
    def async_database_url(self) -> str:
        url = self.database_url
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                url = "postgresql+asyncpg://" + url[len(prefix):]
        # asyncpg does not understand libpq's sslmode/channel_binding query args; handled in connect_args
        if "?" in url:
            base, query = url.split("?", 1)
            kept = [p for p in query.split("&") if not p.startswith(("sslmode=", "channel_binding="))]
            url = base + ("?" + "&".join(kept) if kept else "")
        return url

    @property
    def database_requires_ssl(self) -> bool:
        return "sslmode=require" in self.database_url or "neon.tech" in self.database_url

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def judge_url(self) -> str:
        return self.judge_base_url or self.llm_base_url

    @property
    def judge_key(self) -> str:
        return self.judge_api_key or self.llm_api_key


@lru_cache
def get_settings() -> Settings:
    return Settings()
