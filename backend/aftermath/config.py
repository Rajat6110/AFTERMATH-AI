"""Runtime configuration, read from environment variables (prefix ``AFTERMATH_``)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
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
    # GitHub App (Phase 5): pull request webhooks, check runs, approved review comments.
    github_app_id: str | None = None
    github_app_private_key: str | None = Field(
        default=None, repr=False
    )  # PEM; escaped newlines are fine
    github_webhook_secret: str | None = Field(default=None, repr=False)
    github_api_url: str = "https://api.github.com"
    github_url: str = "https://github.com"
    github_app_slug: str | None = None  # the App's URL name, for its install link
    # Sign-in (Phase 5). With neither a password nor GitHub OAuth, the API is open (local use).
    auth_password: str | None = Field(default=None, repr=False)
    secret_key: str | None = Field(default=None, repr=False)  # signs session cookies
    github_oauth_client_id: str | None = None
    github_oauth_client_secret: str | None = Field(default=None, repr=False)
    allowed_github_users: str = ""  # comma-separated GitHub logins allowed to sign in
    session_days: int = 7
    rate_limit_per_minute: int = 60  # writes per user (or address) per minute
    login_rate_limit: int = 10  # password attempts per address per minute
    max_investigations_per_day: int = 25  # protects the AI provider's budget
    # Public accounts. With allow_signup, anyone can create an account (email and password,
    # or GitHub once the App exists). Everyone sees only their own repositories; the server's
    # AI keys, GitHub token and GitHub App serve only the owner (the AUTH_PASSWORD sign-in and
    # the GitHub logins in ALLOWED_GITHUB_USERS).
    allow_signup: bool = False
    signup_per_hour: int = 5  # new accounts per address per hour
    signup_global_per_hour: int = 60  # new accounts per hour on the whole server
    public_max_repos: int = 3
    public_max_files: int = 2000  # source files indexed per repository
    public_max_repo_mb: int = 50  # GitHub's reported size, checked before cloning
    public_analyses_per_day: int = 30
    public_investigations_per_day: int = 5
    # Investigations a public user may run on the owner's AI key per day (0: bring your own).
    public_ai_daily_limit: int = 0
    # Set per job, never from the environment: False when a job works for another account,
    # so neither the GitHub App nor the server's token is used for it.
    owner_credentials: bool = True
    max_repo_mb: int = 0  # 0: no size limit
    # Proxies in front of the API that append to X-Forwarded-For (0: ignore the header).
    trusted_proxy_hops: int = 0
    # Requests forwarded by the web app carry X-Aftermath-Proxy with this secret; for them
    # web_proxy_hops (the web app's own proxies plus the API's) is used instead.
    proxy_secret: str | None = None
    web_proxy_hops: int = 0
    # Observability: "text" or "json" logs; an OTLP/HTTP endpoint turns on traces.
    log_format: str = "text"
    otel_endpoint: str | None = None
    # Where people open Aftermath, for links from GitHub (check run "Details").
    public_url: str = "http://localhost:3000"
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

    # Phase 4: AI investigation. Providers and their keys (see aftermath/agents/providers.py).
    # Each key may also come from the provider's usual variable, e.g. OPENAI_API_KEY.
    ai_provider: str = "anthropic"  # default provider when an investigation names none
    ai_model: str | None = None  # default model for ai_provider (Anthropic: claude-opus-5-5)
    anthropic_api_key: str | None = Field(default=None, repr=False)
    # Pinned, so an ANTHROPIC_BASE_URL meant for another tool never redirects the agents.
    anthropic_base_url: str = "https://api.anthropic.com"
    openai_api_key: str | None = Field(default=None, repr=False)
    gemini_api_key: str | None = Field(default=None, repr=False)
    openrouter_api_key: str | None = Field(default=None, repr=False)
    groq_api_key: str | None = Field(default=None, repr=False)
    together_api_key: str | None = Field(default=None, repr=False)
    deepseek_api_key: str | None = Field(default=None, repr=False)
    mistral_api_key: str | None = Field(default=None, repr=False)
    fireworks_api_key: str | None = Field(default=None, repr=False)
    ollama_base_url: str | None = None  # e.g. http://localhost:11434/v1
    custom_base_url: str | None = None  # any OpenAI-compatible server or router
    custom_api_key: str | None = Field(default=None, repr=False)
    # Whether provider keys may come from unprefixed variables such as OPENAI_API_KEY. Copies
    # of the settings made for a user's own key turn this off.
    ai_env_fallback: bool = True
    ai_max_output_tokens: int | None = None  # override the provider's default output limit
    # USD per million tokens, for providers that do not report cost (Claude prices are built in).
    ai_price_input: float | None = None
    ai_price_output: float | None = None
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

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        # Hosts hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the driver named.
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix) :]
        return v

    @property
    def repos_dir(self) -> Path:
        return self.data_dir / "repos"


@lru_cache
def get_settings() -> Settings:
    return Settings()
