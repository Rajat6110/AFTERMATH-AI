# Aftermath

**See what a change can reach before it ships.**

Aftermath reads a repository, maps how its files and functions depend on each other, and
answers one question for every commit, branch or pull request: *what else could this break?*
Each answer comes with the chain of imports and calls behind it, the tests to run, a risk
score that shows its working, and, if you want, an AI review whose every claim is checked
against the code.

<p align="center">
  <img src="docs/screenshots/intro.gif" alt="The intro: a change goes off in the dark, its shockwave lights up the code it reaches, and the name settles." width="640">
</p>

**Live:** https://aftermath-web-wu84.onrender.com. Anyone can create an account; what you
connect is visible only to you. It runs on a free tier, so the first visit after a quiet spell
takes about a minute while the server wakes up.

## Why

Code review shows the lines that changed, not the code that depends on them. A one-line edit
to a shared helper can break a module the reviewer never opens. Aftermath follows those
dependencies for you, and only says something is at risk when it can point to the line that
links it to the change.

## A tour

<img src="docs/screenshots/explorer-galaxy.jpg" alt="Django's 300 most important files laid out as a two-armed spiral galaxy, with the most depended-on files glowing in the core." width="100%">

**The dependency map is a galaxy.** Every Python, JavaScript and TypeScript file is a star.
The files the rest of the code leans on most form the bright core. Groups of files that mostly
talk to each other are strung along the spiral arms. Links stay as faint threads until you
point at a file.

<img src="docs/screenshots/explorer-selected.jpg" alt="flask/app.py selected: mint comets flow in from the files that import it, violet comets flow out to the files it imports; the inspector lists importers with the source line of each." width="100%">

**Pick a file and its connections light up.** Mint comets stream in from the files that import
it, and violet comets stream out to the files it uses. The inspector shows every link with the
exact line that creates it, who owns the file, and which tests reach it.

<img src="docs/screenshots/change-analysis.jpg" alt="Analysis of a zustand commit: changed symbols with old and new signatures, the blast radius and a risk score broken into six factors." width="100%">

**Every change gets a blast radius.** Changed lines become changed functions and classes. The
cone of affected files follows imports, calls, subclassing, decorators, pytest fixtures and
barrel re-exports. Risk is scored from six factors, each showing its points and why.

<img src="docs/screenshots/explorer-blast.jpg" alt="The blast cone of a zustand commit on the galaxy: the changed file glows red, affected files orange, with comets travelling outward." width="100%">

**And the blast shows on the map**, travelling outward from the change.

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/explorer-matrix.jpg" alt="Dependency matrix of Django's folders, with folders that depend on each other in amber."></td>
    <td width="50%"><img src="docs/screenshots/dashboard.jpg" alt="The dashboard: a one-line summary, hotspot sparklines and recent change analyses."></td>
  </tr>
  <tr>
    <td>The matrix: which folders depend on which, with tangles in amber.</td>
    <td>The dashboard: what is being watched, hotspots, and recent analyses.</td>
  </tr>
</table>

## Using Aftermath, feature by feature

What works on the free live deployment, and what needs a one-time step from you:

