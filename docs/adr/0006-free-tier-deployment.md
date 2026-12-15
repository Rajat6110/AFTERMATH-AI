# 6. Render's free tier for the hosted deployment

**Status:** accepted (Phase 5)

## Context
The project needed a free public deployment. The API runs git, keeps clones on disk and runs
background jobs, so serverless platforms do not fit it.

## Decision
A Render blueprint (`render.yaml`): the API and the web app as free Docker services, and a free
Postgres. Jobs run inside the API, the sandbox is off, and clones missing after a restart are
fetched again on demand. The web app can move to Vercel instead (see `docs/deploy.md`).

## Consequences
- Free, reproducible from the repository, and redeployed on every push to the branch.
- Cold starts take about a minute; free Postgres expires after 30 days; no test sandbox.
