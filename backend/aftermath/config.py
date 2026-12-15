"""Runtime configuration, read from environment variables (prefix ``AFTERMATH_``)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AFTERMATH_", env_file=".env", extra="ignore")

    # Storage
    database_url: str = "postgresql+psycopg://aftermath:aftermath@localhost:5432/aftermath"
    data_dir: Path = Path(".data")

    # Jobs: "inline" runs scans in a thread pool inside the API process (dev/tests);
    # "arq" enqueues them on Redis for the separate worker process.
    job_backend: str = "inline"
    redis_url: str = "redis://localhost:6379/0"

    # Git / GitHub
    github_token: str | None = Field(default=None, repr=False)
    allowed_git_hosts: list[str] = ["github.com"]
    allow_local_repos: bool = False  # permits file:// URLs; dev and tests only
    clone_depth: int = 200
    clone_timeout_seconds: int = 300

    # Ingestion limits
    max_file_bytes: int = 1_000_000
    max_files: int = 50_000

    # Change impact
    impact_max_depth: int = 3  # how many dependency hops the blast cone follows
    # Test selection follows the cone further: a missed test costs more than an extra one.
    impact_test_depth: int = 8

    # Phase 4: AI investigation. The key may also come from ANTHROPIC_API_KEY.
    anthropic_api_key: str | None = Field(default=None, repr=False)
    # Pinned, so an ANTHROPIC_BASE_URL meant for another tool never redirects the agents.
    anthropic_base_url: str = "https://api.anthropic.com"
    ai_model: str = "claude-opus-5-5"
    investigation_token_budget: int = 800_000  # input + output tokens, all agents together
    agent_max_turns: int = 16  # model calls per agent

    # Sandbox for generated tests: "docker" or "disabled".
    sandbox: str = "docker"
    sandbox_image: str = "python:3.13-slim"
    sandbox_timeout_seconds: int = 300
    sandbox_memory: str = "1g"
    sandbox_cpus: str = "1"
    # A CA bundle to trust while installing dependencies, for networks whose proxy inspects TLS.
    sandbox_pip_cert: str | None = None

    # HTTP
    cors_origins: list[str] = ["http://localhost:3000"]

    @property
    def repos_dir(self) -> Path:
        return self.data_dir / "repos"


@lru_cache
def get_settings() -> Settings:
    return Settings()