| Feature | On the live site |
|---|---|
| Accounts, repositories, explorer, matrix, change analysis (commit, compare, pull request, diff), risk, recommended tests, hotspots, metrics, audit log | Works |
| AI investigation | Works with **your own** provider key, added in **Settings → Your AI key** (OpenRouter and Groq have free models). The server's own key is used only for its owner |
| Running generated tests | Needs a host with Docker. The free host has none, so each test offers **Copy test** with the command to run it yourself |
| Pull request check runs, review comments, sign in with GitHub, private repositories | Needs the GitHub App: **Settings → Create GitHub App**, two clicks (see [Pull requests on GitHub](#pull-requests-on-github)) |

### Accounts and signing in

<img src="docs/screenshots/sign-in.jpg" alt="The sign-in page: a field of stars where a change sends out rings, with the headline and the sign-in form." width="100%">

1. Open the site, choose **Create account**, and enter an email and a password of at least 10
   characters. Next time, **Sign in** with the same two. Once the server's GitHub App exists,
   **Sign in with GitHub** works too.
2. The first page of each browser session plays a short intro. Click or press any key to skip it.
3. Your name is at the top right. Its menu opens your settings and signs you out.

**What each account sees.** Your repositories, analyses, investigations, tests, metrics and
audit events are yours alone: other accounts get *not found* for them, as if they did not
exist. An account can be deleted, with everything made from it, in **Settings → Your account**.

**Your AI key.** AI investigations run on a key you add in **Settings → Your AI key**
(Anthropic, OpenAI, Gemini, OpenRouter, Groq, Together, DeepSeek, Mistral or Fireworks). It is
stored encrypted, shown back only as its last four characters, and used only for your own
investigations. Everything else works without one.

**Limits per account** on the shared server: 3 repositories, each up to 50 MB and 2,000 files,
public GitHub repositories only; 30 change analyses and 5 AI investigations a day. Hitting one
says which, and what to do.

**The server's owner** signs in with **Run this server? Sign in with the owner password**
(`AFTERMATH_AUTH_PASSWORD`) and carries an **Owner** badge. Only the owner sees every
repository, uses the server's own AI keys, GitHub App and token (so private repositories and
pull request checks are the owner's), and changes server settings. Other accounts never reach
those secrets: a job for another account runs with them removed.

### Connecting a repository

<img src="docs/screenshots/connect.jpg" alt="The Connect a repository dialog, cloning with live progress." width="100%">

1. On **Overview**, press **Connect repository**.
2. Type `owner/name` or a GitHub URL, optionally a branch, and press **Connect and scan**.
3. Watch the scan: clone, read the tree, parse, map the dependencies. Press **Open repository**
   when it finishes, or **Keep scanning in background**.

Secret-looking files (`.env`, keys, credentials) are listed but never read. Vendored folders,
generated files, binaries and very large files are skipped, each with a reason. Private
repositories need the GitHub App installed on them, or a read-only token in
`AFTERMATH_GITHUB_TOKEN`.

### The dashboard

**Overview** opens with a sentence: how many repositories, files, lines and languages are
being watched. Below it:

- **Hotspots:** files that change often *and* that other files depend on, with a weekly
  sparkline of commits. Pick another repository from the menu. Click a file to open it in the
  explorer.
- **Change analyses per week**, with high-risk ones in red.
- **Recent change analyses** and every repository's card.

### A repository's page

<img src="docs/screenshots/repository.jpg" alt="A repository page: languages, file tree, hotspots, contributors and recent commits." width="100%">

- Browse the **file tree**; click a file to read it.
- See languages, contributors, recent commits and what was left out.
- **Re-scan** after new commits. **Remove** deletes the repository and its index.
- The **GitHub** card sets what Aftermath may write to this repository's pull requests.

### Exploring the dependency map

Open **Explorer** and pick a repository at the top right.

<p align="center">
  <img src="docs/screenshots/galaxy.gif" alt="The galaxy forming, then a file selected with comets flowing along its links." width="400">
</p>

- **Move around:** drag to pan, scroll to zoom, or use the buttons at the bottom right. The
  last button pauses the motion.
- **Select a file:** click a star or one of the **Hot files**. The inspector lists who imports
  it, what it imports, external packages, the tests that reach it, its symbols, and its
  **ownership** (the CODEOWNERS rule and the people who changed it most).
- **See the code behind a link:** click any evidence line; the source opens at that line.

  <img src="docs/screenshots/source-drawer.jpg" alt="The source drawer open at the line that creates a dependency." width="100%">

- **Search:** type a file, class or function name and pick a result.
- **Symbols:** switch from **Files** to **Symbols** for the graph of functions and classes.
- **Matrix:** see which folders depend on which. Folders that depend on each other are amber.
  Click a folder to show only its files on the graph.
- **Cycles:** files that import each other. Turn on **Cycles** to light them up, or pick one
  from the **Import cycles** list.
- **Tests** shows or hides test files; **Top 300** sets how many files to draw (up to 3,000).

### Analysing a change

<img src="docs/screenshots/changes.jpg" alt="The Changes page: pick a repository, then a commit, a comparison, a pull request or a pasted diff; recent analyses on the right." width="100%">

On **Changes**, pick a repository, then one of four ways in:

1. **Commit:** click one of the recent commits, or type a commit sha and press **Analyse commit**.
2. **Compare:** two branches or commits, base and head.
3. **Pull request:** pick an open pull request on GitHub.
4. **Paste diff:** paste a unified diff (`git diff` output) and press **Analyse diff**.

The result shows:

- **Changed code:** each changed function, class or method, and what kind of change it is.
  Cosmetic edits (comments, formatting) never count as impact.
- **Blast radius:** how many files are reached, how far away, and how many tests to run.
- **Risk:** low, medium or high, from six scored factors, each with its reason.
- **Affected files:** each with the shortest chain back to the change and the line behind
  every link. Guessed links are labelled *inferred*.
- **Recommended tests,** nearest first, with a command to copy.
- **Diff:** switch between **Unified** and **Split**.
- **Show on graph:** opens the explorer with the cone drawn on the galaxy.

From the explorer, the **Blast a diff** card analyses a recent commit in one click.

### Investigating with AI

<img src="docs/screenshots/investigation.jpg" alt="An investigation of a live commit: five agents in order with their tool calls, then the report's score cards." width="100%">

1. On a change analysis, press **Investigate with AI**. The arrow next to it picks the provider
   and model for this run.
2. Watch five agents work in order: repository analysis, dependency mapping, impact
   assessment, test generation and review. Every tool call they make is listed live.
3. Read the report: score cards, a headline, findings with their evidence (click a reference
   to see the code before and after), open questions, and any claims that were removed
   because their evidence did not match the code.

   <img src="docs/screenshots/investigation-report.jpg" alt="The report: risk from the rules engine, the summary, findings and open questions." width="100%">

4. Mark each finding **Right** or **Wrong**. The share marked wrong is the agents' measured
   mistake rate, on the **Agents** page.
5. **Export** the report as Markdown, JSON or PDF (print). **Re-run** starts a fresh one.

When the agents find nothing likely to break, the report says so. A low-risk change often
ends that way.

### Generated tests

<img src="docs/screenshots/tests.jpg" alt="The Generated tests page." width="100%">

Investigations propose up to three tests for what they find. They appear on **Tests** and on
the investigation.

- **Read the test** before anything else.
- With Docker on the server, **Approve & run** runs it once before and once after the change,
  with no network, a read-only file system and a time limit. The result says whether it
  **catches** the change, **guards** existing behaviour, or is broken.
- Without Docker (as on the free host), **Copy test** copies it, and the card shows where to
  save it and the command to run it in your own clone.
- **Reject** removes a test you don't want.

### Pull requests on GitHub

<img src="docs/screenshots/settings.jpg" alt="Settings: the GitHub card with three steps, Create GitHub App, install it, choose what Aftermath may write." width="100%">

1. In **Settings → GitHub**, press **Create GitHub App** (optionally for an organization).
   GitHub shows the App with the right permissions and the webhook already pointing at
   Aftermath; confirm, and you come back automatically.
2. Press **Install on GitHub** and choose the repositories. Private repositories can then be
   connected and scanned too. Sign in with GitHub is on for the account that created the App.
3. On each repository's page, in the **GitHub** card, choose what Aftermath may write:

   <img src="docs/screenshots/repo-github.jpg" alt="A repository's GitHub card with switches for check runs, review comments and failing on high risk." width="100%">

   - **Post a check run on pull requests:** risk, blast radius, top findings and tests to run.
   - **Allow review comments you approve.**
   - **Fail the check on high risk.**

   Everything is off until you turn it on.
4. Every new or updated pull request is analysed automatically. On an investigation of a
   pull request, **Draft comments from findings** writes line comments; edit them and press
   **Post to pull request**, one at a time.

On a free host that sleeps, the first webhook after a quiet spell can time out. Use
**Redeliver** in the App's Advanced settings on GitHub.

### Agents, metrics, audit log and settings

- **Agents:** what each agent does, its tools, average time and cost, and the mistake rate
  from your Right/Wrong marks.

  <img src="docs/screenshots/agents.jpg" alt="The Agents page: the five agents in order with their tools and averages, and the human review panel." width="100%">

- **Metrics:** benchmark scores, hand-recorded measurements with their targets, and live
  timings, failure rates and AI cost.
- **Audit log:** every repository access, scan, analysis, sandbox run, GitHub write and
  sign-in, newest first.

  <img src="docs/screenshots/audit-log.jpg" alt="The audit log." width="100%">

- **Settings:** for an account, your AI key, your limits and account deletion; for the owner,
  GitHub, AI providers (which have keys, and their default models). Both see what is never read
  or skipped, and what each language supports.

### On a phone

<img src="docs/screenshots/mobile-menu.jpg" alt="The phone menu open over the dashboard." width="300" align="right">

The sidebar becomes a menu button in the top bar. Every page works at phone width; the
explorer is easiest on a larger screen.

<br clear="right">

## Measured, not claimed

<img src="docs/screenshots/metrics.jpg" alt="The metrics page: benchmark precision and recall bars, hand-recorded measurements with targets, and live timings." width="100%">

| Measurement | Result | Target |
|---|---|---|
| Dependency edges, Python and TypeScript benchmarks | precision 1.00, recall 1.00 | precision ≥ 0.95 |
| Affected files, Python scenarios | recall 1.00, precision 0.97 | recall ≥ 0.85 |
| Affected files, TypeScript scenarios | recall 0.92, precision 1.00 | recall ≥ 0.85 |
| Mutation test on Aftermath's own code (held-out sample) | 97.3% of failing tests recommended | ≥ 85% |
| Change analysis on Django (2,944 files, 59-file diff) | 5.4 s | < 20 s |
| AI references verified (2 real investigations) | 39 of 39 | all |
| AI investigation time, free model | 153 s on the live site; 207–230 s in two earlier runs | < 180 s |
| Generated tests green before the change | 2 of 4, none catching it | ≥ 60% (missed) |

The test suite checks the analyzers against hand-labelled benchmark repositories and fails if
the scores drop. [ROADMAP.md](ROADMAP.md) explains the misses and what changed since.

## How it works

```mermaid
flowchart LR
  GH[(GitHub)] -->|clone, webhooks| API
  subgraph Aftermath
    API[FastAPI API] --> Jobs[Scan and analysis jobs]
    Jobs --> Parse[Parsers<br/>Python ast · tree-sitter]
    Parse --> Graph[Dependency graph]
    Graph --> Impact[Blast cone · risk · tests]
    Impact --> Agents[AI agents<br/>grounding checked in code]
    Agents --> Sandbox[Docker sandbox<br/>approved tests only]
    API --> DB[(PostgreSQL)]
  end
  Web[Next.js web app] -->|/api| API
  API -->|check runs, approved comments| GH
```

- **Backend:** Python 3.12+, FastAPI, SQLAlchemy and Alembic, PostgreSQL. Jobs run inside the
  API or on a Redis worker (arq).
- **Analysis:** Python's own `ast` parser for Python; tree-sitter for JavaScript and
  TypeScript, with tsconfig paths, monorepo workspaces and barrel files.
- **AI:** eleven providers (Anthropic, OpenAI, Gemini, OpenRouter, Groq, Together, DeepSeek,
  Mistral, Fireworks, Ollama and any OpenAI-compatible endpoint). Agents have read-only tools,
  and every evidence reference is checked against the repository before a person sees it.
- **Web:** Next.js, React, Tailwind CSS and TanStack Query; Sigma.js with graphology for the
  galaxy; Motion and Lenis for animation and smooth scrolling. Type is GitHub's Mona Sans and
  Hubot Sans with Geist Mono for code, on a true black theme.
- **Safety:** read-only bare clones, secret files listed but never read, sign-in with rate
  limits, an audit log, encrypted GitHub App credentials, and an approval gate in front of
  anything that runs code.

Design decisions are written up in [docs/adr](docs/adr/).

## Run it yourself

**Everything, with Docker:**

```bash
docker compose up --build
```

Then open http://localhost:3000. To use AI investigation, set one provider's key, for example
`AFTERMATH_OPENROUTER_API_KEY` and `AFTERMATH_AI_PROVIDER=openrouter`.

| Guide | What's in it |
|---|---|
| [Deployment](docs/deploy.md) | Free hosting on Render (blueprint included), or the web app on Vercel |
| [Development](docs/development.md) | Running from source, tests, benchmarks |
| [Configuration](docs/configuration.md) | Every `AFTERMATH_` setting |
| [Features](docs/features.md) | Everything Aftermath does, in detail |
| [API reference](docs/api.md) | Every endpoint, generated from the code |
| [Roadmap](ROADMAP.md) | The five phases, with exit criteria and measurements |

## Repository layout

```
backend/     FastAPI API, jobs, analyzers, impact engine, agents, sandbox, GitHub App
web/         Next.js app: dashboard, explorer, change analysis, investigations
benchmarks/  hand-labelled repositories and scenarios, mutation and AI evaluations
docs/        guides, API reference, design decisions, screenshots
render.yaml  free-tier deployment blueprint
```

## Status

All five phases are built, and every feature above was checked on the live site. Still open:

- A GitHub App pointed at the live site, which you create in **Settings** (two clicks).
- Teams and shared workspaces. Each account is private to one person; sharing a repository
  between accounts is not built yet.
- Generated-test quality on a stronger model.
