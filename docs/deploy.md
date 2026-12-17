# Deploying Aftermath

Aftermath is three parts: the API (FastAPI, `backend/`), the web app (Next.js, `web/`) and
PostgreSQL. A Redis worker and a Docker host for the test sandbox are optional.

| Option | Cost | Good for |
|---|---|---|
| [Render blueprint](#render-free-tier) | free | a hosted demo or a small team |
| [Docker Compose](#docker-compose) | your machine | everything, including the test sandbox |
| [Vercel for the web app](#vercel-for-the-web-app) | free | if you prefer Vercel for the front end |

Whatever you choose, **turn sign-in on** (`AFTERMATH_AUTH_PASSWORD` or GitHub OAuth) before the
API is reachable from the internet. Investigations spend your AI provider's credit.

## Render (free tier)

`render.yaml` at the repository root describes the whole deployment.

1. In Render: **New → Blueprint**, pick this repository and branch.
2. Fill in the values Render asks for:
   - `AFTERMATH_AUTH_PASSWORD`: the owner's password. Public accounts are on
     (`AFTERMATH_ALLOW_SIGNUP=true`); set it to `false` for a private server.
   - `AFTERMATH_OPENROUTER_API_KEY` and `AFTERMATH_AI_MODEL` (or switch `AFTERMATH_AI_PROVIDER`
     and set that provider's key instead).
   - `AFTERMATH_PUBLIC_URL`: the web app's URL; `API_URL`: the API's URL.
3. Render adds a random suffix to a service URL when the name is taken. Once both services
   exist, check their URLs and correct `AFTERMATH_PUBLIC_URL` (API) and `API_URL` (web). The web
   app reads `API_URL` at build time, so changing it rebuilds the web app.

`AFTERMATH_SECRET_KEY` is generated for you, and so is `AFTERMATH_PROXY_SECRET`, which the
blueprint shares with the web app as `PROXY_SECRET`. Migrations run every time the API starts.

**Who uses what.** The AI key, GitHub App and token in these settings serve the owner alone:
an investigation by any other account runs with only that account's own key, and its scans
and pull request lookups run without the server's GitHub credentials. Keep the owner password
to yourself; with it comes everything else.

**Rate limits behind Render.** Render puts three proxies in front of each service, and the web
app forwards `/api` through three more, so the blueprint sets `AFTERMATH_TRUSTED_PROXY_HOPS=3`
and `AFTERMATH_WEB_PROXY_HOPS=6`. To check, sign in as the owner and open `/api/request`:
`rate_limit_key` should be your own address both on the web app and on the API's own URL.

After the first deploy, open **Settings → GitHub → Create GitHub App** on the web app to
connect pull requests: GitHub creates the App pointed at this deployment, and Aftermath
stores its credentials (encrypted with `AFTERMATH_SECRET_KEY`, so keep that value stable).

What the free tier means:

- Services sleep after 15 idle minutes, and the first request then takes about a minute. The web
  app waits up to 5 minutes for the API.
- The disk is wiped on every restart. Repository clones are fetched again on first use; the
  database keeps everything else.
- Free Postgres expires after 30 days unless upgraded.
- There is no Docker on Render, so generated tests can be read and approved but not run
  (`AFTERMATH_SANDBOX=disabled`). Jobs run inside the API (`AFTERMATH_JOB_BACKEND=inline`).
- 512 MB of memory: repositories up to a few thousand files scan fine.

## Docker Compose

```bash
docker compose up --build   # http://localhost:3000
```

Runs Postgres, Redis, the API, a worker and the web app. To run generated tests, start a worker
on a host with Docker (`AFTERMATH_SANDBOX=docker python -m aftermath.jobs.worker`).

## Vercel for the web app

The web app is a standard Next.js app and runs on Vercel's free plan. The API stays elsewhere
(Render, Fly.io, your own server), because it needs git, a writable disk and long-running jobs.

1. Import the repository in Vercel and set **Root Directory** to `web`.
2. Add the environment variable `API_URL` with the API's public URL, then deploy.
3. Set the API's `AFTERMATH_PUBLIC_URL` to the Vercel URL.

The browser only ever talks to the web app's origin; Next.js forwards `/api/*` to the API, so
cookies stay first-party and no CORS setup is needed.

## Production settings

| Variable | Why |
|---|---|
| `AFTERMATH_AUTH_PASSWORD` or `AFTERMATH_GITHUB_OAUTH_CLIENT_ID` / `_SECRET` + `AFTERMATH_ALLOWED_GITHUB_USERS` | sign-in for the owner; without any sign-in the API is open |
| `AFTERMATH_ALLOW_SIGNUP` and the `AFTERMATH_PUBLIC_*` limits | public accounts and what each may use (see configuration) |
| `AFTERMATH_SECRET_KEY` | signs session cookies; set a long random value |
| `AFTERMATH_PUBLIC_URL` | https here makes session cookies `Secure` |
| `AFTERMATH_MAX_INVESTIGATIONS_PER_DAY` | caps AI spend (default 25) |
| `AFTERMATH_RATE_LIMIT_PER_MINUTE`, `AFTERMATH_LOGIN_RATE_LIMIT` | write and sign-in limits |
| `AFTERMATH_TRUSTED_PROXY_HOPS`, `AFTERMATH_WEB_PROXY_HOPS`, `AFTERMATH_PROXY_SECRET` | the caller's real address for rate limits; check with `/api/request` |
| `AFTERMATH_LOG_FORMAT=json` | one JSON object per line, with a request ID |
| `AFTERMATH_OTEL_ENDPOINT` | OTLP/HTTP endpoint for traces (install the `[otel]` extra) |

## Checking a deployment

- `GET /api/health` answers without sign-in: database status, job backend and version.
- `/metrics` shows scan, analysis and investigation timings, failure rates, cost and the
  benchmark results.
- `/audit` lists every repository access, scan, sandbox run and GitHub write.
