# Aftermath

**See the blast radius of a change before it ships.**

Aftermath reads a repository, maps how its files and functions depend on each other, and
answers one question for every commit, branch or pull request: *what else could this break?*
Each answer comes with the chain of imports and calls behind it, the tests to run, a risk
score that shows its working, and, if you want, an AI review whose every claim is checked
against the code.

<p align="center">
  <img src="docs/screenshots/galaxy.gif" alt="The dependency explorer: files appear as stars in a spiral galaxy, the most depended-on in the bright core. Selecting a file sends comets along its imports." width="400">
</p>

**Live demo:** https://aftermath-web-wu84.onrender.com. Sign-in is required. It runs on a free
tier, so the first visit after a quiet spell takes about a minute to wake up.

## Why

Code review shows the lines that changed, not the code that depends on them. A one-line edit
to a shared helper can break a module the reviewer never opens. Aftermath follows those
dependencies for you, and only says something is at risk when it can point to the line that
links it to the change.

## A tour

### The dependency map, as a galaxy

<img src="docs/screenshots/explorer-galaxy.png" alt="Django's 300 most important files laid out as a two-armed spiral galaxy, with the most depended-on files glowing blue-white in the core." width="100%">

Every Python, JavaScript and TypeScript file is a star.

- **Core:** the files the rest of the code leans on most sit in the bright core.
- **Arms:** groups of files that mostly talk to each other (found with Louvain community
  detection) are strung along the spiral arms.
- **Links:** links stay as faint threads until you point at a file.
- **Motion:** the galaxy forms with a short burst, turns slowly while you aren't interacting,
  and twinkles. A play/pause button turns the motion off, and it stays off for anyone who has
  asked their system to reduce motion.

<img src="docs/screenshots/explorer-selected.png" alt="flask/app.py selected: mint comets flow in from the files that import it, violet comets flow out to the files it imports; the inspector lists importers, ownership and tests." width="100%">

**Pick a file and its connections light up.**

- **Comets:** mint comets stream in from the files that import it, and violet comets stream out
  to the files it uses.
- **Inspector:** shows every link with the exact source line behind it, who owns the file
  (CODEOWNERS and git history), and which tests reach it.

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/explorer-matrix.png" alt="Dependency matrix of Django's folders, with folders that depend on each other in amber."></td>
    <td width="50%"><img src="docs/screenshots/dashboard.png" alt="Dashboard with hotspot sparklines and recent change analyses."></td>
  </tr>
  <tr>
    <td><b>Matrix view.</b> Dependencies between folders, ordered so the most depended-on come last. Folders that depend on each other show in amber.</td>
    <td><b>Hotspots.</b> Files that change often <i>and</i> that much of the code depends on, with weekly commit sparklines and risk per week.</td>
  </tr>
</table>

### Change analysis

<img src="docs/screenshots/change-analysis.png" alt="Analysis of a zustand commit: changed symbols with old and new signatures, a blast radius dial and a risk score broken into six factors." width="100%">

Pick a commit, compare two branches, choose an open pull request, or paste a diff.

1. **Changed symbols.** Changed lines are mapped to the functions, classes and methods they
   belong to. Each change is classified: added, removed, renamed, signature changed, body
   changed, moved, or cosmetic (comments and formatting never count as impact).
2. **The blast cone.** Aftermath walks the dependency graph backwards from what changed:
   imports, calls, subclassing, decorator registration, pytest fixtures and barrel re-exports.
   Every affected file shows the shortest chain back to the change, with the source line of each
   link. Links that are guessed rather than resolved are labelled *inferred*.
3. **Risk.** Low, medium or high, from six scored factors: reach, interface change, shared
   module, test coverage gap, churn and analysis confidence. Each factor shows its points and why.
4. **Tests to run.** The nearest tests first, with a command you can copy.

<img src="docs/screenshots/explorer-blast.png" alt="The blast cone of a zustand commit on the galaxy: the changed file glows red, affected files orange, with comets travelling outward along the links." width="100%">

**Show on graph** puts the cone on the galaxy: the changed file glows red, affected files turn
orange, and comets travel from the change out to everything it can reach.

### AI investigation, with every claim checked

*Investigate with AI* runs five agents over an analysed change:

| Agent | What it does |
|---|---|
| Repository analysis | Writes an architecture brief, cached per revision |
| Dependency mapping | Reads the code behind each link and confirms or rejects it |
| Impact assessment | Reports concrete consequences of the change |
| Test generation | Writes up to three tests |
| Review | Drops unsupported claims and writes the summary |

The agents only have read-only tools that return code with its file and line. **Grounding is
enforced in code, not trusted to the model:** every reference (file, line, side of the change,
exact text) is checked against the repository, and a finding with no matching reference is
removed and listed with the reason. Eleven providers work: Anthropic, OpenAI, Gemini,
OpenRouter, Groq, Together, DeepSeek, Mistral, Fireworks, local models through Ollama, and any
OpenAI-compatible endpoint.

Generated tests never run until a person approves them. They then run in Docker on both sides
of the change: no network, read-only files, resource limits and a non-root user. The result
says whether the test **catches** the change, **guards** existing behaviour, or is broken.

### Pull requests

A GitHub App analyses every pull request on a connected repository. If the repository allows
it, Aftermath posts a check run with the risk, the blast radius, the top findings and the tests
to run. It also drafts review comments on specific lines, which a person edits and posts one
click at a time. Every GitHub write is off until someone turns it on, and every write is
audited.

### Measured, not claimed

<img src="docs/screenshots/metrics.png" alt="The metrics page: benchmark precision and recall bars, hand-recorded measurements with targets, and live timings." width="100%">

The test suite checks the analyzers against hand-labelled benchmark repositories and fails if
the scores drop. The **Metrics** page shows those scores, the measurements taken by hand, and
live timings, failure rates and AI cost.

| Measurement | Result | Target |
|---|---|---|
| Dependency edges, Python and TypeScript benchmarks | precision 1.00, recall 1.00 | precision ≥ 0.95 |
| Affected files, Python scenarios | recall 1.00, precision 0.97 | recall ≥ 0.85 |
| Affected files, TypeScript scenarios | recall 0.92, precision 1.00 | recall ≥ 0.85 |
| Mutation test on Aftermath's own code (held-out sample) | 97.3% of failing tests recommended | ≥ 85% |
| Change analysis on Django (2,944 files, 59-file diff) | 5.4 s | < 20 s |
| AI references verified (2 real investigations) | 39 of 39 | all |
| AI investigation time on a free model | 207–230 s | < 180 s (missed) |
| Generated tests green before the change | 2 of 4, none catching it | ≥ 60% (missed) |

The two misses are real; [ROADMAP.md](ROADMAP.md) explains them and what changed since.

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
- **Web:** Next.js, React, Tailwind CSS and TanStack Query; Sigma.js with graphology for the
  galaxy; Motion and Lenis for animation and smooth scrolling; Geist Sans and Geist Mono type on
  a true black theme.
- **Safety:** read-only bare clones, secret files listed but never read, sign-in with rate
  limits, an audit log, and an approval gate in front of anything that runs code.

Design decisions are written up in [docs/adr](docs/adr/).

## Run it

**Everything, with Docker:**

```bash
docker compose up --build
```

Then open http://localhost:3000. To read private repositories, set `AFTERMATH_GITHUB_TOKEN` to
a read-only token. To use AI investigation, set one provider's key, for example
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

All five phases are built. Still open:

- Running the GitHub App against real pull requests. It's tested end to end against a
  recorded GitHub, not yet live.
- Teams and workspaces. One installation is one team.
- Re-measuring AI investigation time and test quality on a paid model.
