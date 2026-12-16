# Development

## Running from source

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

## Checking a deployment

`web/e2e/live-audit.cjs` signs in to a deployed Aftermath and goes through every feature in a
real browser, printing pass or fail for each step:

```bash
cd web
PW=your-sign-in-password node e2e/live-audit.cjs
BASE=https://your-host PW=your-sign-in-password AI=1 node e2e/live-audit.cjs   # with an AI investigation
```

