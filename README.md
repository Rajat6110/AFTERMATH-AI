# Aftermath

**See the blast radius of a change before it ships.**

Aftermath connects to a GitHub repository, builds a map of how its files and functions depend
on each other, and shows which parts of the codebase a change could affect. See
[ROADMAP.md](ROADMAP.md) for the full plan.

| Phase | Status |
|---|---|
| 1 · Foundation & repository ingestion | ✅ done |
| 2 · Code intelligence & dependency explorer | ✅ done |
| 3 · Change impact engine | ✅ done |
| 4 · AI investigation & test assistance | planned |
| 5 · GitHub integration, more languages, production | planned |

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

## Run it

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
| `ALLOWED_GIT_HOSTS` | `["github.com"]` | hosts the server may clone from |
| `ALLOW_LOCAL_REPOS` | `false` | allow `file://` URLs (development and tests only) |
| `CLONE_DEPTH` | `200` | commits of history fetched |
| `MAX_FILE_BYTES` | `1000000` | larger files are listed but not read |
| `IMPACT_MAX_DEPTH` | `3` | how many files away the affected-files list reaches |
| `IMPACT_TEST_DEPTH` | `8` | how many files away test selection reaches |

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

## Layout

```
backend/     FastAPI API, scan worker, analyzers (Python package `aftermath`)
  aftermath/api/       HTTP routes and schemas
  aftermath/ingest/    URL validation, safe git access, file filters, scan pipeline
  aftermath/analyzer/  Python parser, module resolution, symbol and edge extraction
  aftermath/graph/     dependency graph, cycles, clusters, centrality, health score
  aftermath/impact/    diff parsing, change classification, blast cone, risk, test selection
  aftermath/jobs/      inline and Redis job runners
  aftermath/db/        SQLAlchemy models, sessions, audit trail
  alembic/             database migrations
  tests/
web/         Next.js dashboard, dependency explorer (Sigma.js) and change analysis
benchmarks/  hand-labelled repositories and change scenarios, plus the mutation recall script
docker-compose.yml
```
