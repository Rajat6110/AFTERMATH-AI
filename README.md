# Aftermath

**See the blast radius of a change before it ships.**

Aftermath connects to a GitHub repository, builds a map of how its files and functions depend
on each other, and shows which parts of the codebase a change could affect. See
[ROADMAP.md](ROADMAP.md) for the full plan.

**Live:** https://aftermath-web-wu84.onrender.com (sign-in required; free tier, so the first
visit after a quiet spell takes about a minute). Docs: [deployment](docs/deploy.md),
[API reference](docs/api.md), [design decisions](docs/adr/).

| Phase | Status |
|---|---|
| 1 · Foundation & repository ingestion | ✅ done |
| 2 · Code intelligence & dependency explorer | ✅ done |
| 3 · Change impact engine | ✅ done |
| 4 · AI investigation & test assistance | ✅ built; first real-model measurements in (2 of 4 targets met) |
| 5 · GitHub integration, more languages, production | ✅ JavaScript / TypeScript, GitHub App, sign-in, metrics, deployment; live GitHub App check pending |

## What works today

- **Connect a repository** by URL (`https://github.com/owner/repo` or `owner/repo`). Private
  repositories work when the server has a GitHub token.
- **Safe ingestion**: a read-only bare clone (no working tree, no hooks, nothing executed).
  Files that look like secrets (`.env`, keys, credentials) are listed but never read or served.
  Vendored folders, generated files, binaries and oversized files are skipped, each with a reason.
- **Live scan progress** streamed to the browser (Server-Sent Events).
- **Dashboard** of repository cards: languages, files, lines, exclusions, contributors, recent
  commits on hover.
- **Repository page**: file tree, file viewer, language breakdown, commits, re-scan, remove.
- **Audit log** of every repository access and scan; **Settings** page showing the rules in force.
- **JavaScript and TypeScript** (`.ts .tsx .mts .cts .js .jsx .mjs .cjs`), parsed with
  tree-sitter.
  - **Module resolution:** relative imports, `index` files, `.js` specifiers that name `.ts`
    sources, `tsconfig` / `jsconfig` `paths` and `baseUrl` (nearest config, comments allowed),
    and workspace packages in monorepos.
  - **Imports:** ES modules, `require()`, dynamic `import()`, and type-only imports (not counted
    as load-time dependencies).
  - **Graph:** barrel files with `export *` and renamed re-exports; calls, `new`, JSX components
    and `extends` / `implements` edges; Jest/Vitest test files.
  - **Change impact:** a tree-sitter outline tells cosmetic edits from real ones and detects
    renames. Files with small syntax gaps (syntax newer than the grammar) are marked *partly
    parsed* and still analysed.
  - Settings lists what each language supports.
- **Code intelligence (Python)**: every Python file is parsed with `ast` into classes, functions and
  methods, plus import, call, inheritance and test edges. Each edge records the line that created
  it and a confidence level (high, medium or low). Function-level and `TYPE_CHECKING` imports are
  marked as not loaded at import time, so they don't count as cycles.
- **Dependency explorer** (`/explorer`): a WebGL graph of files or symbols.
  - Hot files, plus import cycles found from load-time imports only.
  - A structural health score that lists every point it takes off.
  - Search across files and symbols.
  - An inspector showing who imports a file, what it imports, external packages, which tests
    reach it, and its symbols.
  - Clicking any evidence line opens the source with that line highlighted.
- **Change analysis** (`/changes`): pick a commit, compare two branches (or shas), choose an open
  pull request, or paste a unified diff.
  - Changed lines are mapped to the functions, classes and methods they belong to. Each change is
    classified as added, removed, renamed, signature changed, body changed, moved or cosmetic
    (comments, docstrings and formatting only; these never count as impact).
  - The **blast cone** walks the dependency graph backwards from what changed. Depth counts files
    away, not symbols. It follows imports, calls, subclassing, decorator registration
    (`@app.route`, `@router.get`, `@click.command`) and pytest fixtures (a test that takes a
    `conftest.py` fixture depends on it).
  - Every affected file shows the shortest chain back to the change, with the source line of each
    link. Links guessed rather than resolved are labelled *inferred*. An example is a method called
    on an instance of a changed class.
  - **Risk** is low, medium or high from six scored factors: reach, interface change, shared module,
    test coverage gap, churn and analysis confidence. Each factor shows its points and why.
  - **Recommended tests**, nearest first, with a copyable `pytest` command. Test selection follows
    the cone further than the affected-files list, because a missed test costs more than an
    extra one.
  - Unified and split diff views, with gutter markers on changed symbols. Secret files in a diff
    are listed but their contents are never stored or shown.
  - **Show on graph** overlays the cone on the explorer: changed files red, affected files orange,
    fading with distance. The explorer's *Blast a diff* card analyses a recent commit in one click.
