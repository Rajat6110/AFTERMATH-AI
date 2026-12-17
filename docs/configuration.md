# Configuration

All backend settings are environment variables prefixed `AFTERMATH_`:

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://aftermath:aftermath@localhost:5432/aftermath` | SQLAlchemy URL |
| `DATA_DIR` | `.data` | where bare clones are kept |
| `JOB_BACKEND` | `inline` | `inline` (thread pool) or `arq` (Redis worker) |
| `REDIS_URL` | `redis://localhost:6379/0` | used when `JOB_BACKEND=arq` |
| `GITHUB_TOKEN` | — | read-only token for private repositories |
| `GITHUB_APP_ID`, `GITHUB_APP_PRIVATE_KEY` | — | the Aftermath GitHub App (PEM; escaped `\n` is fine) for check runs and review comments |
| `GITHUB_WEBHOOK_SECRET` | — | turns on `/api/github/webhook` and verifies every delivery |
| `PUBLIC_URL` | `http://localhost:3000` | where people open Aftermath (links from GitHub) |
| `ALLOWED_GIT_HOSTS` | `["github.com"]` | hosts the server may clone from |
| `ALLOW_LOCAL_REPOS` | `false` | allow `file://` URLs (development and tests only) |
| `CLONE_DEPTH` | `200` | commits of history fetched |
| `MAX_FILE_BYTES` | `1000000` | larger files are listed but not read |
| `IMPACT_MAX_DEPTH` | `3` | how many files away the affected-files list reaches |
| `IMPACT_TEST_DEPTH` | `8` | how many files away test selection reaches |
| `AI_PROVIDER` | `anthropic` | default provider when an investigation names none (the first configured one is used if this one is not) |
| `AI_MODEL` | — | default model for `AI_PROVIDER` (Anthropic defaults to `claude-opus-5-5`; others need one) |
| `ANTHROPIC_API_KEY` | — | Claude API key (`ANTHROPIC_API_KEY` without the prefix also works) |
| `ANTHROPIC_BASE_URL` | `https://api.anthropic.com` | pinned, so an unrelated `ANTHROPIC_BASE_URL` never redirects the agents |
| `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `TOGETHER_API_KEY`, `DEEPSEEK_API_KEY`, `MISTRAL_API_KEY`, `FIREWORKS_API_KEY` | — | keys for those providers; each also reads the unprefixed name (and Gemini reads `GOOGLE_API_KEY`) |
| `OLLAMA_BASE_URL` | — | e.g. `http://localhost:11434/v1`: local open-source models, no key |
| `CUSTOM_BASE_URL`, `CUSTOM_API_KEY` | — | any OpenAI-compatible server or router |
| `AI_MAX_OUTPUT_TOKENS` | per provider | output limit per request |
| `AI_PRICE_INPUT`, `AI_PRICE_OUTPUT` | — | USD per million tokens, for providers that do not report cost (Claude prices are built in; OpenRouter reports its own) |
| `INVESTIGATION_TOKEN_BUDGET` | `800000` | input + output tokens per investigation, all agents together |
| `AGENT_MAX_TURNS` | `16` | model calls per agent |
| `SANDBOX` | `docker` | `docker` or `disabled`: whether approved generated tests can run |
| `SANDBOX_IMAGE` | `python:3.13-slim` | base image for test runs |
| `SANDBOX_TIMEOUT_SECONDS` / `SANDBOX_MEMORY` / `SANDBOX_CPUS` | `300` / `1g` / `1` | limits per run |
| `SANDBOX_PIP_CERT` | — | CA bundle to trust while installing dependencies, behind a TLS-inspecting proxy |
| `AUTH_PASSWORD` | — | turns sign-in on; this password signs in the server's **owner**, who sees everything and whose investigations use the server's AI keys |
| `ALLOW_SIGNUP` | `false` | anyone may create an account (email and password, or GitHub); an account sees only its own repositories and brings its own AI key |
| `SIGNUP_PER_HOUR` / `SIGNUP_GLOBAL_PER_HOUR` | `5` / `60` | new accounts per address, and on the whole server, per hour |
| `PUBLIC_MAX_REPOS` / `PUBLIC_MAX_REPO_MB` / `PUBLIC_MAX_FILES` | `3` / `50` / `2000` | per account: repositories, size (GitHub's figure, checked again after cloning), files indexed |
| `PUBLIC_ANALYSES_PER_DAY` / `PUBLIC_INVESTIGATIONS_PER_DAY` | `30` / `5` | per account, over the last 24 hours |
| `PUBLIC_AI_DAILY_LIMIT` | `0` | investigations a day an account may run on the server's AI key without its own; 0 means accounts must bring a key |
| `SECRET_KEY` | derived from the sign-in secrets | signs session cookies; set a long random value in production |
| `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET`, `ALLOWED_GITHUB_USERS` | — | sign-in with GitHub; the listed logins are owners, and with `ALLOW_SIGNUP` anyone else gets an ordinary account |
| `SESSION_DAYS` | `7` | how long a session lasts |
| `RATE_LIMIT_PER_MINUTE` / `LOGIN_RATE_LIMIT` / `MAX_INVESTIGATIONS_PER_DAY` | `60` / `10` / `25` | writes per user, sign-in attempts per address, investigations per day (0 turns a limit off) |
| `TRUSTED_PROXY_HOPS` | `0` | proxies that append to `X-Forwarded-For`; 0 ignores the header. `GET /api/request` (owner only) shows the chain the API sees |
| `PROXY_SECRET` / `WEB_PROXY_HOPS` | — / `0` | requests the web app forwards carry this secret (the web app's `PROXY_SECRET`); for them `WEB_PROXY_HOPS` is used instead. On Render: 3 and 6 |
| `LOG_FORMAT` | `text` | `json` for one JSON object per line |
| `OTEL_ENDPOINT` | — | OTLP/HTTP endpoint for traces |

Running a generated test first builds an image with the project's dependencies; that `pip install`
is the only step with network access. Test runs themselves have none. The worker needs access to a
Docker daemon; in `docker compose` the sandbox is off by default for that reason.
