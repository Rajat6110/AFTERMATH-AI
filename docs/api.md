# API reference

Generated from the OpenAPI schema by `docs/gen_api.py`; do not edit by hand.
A running API serves the full interactive schema at `/docs` and `/openapi.json`.

Every route except `/api/health`, `/api/auth/*` and `/api/github/webhook` needs a
signed-in session when sign-in is configured. Writes are rate limited per user.

## Account

| Method | Path | What it does |
|---|---|---|
| `DELETE` | `/api/me` | Delete the account, its repositories and everything Aftermath made from them. |
| `DELETE` | `/api/me/ai-key` | Delete Ai Key |
| `GET` | `/api/me/ai-key` | Get Ai Key |
| `PUT` | `/api/me/ai-key` | Save the person's own key, encrypted. Their investigations use it, and only theirs. |

## Analyses

| Method | Path | What it does |
|---|---|---|
| `GET` | `/api/analyses` | Recent Analyses |
| `DELETE` | `/api/analyses/{analysis_id}` | Delete Analysis |
| `GET` | `/api/analyses/{analysis_id}` | Get Analysis |
| `GET` | `/api/analyses/{analysis_id}/cone` | Get Cone |
| `GET` | `/api/analyses/{analysis_id}/diff` | Get Diff |
| `GET` | `/api/repos/{repo_id}/analyses` | List Repo Analyses |
| `POST` | `/api/repos/{repo_id}/analyses` | Create Analysis |
| `GET` | `/api/repos/{repo_id}/branches` | Branches |
| `GET` | `/api/repos/{repo_id}/pulls` | Pulls |

## Auth

| Method | Path | What it does |
|---|---|---|
| `GET` | `/api/auth/github/callback` | Github Callback |
| `GET` | `/api/auth/github/start` | Github Start |
| `POST` | `/api/auth/login` | Login |
| `POST` | `/api/auth/logout` | Logout |
| `GET` | `/api/auth/me` | Me |
| `POST` | `/api/auth/signup` | Signup |

## Github

| Method | Path | What it does |
|---|---|---|
| `DELETE` | `/api/github/app` | Forget an App created from the UI. Delete it on GitHub too (its settings page). |
| `GET` | `/api/github/manifest` | The form a browser posts to GitHub to create the App in one step. |
| `GET` | `/api/github/manifest/callback` | GitHub sends the browser back here with a one-time code for the new App's credentials. |
| `GET` | `/api/github/status` | Github Status |
| `POST` | `/api/github/webhook` | Webhook |
| `GET` | `/api/investigations/{inv_id}/review-drafts` | List Drafts |
| `POST` | `/api/investigations/{inv_id}/review-drafts` | Draft line comments from the findings. Drafting writes nothing to GitHub. |
| `GET` | `/api/repos/{repo_id}/github` | Repo Github |
| `PATCH` | `/api/repos/{repo_id}/github` | A person decides which GitHub writes Aftermath may make for this repository. |
| `DELETE` | `/api/review-drafts/{draft_id}` | Discard Draft |
| `PATCH` | `/api/review-drafts/{draft_id}` | Edit Draft |
| `POST` | `/api/review-drafts/{draft_id}/post` | A person approves this one comment; it is posted to the pull request now. |

## Graph

| Method | Path | What it does |
|---|---|---|
| `GET` | `/api/repos/{repo_id}/cycles` | Cycles |
| `GET` | `/api/repos/{repo_id}/graph` | Graph |
| `GET` | `/api/repos/{repo_id}/graph/file` | File Detail |
| `GET` | `/api/repos/{repo_id}/health` | Health |
| `GET` | `/api/repos/{repo_id}/hotfiles` | Hot Files |
| `GET` | `/api/repos/{repo_id}/hotspots` | Files that change often and that much of the codebase depends on, with weekly churn. |
| `GET` | `/api/repos/{repo_id}/matrix` | Dependencies between folders: cell [i][j] counts file links from group i to group j. |
| `GET` | `/api/repos/{repo_id}/ownership` | CODEOWNERS owners and the people who changed the file most, from git history. |
| `GET` | `/api/repos/{repo_id}/symbols` | Search Symbols |
| `GET` | `/api/repos/{repo_id}/symbols/{symbol_id}` | Symbol Detail |

## Investigations

| Method | Path | What it does |
|---|---|---|
| `GET` | `/api/agents` | Agents |
| `GET` | `/api/ai/providers` | Every supported provider and whether this server has it configured (never the key). |
| `GET` | `/api/ai/providers/{provider_id}/models` | Ai Provider Models |
| `GET` | `/api/ai/status` | Ai Status |
| `POST` | `/api/analyses/{analysis_id}/investigations` | Create Investigation |
| `GET` | `/api/analyses/{analysis_id}/source` | A file as it is before (base) or after (head) a change, for evidence links. |
| `POST` | `/api/investigation-findings/{finding_id}/verdict` | Set Verdict |
| `GET` | `/api/investigations` | List Investigations |
| `DELETE` | `/api/investigations/{inv_id}` | Delete Investigation |
| `GET` | `/api/investigations/{inv_id}` | Get Investigation |
| `GET` | `/api/investigations/{inv_id}/events` | List Events |
| `GET` | `/api/investigations/{inv_id}/export` | Export Investigation |
| `GET` | `/api/investigations/{inv_id}/stream` | Server-Sent Events: each investigation event as it is written, then ``end``. |
| `GET` | `/api/tests` | List Tests |
| `GET` | `/api/tests/{test_id}` | Get Test |
| `POST` | `/api/tests/{test_id}/approve` | A person approves running this test once. Each run needs its own approval. |
| `POST` | `/api/tests/{test_id}/reject` | Reject Test |

## Metrics

| Method | Path | What it does |
|---|---|---|
| `GET` | `/api/metrics` | Metrics |

## Repositories

| Method | Path | What it does |
|---|---|---|
| `GET` | `/api/repos` | List Repos |
| `POST` | `/api/repos` | Connect Repo |
| `DELETE` | `/api/repos/{repo_id}` | Delete Repo |
| `GET` | `/api/repos/{repo_id}` | Get Repo |
| `GET` | `/api/repos/{repo_id}/commits` | Commits |
| `GET` | `/api/repos/{repo_id}/file` | File Content |
| `GET` | `/api/repos/{repo_id}/runs` | List Runs |
| `POST` | `/api/repos/{repo_id}/scan` | Rescan |
| `GET` | `/api/repos/{repo_id}/tree` | Tree |

## Runs

| Method | Path | What it does |
|---|---|---|
| `GET` | `/api/runs/{run_id}` | Get Run |
| `GET` | `/api/runs/{run_id}/events` | Run Events |

## System

| Method | Path | What it does |
|---|---|---|
| `GET` | `/api/audit` | Audit Log |
| `GET` | `/api/github/repos` | Repositories visible to the configured GitHub token (for the connect picker). |
| `GET` | `/api/health` | Health |
| `GET` | `/api/overview` | Overview |
| `GET` | `/api/request` | What the API sees of the caller's address, so the owner can set |
| `GET` | `/api/settings` | Settings View |