- **AI investigation** (`/investigations`; needs one AI provider): *Investigate with AI* on a change
  analysis runs five agents in order.
  - **Repository analysis** writes an architecture brief, cached per revision.
  - **Dependency mapping** reads the code behind each direct or inferred link and confirms or
    rejects it.
  - **Impact assessment** reports concrete consequences of the change.
  - **Test generation** writes up to three pytest tests.
  - **Review** drops unsupported claims and writes the summary.
  - **Any of eleven providers**, chosen per investigation, with a model list loaded from the
    provider:
    - Anthropic (Claude, through its official SDK; default model `claude-opus-5-5`);
    - OpenAI, Google Gemini, OpenRouter, Groq, Together, DeepSeek, Mistral and Fireworks;
    - local open-source models through Ollama;
    - any OpenAI-compatible server or router (vLLM, LM Studio, LiteLLM, ...).

    Models without enforced structured output get the schema in their instructions. Their answers
    are parsed leniently, and they are asked again if an answer does not fit. Grounding is the same
    for every model. Agents only have
    read-only tools: read lines on either side of the change, symbols, callers and callees,
    whole-word search, tests for a file, git log and blame, and fixtures. Repository text reaches
    them fenced as data.
  - **Grounding is enforced in code.** Every evidence reference (file, line, side, exact text) is
    checked against the repository before and after the review. A finding with no reference that
    matches is removed, and listed with the reason.
  - A live timeline (Server-Sent Events) shows each agent, its progress notes and every tool call.
    Token use and cost are tracked per agent against a per-investigation budget.
  - The report has score cards, findings with clickable evidence (before/after code), open
    questions and the removed claims. It exports as Markdown, JSON or PDF (print).
  - Findings can be marked right or wrong. The share marked wrong is the measured mistake rate on
    the Agents page.
- **Generated tests** (`/tests`). Nothing runs until a person clicks *Approve & run*; the runner
  itself refuses unapproved tests. Each run executes the test on both sides of the change in
  Docker:
  - no network, read-only workspace and root filesystem;
  - CPU, memory and process limits, a non-root user and a timeout;
  - secret files removed from the workspace.
  The result says whether the test catches the change (passes before, fails after), guards
  behaviour (passes on both), or is broken.
- **GitHub App** (pull requests).
  - A signed webhook (`/api/github/webhook`) analyses every opened or updated pull request on a
    connected repository, and rescans after a push to the default branch.
  - With the repository's permission, Aftermath posts a **check run**: risk, blast radius, the
    top 3 findings, the tests to run and a link to the full report.
  - **Review comments** are drafted from an investigation's findings, anchored to lines in the
    diff, editable, and posted one at a time when a person clicks *Post*.
  - Every GitHub write is off per repository until someone turns it on (repository page →
    GitHub), and every write and webhook is in the audit log. Without an App,
    `AFTERMATH_GITHUB_TOKEN` is used.
- **Agents** (`/agents`): what each agent does, its tools and effort, average time and cost, and the
  human-review mistake rate.
- **Explorer extras**:
  - a **Matrix** view of dependencies between folders, ordered so the most depended-on come last,
    with folders that depend on each other in amber; clicking a folder filters the graph to it;
  - an **Import cycles** list;
  - **Ownership** in the inspector: the CODEOWNERS rule that covers the file, and who changed it
    most in the fetched history.
- **Hotspots** on the dashboard and repository page: files that change often and that other files
  depend on, with weekly commit sparklines, plus change analyses per week with high risk marked.
- **Metrics** (`/metrics`): scan, analysis and investigation timings (median and 90th
  percentile), failure rates, AI cost, sandbox verdicts, the human mistake rate, and benchmark
  scores. The benchmark tests record their own numbers; `benchmarks/collect.py` refreshes them.
- **Sign-in**: a shared password or GitHub OAuth with an allowlist. Sessions are signed,
  `HttpOnly` cookies. Writes, sign-in attempts and daily investigations are rate limited.
- **Observability**: JSON logs with a request ID per request (`AFTERMATH_LOG_FORMAT=json`), and
  OpenTelemetry traces around scans, analyses, agents, model calls, tool calls and sandbox runs
  (`AFTERMATH_OTEL_ENDPOINT`, extra `[otel]`).

## Run it

To host it for free, see [docs/deploy.md](docs/deploy.md) (Render blueprint, or Vercel for the
web app).

### With Docker (everything)

```bash
docker compose up --build
```

Open http://localhost:3000. For private repositories, set `AFTERMATH_GITHUB_TOKEN` to a
fine-grained token with read-only *Contents* and *Metadata* access first.

### For development

Needs Python 3.12+, Node 22+, PostgreSQL 16 and (optionally) Redis.

```bash
cd backend
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
export AFTERMATH_DATABASE_URL=postgresql+psycopg://aftermath:aftermath@localhost:5432/aftermath
.venv/bin/alembic upgrade head
.venv/bin/uvicorn aftermath.api.main:app --reload --port 8000
```

Scans run in a thread inside the API by default. To use the Redis worker instead, set
`AFTERMATH_JOB_BACKEND=arq` and start `python -m aftermath.jobs.worker`.

```bash
cd web
npm install
npm run dev   # http://localhost:3000, proxies /api to http://localhost:8000
```

## Configuration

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
| `AUTH_PASSWORD` | — | turns sign-in on with a shared password (user `admin`) |
| `SECRET_KEY` | derived from the sign-in secrets | signs session cookies; set a long random value in production |
| `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET`, `ALLOWED_GITHUB_USERS` | — | sign-in with GitHub, limited to the listed logins |
| `SESSION_DAYS` | `7` | how long a session lasts |
| `RATE_LIMIT_PER_MINUTE` / `LOGIN_RATE_LIMIT` / `MAX_INVESTIGATIONS_PER_DAY` | `60` / `10` / `25` | writes per user, sign-in attempts per address, investigations per day (0 turns a limit off) |
| `TRUSTED_PROXY_HOPS` | `0` | proxies that append to `X-Forwarded-For`; 0 ignores the header |
| `LOG_FORMAT` | `text` | `json` for one JSON object per line |
| `OTEL_ENDPOINT` | — | OTLP/HTTP endpoint for traces |

Running a generated test first builds an image with the project's dependencies; that `pip install`
is the only step with network access. Test runs themselves have none. The worker needs access to a
Docker daemon; in `docker compose` the sandbox is off by default for that reason.

## Tests

```bash
cd backend && .venv/bin/pytest                    # SQLite
AFTERMATH_TEST_DATABASE_URL=postgresql+psycopg://aftermath:aftermath@localhost:5432/aftermath_test \
  .venv/bin/pytest                                # PostgreSQL
cd web && npm run lint && npm run build
cd web && npm run e2e                             # browser test; needs the stack running and GitHub access
```

Impact recall is measured two ways:

- `backend/tests/test_impact.py` runs the hand-labelled scenarios in
  `benchmarks/python_shop/changes.json` on every test run, and fails below 85% recall.
- `benchmarks/mutation_recall.py` breaks real functions one at a time, runs the repository's own
  tests, and checks that the test files that failed were the ones recommended. It runs the target's
  test suite, so only point it at code you trust:

```bash
backend/.venv/bin/python benchmarks/mutation_recall.py /path/to/clean/clone \
  --src backend/aftermath --tests-cwd backend --samples 40
```

AI investigations are measured by `benchmarks/investigation_eval.py`, which needs a key and spends
real money. It runs Claude on each labelled scenario, approves and runs every generated test, and
reports evidence checks, removed claims, tests green before the change, tests that catch it, time
and cost. `--scripted` runs it free with the test agents, to check the script itself.

```bash
AFTERMATH_ANTHROPIC_API_KEY=... backend/.venv/bin/python benchmarks/investigation_eval.py \
  --run-tests --out investigation-eval.json
```

## Layout

```
backend/     FastAPI API, scan worker, analyzers (Python package `aftermath`)
  aftermath/api/       HTTP routes and schemas
  aftermath/ingest/    URL validation, safe git access, file filters, scan pipeline
  aftermath/analyzer/  Python parser, module resolution, symbol and edge extraction
  aftermath/graph/     dependency graph, cycles, clusters, centrality, health score
  aftermath/impact/    diff parsing, change classification, blast cone, risk, test selection
  aftermath/agents/    investigation pipeline, agent loop, evidence tools, prompts, grounding
  aftermath/sandbox/   Docker runner for approved generated tests
  aftermath/github/    GitHub App client, check runs, review comment drafts
  aftermath/jobs/      inline and Redis job runners
  aftermath/db/        SQLAlchemy models, sessions, audit trail
  alembic/             database migrations
  tests/
web/         Next.js dashboard, dependency explorer (Sigma.js) and change analysis
benchmarks/  hand-labelled repositories and change scenarios, mutation recall, AI eval, collect.py
docs/        deployment guide, API reference, architecture decision records
docker-compose.yml, render.yaml
```
