# AFTERMATH — Product & Engineering Roadmap

> **Understand. Analyze. Prevent.**
> AI-powered codebase intelligence that shows you the *blast radius* of a change **before** it ships.

This roadmap turns the *Aftermath AI Project Proposal* into **5 build phases**. Each phase ends with a **working, demo-able screen** that matches the reference designs (Dashboard, Dependency Explorer, Change Analysis, AI Investigation), so the product looks finished early and gets deeper with every phase.

---

## 0. What I see in the references

| Reference | What we take from it |
|---|---|
| **"BISO / Cartographer — Causal graph"** | The overall **look**: near-black navy canvas, teal accent, thin 1px borders, rounded cards, grouped left sidebar with live-status dots, a "control plane" top bar with `live` / `system nominal` pills. Three-column explorer: **Stats + Hot files** (left) · **force graph** (center) · **Inspector + "Blast a diff"** (right). Legend: hot / selected / blast cone / seed. |
| **"CodeFlow" graph** | The **power-user explorer**: folder clusters drawn as hulls, curved edges, node size = importance, a right panel with **Blast radius** (`impact: N files`), connections, ownership and **functions list with complexity/line badges**, a left file tree + health score (`48/100`) + language bar. Layout modes tabs (Graph / Treemap / Matrix / Tree / Flow / Cycles / Bundle). |
| **"Repositories Overview"** | **Dashboard** = grid of repo cards: name, status badges, last analysis, stats rows (deps, risk, coverage), contributor avatars, hover popover with recent changes. |
| **"Refactor API Links Route…" PR** | **Change Analysis** = GitHub-style split diff with a file tree (changed files flagged), PR header/badges, and a side rail of impacted files + risk notes. |
| **"Scout — Final Report"** | **AI Investigation** = left column of agent steps (timeline/log), main column with **score cards** (Performance / Accessibility / Security-style → for us: *Reach / Interface / Coverage / Confidence*), a **risk bar**, "What's found" bullet list, generated test code block, and a findings table with severity chips. |

**Design principle:** deterministic evidence first, AI explanation second. Every number on screen is clickable down to the line of code that produced it.

---

## 1. Visual design system (applies to every phase)

> **Revised at the end of Phase 5.** The teal-on-navy look below read as generic, so the app moved to an *observatory* theme:
> - a true black page (`#000000`) with surfaces lifted by hairlines of light (`rgb(255 255 255 / 0.08)`) and starlight text (`#EDEDEF`);
> - colour kept for signal, along a star-temperature spectrum: Rigel blue-white `#A5B8FF` for focus, selection and the current page; mint `#5BD39A` ok; amber `#F2C14E` warn; ember `#FF9440` blast; red giant `#FF5A4E` changed / high risk; violet `#B49CFF` imports and AI content;
> - Geist Sans for the interface and Geist Mono for code, paths and hashes; sentence-case headings and labels instead of tracked capitals;
> - motion with Motion and Lenis: pages rise out of a soft blur, the sidebar highlight glides between items, numbers count up, dialogs and drawers slide in and out, page scrolling is smooth, and the logo sends a shockwave ring on load; all of it honours reduced-motion settings.
>
> The tables below record the original Phase 1 system.

**Palette (dark only for MVP)**

| Token | Value | Use |
|---|---|---|
| `--bg` | `#070B10` | app background |
| `--panel` | `#0C121A` | cards |
| `--panel-2` | `#101823` | nested surfaces, code blocks |
| `--border` | `#1B2633` | 1px card borders |
| `--text` | `#E6EDF3` | primary text |
| `--muted` | `#7D8B99` | secondary text, labels |
| `--accent` | `#2DD4BF` (teal) | selection, active nav, "hot" nodes, primary buttons |
| `--blast` | `#FB923C` (orange) | blast cone / affected files |
| `--seed` | `#F87171` (red) | files touched by the diff, High risk |
| `--warn` | `#FACC15` | Medium risk |
| `--ok` | `#4ADE80` | Low risk, passing tests |
| `--info` | `#818CF8` | agent / AI-generated content |

**Type:** IBM Plex Sans (UI) + IBM Plex Mono (paths, code, numbers). Section labels in small caps tracking-wide (`STATS`, `HOT FILES`, `BLAST A DIFF`).
**Components:** `Card`, `StatRow`, `Pill` (live / nominal / severity), `HotFileRow` (flame icon + mono path + count), `Legend`, `RiskChip`, `ScoreCard`, `AgentStep`, `DiffView`, `GraphCanvas`, `EmptyState` (dashed border, like *Nothing selected*).
**Icons:** lucide. **Motion:** subtle — node hover glow, pulse on `live` dot, streaming agent steps.

**App shell (built in Phase 1, reused forever)**

```
┌────────────────┬─────────────────────────────────────────────────────────┐
│ ◉ AFTERMATH    │ ((•)) CONTROL PLANE                 [⌁ live] [● nominal] │
│ codebase intel ├─────────────────────────────────────────────────────────┤
│                │ SECTION LABEL                                           │
│ WORKSPACE      │ Page title                                    [⌁ live]  │
│ ▦ Overview     │ One-line explanation of what this screen does.          │
│ ⌂ Repositories │                                                         │
│ ⑂ Explorer   ● │   ...page content (cards / graph / diff / report)...    │
│ ± Changes      │                                                         │
│ ✦ Investigate● │                                                         │
│ ✓ Tests        │                                                         │
│ SYSTEM         │                                                         │
│ ⚙ Agents       │                                                         │
│ ≋ Audit log    │                                                         │
│ ⚙ Settings     │                                                         │
└────────────────┴─────────────────────────────────────────────────────────┘
```

---

## 2. Target architecture

```
 GitHub App / repo URL / PR webhook
            │
            ▼
 ┌─────────────────────┐   ┌───────────────────────┐
 │ Ingestion service   │──▶│ Job queue (Redis+arq) │──▶ worker pool
 │ clone, permissions, │   └───────────────────────┘
 │ secret-path filter  │
 └─────────┬───────────┘
           ▼
 ┌─────────────────────┐   ┌──────────────────────────────┐
 │ Parser / analyzer   │──▶│ PostgreSQL                   │
 │ Python AST → Tree-  │   │ repos, revisions, files,     │
 │ sitter (P5)         │   │ symbols, dependency_edges,   │
 └─────────┬───────────┘   │ runs, findings, tests, audit │
           ▼               └──────────────────────────────┘
 ┌─────────────────────┐
 │ Graph service       │  NetworkX in-memory per revision (cached),
 │ indegree, cones,    │  relational edge tables as source of truth
 │ cycles, clusters    │
 └─────────┬───────────┘
           ▼
 ┌─────────────────────┐   ┌───────────────────────────────┐
 │ Impact engine       │──▶│ LangGraph orchestration        │
 │ diff → symbols →    │   │ 5 agents, Claude via official │
 │ transitive cone →   │   │ Anthropic SDK, evidence-only  │
 │ rules-based risk    │   │ tools, streamed over SSE      │
 └─────────────────────┘   └──────────────┬────────────────┘
                                          ▼
                           ┌───────────────────────────────┐
                           │ Sandboxed test runner (Docker,│
                           │ no network, CPU/mem caps)     │
                           └──────────────┬────────────────┘
                                          ▼
                     FastAPI (REST + SSE) ──▶ Next.js dashboard
```

### Tech stack (locked)

| Layer | Choice | Why |
|---|---|---|
| Backend API | **Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 + Alembic** | as proposed; same language as the analyzer |
| Jobs | **Redis + arq** (async workers) | long scans and agent runs off the request path |
| DB | **PostgreSQL 16** (edge tables; `pgvector` optional later) | one store; graph lives in relational edges |
| Graph compute | **NetworkX** (server) | indegree, reverse-reachability cones, SCC/cycles, Louvain clusters |
| Parsing | **Python `ast`** (P2) → **Tree-sitter** (P5, JS/TS) | start precise, then go wide |
| Agents | **LangGraph** state machine + **Anthropic Python SDK** (`claude-opus-5-5`, adaptive thinking, structured outputs) | deterministic orchestration, every node grounded in tool output |
| Test sandbox | **Docker** (`--network none`, read-only FS, CPU/mem/time caps) | as proposed |
| Frontend | **Next.js 15 (App Router) + TypeScript + Tailwind + shadcn/ui** | fast to build the dark card UI |
| Graph viz | **Sigma.js + graphology** (WebGL, ForceAtlas2 in a worker) + **d3** for hulls/overlays | handles 10k+ nodes; matches both graph references |
| Diff viewer | **Monaco DiffEditor** (or `react-diff-view`) | GitHub-like split diff |
| Data fetching | **TanStack Query** + **SSE** for live runs | live dots, streaming agent steps |
| Infra | **Docker Compose** locally → container deploy (Render/Fly/AWS) in P5 | |
| Quality | pytest, ruff, mypy · vitest, Playwright · GitHub Actions CI | |

### Repository layout

One Python package for the whole backend keeps imports simple; each concern is a subpackage.

```
aftermath-ai/
├─ backend/
│  ├─ aftermath/
│  │  ├─ api/              FastAPI routers, schemas
│  │  ├─ jobs/             inline + arq job runners, worker entry point
│  │  ├─ db/               models, sessions, audit trail
│  │  ├─ ingest/           URL validation, safe git access, file filters, scan pipeline  (P1)
│  │  ├─ analyzer/         parsers (python_ast → treesitter), symbols + edges            (P2)
│  │  ├─ graph/            metrics, cones, clusters, cycles                              (P2)
│  │  ├─ impact/           diff parsing, changed symbols, risk rules                     (P3)
│  │  ├─ agents/           LangGraph graph, agent nodes, tools, prompts                  (P4)
│  │  └─ sandbox/          docker test runner                                            (P4)
│  ├─ alembic/             migrations
│  └─ tests/
├─ web/                    Next.js dashboard
├─ benchmarks/             curated repos + ground-truth impact sets (eval)
└─ docker-compose.yml
```

---

## 3. The 5 phases at a glance

| # | Phase | Screen you can demo at the end | Est. |
|---|---|---|---|
| **1** | **Foundation & Repository Ingestion** | **Dashboard** (repo cards) + Repository page with file tree | 2–3 wks |
| **2** | **Code Intelligence & Dependency Explorer** | **Dependency Explorer** (causal graph, hot files, inspector) | 3–4 wks |
| **3** | **Change Impact Engine** | **Change Analysis** (diff + blast radius + explainable risk) | 3 wks |
| **4** | **AI Investigation & Test Assistance** | **AI Investigation** (live agent timeline, final report, generated tests) | 4 wks |
| **5** | **GitHub Integration, Multi-language & Production** | PR checks/comments, Settings, Audit log, deployed app | 3–4 wks |

≈ **15–18 weeks** for one full-stack dev; ~9–10 weeks with two (backend/agents + frontend in parallel).

Proposal mapping: proposal phases 1→P1 · 2+3→P2 · 4→P3 · 5+6→P4 · 7 + "future enhancements" (Tree-sitter, hotspots)→P5.

---

## PHASE 1 — Foundation & Repository Ingestion

**Goal:** a real app shell where a user connects a repository, Aftermath clones it safely, detects languages, and shows it on a polished dashboard.

### Backend
- Monorepo scaffold, Docker Compose (api, worker, web, postgres, redis), CI (lint + test on every push).
- Alembic migrations for `repository`, `revision`, `file`, `analysis_run`, `audit_event`.
- **Repo connection:** (a) public URL or `owner/name`, (b) private repos through a server-side fine-grained token (read-only Contents + Metadata) with a picker of the token's repos. *GitHub OAuth sign-in and the GitHub App install flow move to Phase 5, where they need a registered app and user accounts.*
- **Ingestion job:** shallow clone into a temp workspace → walk tree → language detection (extension + shebang) → `content_hash` per file → store tree.
- **Safety filters on by default:** skip `.env*`, `*.pem`, `*.key`, `id_rsa*`, `secrets.*`, `node_modules/`, `.venv/`, `dist/`, files > 1 MB, binaries. Excluded paths are recorded and shown, never silently dropped.
- Run lifecycle: `queued → cloning → indexing → done | failed`, progress %, emitted over **SSE** (`/runs/{id}/events`).
- API: `POST /repos`, `GET /repos`, `GET /repos/{id}`, `GET /repos/{id}/tree?rev=`, `GET /repos/{id}/commits`, `POST /repos/{id}/scan`.

### Frontend
- Design tokens, fonts, shadcn theme, **AppShell** (sidebar with groups + live dots, control-plane top bar with pills).
- **Dashboard ("Repositories Overview")**
  ```
  Repositories Overview                         [ + Connect repository ]
  [ search… ]                         Sort: Last analyzed ▾
  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌──────────────┐
  │ acme/api   ● │ │ acme/web   ● │ │ tools/cli  ○ │ │ ...          │
  │ main · 2m ago│ │ main · 1h ago│ │ scanning 64% │ │              │
  │ Py 82% TS 18%│ │ ...          │ │ ▓▓▓▓▓▓░░░    │ │              │
  │ Files   412  │ │              │ │              │ │              │
  │ Risk    —    │ │              │ │              │ │              │
  │ ◯◯◯ +3       │ │              │ │              │ │              │
  └──────────────┘ └──────────────┘ └──────────────┘ └──────────────┘
  ```
  Card hover → popover with last 5 commits. Risk/Deps show "—" until later phases fill them.
- **Repository page:** header (name, branch picker, last scan, Re-scan), left **file tree** with language icons + excluded-file badges, right panel with **language bar**, file count, LOC, recent commits list.
- Connect-repository modal (URL or GitHub picker) with live progress.

### Exit criteria
- [x] Connect a public Python repo by URL → scan completes → appears on Dashboard with correct file count and language split.
- [ ] Private repo through a server token (code path in place; needs a real token to verify).
- [x] Secret files are excluded and listed as excluded, and the API refuses to serve them.
- [x] Every repo access written to `audit_event`.
- [x] Tests green on SQLite and PostgreSQL; `docker compose up` brings up the whole stack (verified end to end in a browser).

---

## PHASE 2 — Code Intelligence & Dependency Explorer

**Goal:** Aftermath understands the code — files, classes, functions, imports, calls — and shows it as the interactive causal graph from the references.

### Analyzer (`packages/analyzer`, Python-first)
- `ast` visitor extracts **symbols**: module, class, function, method (name, kind, qualified name, start/end line, signature, docstring, decorators, `is_public`, `is_test`).
- **Edges** with `relationship_type` + `evidence` (file:line snippet) + `confidence`:
  - `imports` (absolute + relative, resolved to repo files; external packages kept as external nodes)
  - `calls` (resolved via import table + local scope; unresolved calls stored with `confidence=low`)
  - `inherits`, `defines`, `tests` (test file → symbol under test, by import + name convention)
- Per-file **parse status** (`ok | partial | failed | unsupported`) — surfaced in UI, never hidden.
- Incremental: re-parse only files whose `content_hash` changed.

### Graph service (`packages/graph`)
- Build file-level and symbol-level graphs per revision; cache in Redis.
- Metrics: **indegree / outdegree** ("hot files" = load-bearing), fan-in of public symbols, **cycles** (SCCs), **clusters** (folder + Louvain), centrality, a **health score** (cycles, god-files, test ratio, parse coverage) → `48/100`-style badge.
- API: `GET /repos/{id}/graph?level=file|symbol&max=300&cluster=`, `GET /nodes/{id}` (neighbors in/out + evidence), `GET /repos/{id}/hotfiles`, `GET /repos/{id}/symbols?q=`.

### Frontend — **Dependency Explorer** (matches "Causal graph")
```
CARTOGRAPHY
⑂ Dependency graph                                              [⌁ live]
Every file and every import. Click a node to see its neighbors.
┌─ STATS ─────────┐ ┌──────────── graph canvas ───────────┐ ┌ NOTHING SELECTED ┐
│ Files      59   │ │        ●   ●                        │ │ Click any node…  │
│ Edges     165   │ │     ●  ◉══◉   ●                     │ └──────────────────┘
│ Shown 59 (300)  │ │    ●  ◉◉◉◉   ●      ●               │ ┌ INSPECTOR ───────┐
├─ HOT FILES ─────┤ │      ◉ ◉  ●                         │ │ logging_setup.py │
│ 🔥 logging.py 22│ │   ●        ●                        │ │ imported by 22   │
│ 🔥 envelope.py13│ │                    ┌ LEGEND ──────┐ │ │ imports 3        │
│ 🔥 base.py    12│ │                    │● hot ● sel.  │ │ │ symbols  ▸ list  │
│ …               │ │                    │● blast ● seed│ │ │ evidence ▸ lines │
└─────────────────┘ └────────────────────┴──────────────┘ └──────────────────┘
```
- Sigma.js WebGL canvas, ForceAtlas2 layout in a web worker; node size = indegree, teal intensity = "hotness".
- Click node → highlight neighbors, dim the rest, open **Inspector** (importers, imports, symbols, evidence lines, open file).
- **Hot files** list (flame icon, mono path, count) — click to focus.
- Toolbar (CodeFlow-style): layout tabs **Graph · Tree · Matrix · Cycles**, level toggle **File / Symbol**, search (⌘K), folder filter, "max nodes" slider, **folder hulls** toggle.
- Left mini file tree + **health score** dial + language bar.
- Code viewer drawer (Monaco read-only) jumping to the evidence line.

### Exit criteria
- [x] On a curated benchmark repo, import-edge **precision ≥ 95%** and call-edge precision ≥ 80% (measured, not claimed). `benchmarks/python_shop`: precision and recall 1.0 for imports, calls, inherits, externals and test links, enforced in CI.
- [x] Graph of 2,000 files renders and stays interactive (≥ 30 fps pan/zoom). Django, 2,944 files and 12,550 edges: about 3.5 s to lay out, 60 fps while idle, smooth panning. Measured in headless Chromium with software WebGL.
- [x] Every edge in the Inspector links to a real file:line (click opens the source with the line highlighted).
- [x] Parse gaps are visible (badge on file + count in Stats).

**Status: done.** Not built yet; moved to later phases:
- Tree, Matrix and folder-hull views.
- Folder filter in the toolbar (the API already supports `folder=`).
- ⌘K shortcut.
- Monaco viewer (the code drawer uses the existing line viewer).
- Running ForceAtlas2 in a web worker (it runs once, synchronously, behind a "Laying out" state).
- Tree-sitter adapter interface.

---

## PHASE 3 — Change Impact Engine

**Goal:** pick a commit, branch comparison, PR, or pasted diff → see changed symbols, the **blast cone** of affected files, and an **explainable, rules-based risk** — no AI required yet.

### Impact engine (`packages/impact`)
- **Diff input:** commit SHA, `base...head`, PR number, or raw unified diff (the "Blast a diff" box).
- Parse hunks → map changed line ranges onto **symbols** of both revisions → classify each change: `added | removed | renamed | signature_changed | body_changed | moved`.
- **Blast cone:** reverse-reachability over the dependency graph from changed symbols (symbol-level first, falls back to file-level), with **depth** (direct = 1, transitive = 2..n) and per-path evidence chain.
- **Test mapping:** which existing tests touch the cone (via `tests` edges + import reach) → "recommended existing tests" with reason.
- **Risk model v1 (deterministic, explainable)** — each factor stored with its value and weight:
  | Factor | Signal |
  |---|---|
  | Reach | # direct + transitive dependants (weighted by depth) |
  | Interface change | public signature changed / symbol removed or renamed |
  | Shared module | changed file is in top-N hot files |
  | Coverage | fraction of cone covered by at least one test |
  | Churn | historical change frequency of touched files (git log) |
  | Parse confidence | share of cone built from low-confidence edges |
  → **Low / Medium / High** + the factor breakdown. Confirmed vs inferred relationships always labeled.
- Persist `analysis_run`, `impact_finding`, `test_recommendation` (existing tests only in this phase).
- API: `POST /repos/{id}/analyses` (`{base, head}` | `{pr}` | `{diff}`), `GET /analyses/{id}`, `GET /analyses/{id}/cone`.

### Frontend — **Change Analysis** (matches the PR diff reference)
```
± Changes › acme/api › #142 Refactor API links route          [High risk ●]
base main ← head feat/links · 6 files · +214 −97        [ Investigate with AI ✦ ]
┌ FILES ──────────┐ ┌──────────── split diff ─────────────┐ ┌ BLAST RADIUS ─────┐
│ ▾ src/          │ │ - def get_links(user):              │ │ 23 files affected │
│   routes.py  ●M │ │ + def get_links(user, *, limit=50): │ │ direct 7 · trans 16│
│   models.py  ●M │ │   ...                               │ ├ RISK  ■■■■■□ High ┤
│ ▾ tests/        │ │                                     │ │ ▲ public sig chg  │
│   test_api.py   │ │ changed symbols: get_links (sig) …  │ │ ▲ hot file (22)   │
└─────────────────┘ └─────────────────────────────────────┘ │ ▼ coverage 61%    │
                                                            ├ RUN THESE TESTS ──┤
                                                            │ tests/test_api.py │
                                                            └───────────────────┘
```
- Change picker: commits list, branch compare, PR list (if GitHub connected), **paste diff**.
- Split/unified diff with changed-symbol gutter markers.
- **Blast radius** panel: counts, risk meter with factor list, affected files grouped by depth, recommended existing tests (copy as `pytest` command).
- **"Show on graph"** → opens the Explorer with **seed (red) → blast cone (orange)** overlay — the exact legend from the reference — plus the **"Blast a diff"** card with example presets on the Explorer itself.
- Dashboard cards now show real **Risk** and **Deps** numbers + a "Recent analyses" strip.

### Exit criteria
- [x] On the benchmark set (commits with known regressions/affected modules), **recall of affected modules ≥ 85%** at depth ≤ 3. Two measurements:
  - **Hand-labelled scenarios.** `benchmarks/python_shop/changes.json` has 9 changes: body, signature, method, rename, deleted module, move, base class, new function, cosmetic only. Recall is **1.00** and precision **0.97**. The one extra file is an *inferred* class-level link. This runs in CI and fails below 85%.
  - **Mutation run.** `benchmarks/mutation_recall.py` breaks one function at a time and runs the real test suite. On Aftermath's own backend (40 random functions, seed 2026), **97.3%** of the test files that failed were recommended (73 of 75). That sample was held out: the rules were tuned on a different one (seed 7, 1.00 after tuning; 0.38 before). Running third-party test suites (click, itsdangerous) was not allowed in this environment, so there is no outside mutation number yet.
- [x] Every affected file shows *why*: the chain from the changed symbol, with the file:line and source text of every link. Inferred links are labelled.
- [x] Risk shows its factors: six factors with points, maximum and a one-line reason each.
- [x] Analysis of a 50-file diff on a 2k-file repo finishes in < 20 s. Django (2,944 files), comparing two commits 20 apart: 59 files with 47 Python, **5.4 s**. A 100-Python-file diff takes 7.6 s.
  *Correction (Phase 5):* the timing holds, but the last Phase 3 tweak was never re-measured on Django. It made every method in the changed file stand in for its class. On that 47-file diff it produced about 1,260 *inferred* findings next to about 680 confirmed ones, within 3 files. Phase 5 added the rule that a guess never builds on a guess, which brings inferred findings down to about 830. Inferred findings are labelled and folded away in the UI, but large repos still show many.

What the measurements changed in the engine:
- **pytest fixtures are dependencies.** A test that takes `client` depends on the `client` fixture in the nearest `conftest.py`.
- **Decorator registration counts as use.** A module-level function under `@router.get` or `@app.route` is used by its module at import time.
- **Constructors reach callers.** `__init__`, `__new__` and `__post_init__` reach every caller of the class.
- **Depth counts files, not symbols.**
- **Test selection follows the cone 8 files deep.** The affected-files list stops at 3.

**Status: done.** Not built yet; moved to later phases:
- References that are not calls (`default=utcnow`, `handlers = {"x": fn}`, `router` attributes) are not edges. This caused the one held-out miss.
- Dependencies always come from the latest scanned revision; analysing an older commit says so in a warning rather than re-scanning its base.
- No mutation recall measured on a third-party repository yet.
- File tree with folders in the diff view (it is a flat list with status letters).
- "Investigate with AI" (Phase 4).

---

## PHASE 4 — AI Investigation & Test Assistance

**Goal:** specialized agents read the **evidence** from Phases 2–3, explain the impact in plain language, find what the rules missed, generate focused tests, run them safely, and produce the **Final Report**.

### Agent system (`packages/agents`)
LangGraph state machine; every node calls Claude through the **official Anthropic Python SDK** (`claude-opus-5-5`, `thinking: {type: "adaptive"}`, streaming, structured outputs via Pydantic schemas). Agents only get **tools that return evidence** — they never see the whole repo raw.

| Agent | Input | Tools | Output |
|---|---|---|---|
| **Repository Analysis** | repo summary, hot files, clusters | `get_module`, `get_symbol`, `read_lines` | architecture brief (cached per revision) |
| **Dependency Mapping** | changed symbols, cone | `get_callers`, `get_callees`, `find_usages`, `read_lines` | verified call paths, low-confidence edges confirmed/rejected |
| **Impact Assessment** | diff, cone, risk factors, verified paths | `read_lines`, `get_tests_for`, `git_blame`, `git_log` | `ImpactFinding[]` (path, severity, explanation, evidence refs) |
| **Test Generation** | findings, existing test conventions | `read_test_file`, `list_fixtures` | `TestRecommendation[]` with code + rationale |
| **Review** | everything above | `verify_evidence(ref)` | drops claims without valid evidence, merges duplicates, writes final report + open questions |

- **Grounding rule:** every finding must cite ≥ 1 `evidence_ref` (file:line @ revision); the Review agent re-checks each one and drops what doesn't resolve.
- **Prompt-injection hygiene:** repo content is passed as quoted data, never as instructions; tools are read-only; output schemas are strict.
- **Cost/latency controls:** prompt caching on the stable architecture brief, effort tuned per agent, per-run token budget, early exit for Low-risk diffs.
- Streaming every step to the UI over SSE (`agent_started`, `tool_call`, `finding`, `agent_done`).

### Test assistance (`packages/sandbox`)
- **Human approval required** before any execution.
- Docker runner: copy repo @ head + generated tests → install deps from lockfile (cached image layers) → `pytest -q --json-report` with `--network none`, read-only base FS, CPU/mem/time limits, non-root user.
- Results stored on `test_recommendation.status` (`proposed | approved | passed | failed | errored`) with logs.

### Frontend — **AI Investigation** (matches "Final Report")
```
✦ Investigation #87 · acme/api #142                       [Export ▾] [Re-run]
┌ AGENT STEPS ─────────┐ ┌ FINAL IMPACT REPORT ─────────────────────────────┐
│ ✓ Repository analysis│ │ ┌ Reach ┐ ┌ Interface ┐ ┌ Coverage ┐ ┌ Confidence┐│
│ ✓ Dependency mapping │ │ │  23   │ │  Breaking │ │   61%    │ │   High    ││
│ ⟳ Impact assessment  │ │ └───────┘ └───────────┘ └──────────┘ └───────────┘│
│   ↳ read_lines …     │ │ RISK  ███████████░░░  HIGH                        │
│ ○ Test generation    │ │ WHAT WE FOUND                                     │
│ ○ Review             │ │ ● get_links() gained a keyword arg; 4 callers …  │
│                      │ │ ● pagination default changes response size …     │
│                      │ ├ GENERATED TESTS ───────────────── [Approve & run]┤
│                      │ │ def test_get_links_default_limit(): …            │
│                      │ ├ FINDINGS ────────────────────────────────────────┤
│                      │ │ HIGH  src/api/feed.py:88   caller passes positional│
│                      │ │ MED   src/jobs/export.py   relies on full list    │
│                      │ └──────────────────────────────────────────────────┘
└──────────────────────┘  Open questions: … · Evidence: 31 refs (all verified)
```
- Left: live agent timeline (expandable tool calls, durations, tokens).
- Main: score cards, risk bar, "What we found", findings table with severity chips (click → jumps to code), generated tests with **Approve & run** → live log → pass/fail.
- Export report as Markdown / PDF / JSON.
- New **Tests** page: all recommendations across analyses, status filters.

### Exit criteria
- [x] 100% of findings in the final report carry evidence that resolves to real code. This is enforced in code, not left to the model. Each reference (path, line, side, exact text) is checked against the repository before and after the Review agent, and a finding with no matching reference is removed and listed with the reason. Tests cover it with a scripted agent that invents claims: both invented claims are removed.
- [ ] Hallucinated-claim rate measured on the benchmark (target < 5% of findings rejected by humans). **Partly measured.** Two real investigations (OpenRouter, `nvidia/nemotron-3-ultra-550b-a55b:free`, `python_shop` scenarios 1 and 2) produced 9 findings. All 39 cited references matched the code, no claim had to be removed, and no finding fell outside the labelled affected files. No person has reviewed them yet, so the human rejection rate is still open. A third scenario hit the provider's free daily limit.
- [ ] Generated tests: ≥ 60% run green on the unchanged base revision, and some catch the seeded regressions. **Missed on the first measurement.** The same two investigations wrote 4 tests, all run in the Docker sandbox: 1 broken (fails on both sides), 1 passes only after the change, and 2 pass on both sides. Both of those passed vacuously, asserting a `TypeError` raised on both sides. That is 2 of 4 green on the base (50%), and none catches the change. The test-writing prompt now requires tests written against the base and forbids asserting exceptions the base doesn't raise. The fix is not re-measured yet.
- [x] Nothing executes without an approval click; the sandbox has no network.
  - The runner refuses any test that is not approved, even when called directly; there is a test for this.
  - A probe test inside the sandbox confirms no network, a read-only workspace and a non-root user.
- [ ] End-to-end investigation on a typical PR < 3 min, cost per run tracked. **Cost is tracked:** per request, per agent and per investigation, against a token budget. **Time missed on a free model:** 207 s and 230 s, mostly queueing on the free tier. A paid model has not been timed.

**Status: built; first real-model measurements in.** Grounding holds (39 of 39 references verified). Investigation time and generated-test quality missed their targets on a free model; both are re-measured from `/metrics` and `benchmarks/investigation_eval.py`. Added after Phase 4: the agents work with eleven providers, not only Claude. Anthropic goes through its SDK. OpenAI, Gemini, OpenRouter, Groq, Together, DeepSeek, Mistral, Fireworks, Ollama and any OpenAI-compatible endpoint go through one adapter. The provider and model are chosen per investigation, and grounding is identical for all of them.

Choices made while building:
- **No LangGraph.** The pipeline is a fixed sequence with early exits. A plain Python sequence plus a written-out tool loop (for per-call events and the budget) needed no framework.
- **Messages API with structured outputs and strict tools.** The final answer comes through `output_config.format`, because forced `tool_choice` is not available on Claude Opus 5.5.
- **Refusal fallbacks are on.** `fallbacks: "default"` retries a classifier decline on a recommended model.
- **AI findings have their own table** (`investigation_finding`) instead of sharing `impact_finding`.

Not built yet; moved to later phases:
- Re-running a test with edits from the UI. A test can be read, approved, re-run or rejected.
- Running generated tests from inside `docker compose`; the worker must run where it can start containers.

---

## PHASE 5 — GitHub Integration, Multi-language & Production

**Goal:** Aftermath runs where developers already work (pull requests), supports more than Python, and is deployed, observable and secure.

### GitHub integration
- **GitHub App** with webhooks (`pull_request`, `push`, `installation`) → auto-analysis on PR open/sync.
- **Check run** summary on the PR: risk level, blast radius count, top 3 findings, link to the full report.
- **Optional review comments** on specific lines — drafted by the Review agent, posted **only after user approval** in the UI (configurable per repo).
- PR list on the Changes page with status chips.

### Multi-language
- **Tree-sitter** adapter in `packages/analyzer` → **JavaScript / TypeScript** first (imports/exports, calls, classes), then Java/Go on demand.
- Language support matrix in Settings; unsupported files clearly labeled.

**Progress: JavaScript / TypeScript done.**
- **Analyzer:** a tree-sitter parser and outline (`analyzer/ts_parser.py`, `impact/ts_outline.py`) and module resolution (`analyzer/js_modules.py`). Both languages go through the same resolver, graph and blast cone as Python.
- **Benchmark (`benchmarks/ts_shop`):** the labels were written before the first run. Edges score precision and recall 1.0. One label was added after the first run: a real call through `await import()` that the first labels missed. Impact scores recall 0.92 and precision 1.0 over 6 scenarios. The one missed file is reached only by guessing a method call and then guessing users of its class; a guess on a guess is deliberately not followed.
- **Cone rules added for JavaScript / TypeScript, kept for Python too:**
  - an import edge stays on the barrel file it names;
  - `export *` re-exports each name the target defines;
  - a module that changes at load time affects every file importing anything from it;
  - a method reached through confirmed links stands in for its class.
  Python mutation recall is unchanged: 0.973 on the held-out sample.
- **Real repositories:**
  - **zustand:** 52 files, 83 dependencies.
  - **zod:** 527 files, 1,461 dependencies, 4,889 symbols.
  - Neither has a failed file. Zustand has 5 files and zod 4 that are *partly parsed*: tree-sitter-typescript 0.23.2 does not know some newer syntax, such as variance annotations (`in T`) and some generic call signatures. 0–6% of each such file is affected, and the rest is analysed.
  - Commit analyses on both repositories take under 1 s and give TypeScript-aware changed symbols, signatures and evidence chains.
- [x] A TypeScript repo produces a usable dependency graph and impact analysis.

### Product completion
- **Settings & Integrations:** GitHub connection, repo permissions, excluded paths, languages, risk-factor weights, agent effort/budget, auto-comment policy.
- **Audit log** page: repo access, analysis runs, every agent tool call, every sandbox execution, every GitHub write.
- **Hotspots over time:** risk & churn trends per module on the Dashboard (sparklines).
- Explorer extras from CodeFlow: **Cycles** view, **Matrix** view, ownership (CODEOWNERS/blame) in Inspector.

**Progress: GitHub integration done (tested against a fake GitHub API; not yet against a real GitHub App).**
- **Webhook:** `POST /api/github/webhook` verifies each delivery with HMAC-SHA256 against the configured secret and refuses it otherwise.
  - `pull_request` (opened, synchronize, reopened, ready for review) queues a pull request analysis.
  - `push` to the default branch queues a rescan.
  - `installation` events link repositories to the App.
- **App authentication:** an RS256 JWT exchanged for installation tokens, cached for 50 minutes. `AFTERMATH_GITHUB_TOKEN` is the fallback. Pull request refs are fetched with the installation token.
- **Check runs:** posted *in progress* when the analysis starts and *completed* with the summary when it ends: risk, blast radius counts, top 3 findings, tests to run, a factor table and a link to the report. The conclusion is success (low risk) or neutral; it is failure on high risk only if the repository opts in. A GitHub error never fails the analysis.
- **Review comments:** drafted from the investigation's findings (rejected ones skipped), anchored on a diff line the finding or its evidence cites, editable, and posted one per click as a line comment on the head commit.
- **Policy per repository**, all off by default: check runs, review comments, and fail on high. Every write and every webhook is audited (`github.*`).
- **Pull request list** on the Changes page shows each PR's Aftermath status. The Settings page shows the App and webhook status.
- **Tests:** 8 tests against a recorded fake GitHub (signature checks; JWT verified with the App's public key). They cover no writes without policy; check run created and completed (well under the 5-minute target locally); GitHub failure; review comments refused until allowed, then posted exactly once; and installation and push events.
- [x] No GitHub write happens without the configured approval (tested).
- [ ] Opening a PR on a connected repo produces a check run with the impact summary in < 5 min. Verified end to end against the fake GitHub API only. A real GitHub App and a public URL for the webhook are needed to verify it live.

**Progress: production readiness done.**
- **Sign-in:** a shared password or GitHub OAuth with an allowlist; signed `HttpOnly` session cookies (`Secure` over https); every route but health, sign-in and the webhook needs a session. The audit log records the signed-in user. Teams and workspaces are not built: one installation is one team.
- **Rate limits:** writes per user per minute, sign-in attempts per address, investigations per day. `X-Forwarded-For` is ignored unless the number of trusted proxies is configured, so a forged header cannot reset the sign-in limit.
- **Observability:** JSON logs with request IDs; OpenTelemetry spans for scans, analyses, investigations, model requests, tool calls and sandbox runs.
- **`/metrics` page:** live timings, failure rates, cost, sandbox verdicts and the human mistake rate, plus benchmark scores recorded by the test suite and the hand-recorded measurements.
- **Security pass:** `pip-audit` and `npm audit` found no known vulnerabilities; a scan of the full git history found no secrets (one stub key in a test fixture). Fixed during the pass: the forged-`X-Forwarded-For` bypass above. Added: security headers on the web app (frame denial, `nosniff`, referrer policy, permissions policy).
- **Deployment:** `render.yaml` deploys the API, web app and Postgres on Render's free tier. Live at https://aftermath-web-wu84.onrender.com, with sign-in on. Verified there: sign-in, scanning zustand (52 files, about 3 s), the explorer, a commit analysis (high risk, 9 affected files, 2.2 s) and the metrics page. An AI investigation reached the provider and stopped cleanly at its free daily limit. Clones lost when a free instance restarts are cloned again on first use.
- **Docs:** `docs/deploy.md` (Render, Docker Compose, Vercel for the web app), `docs/api.md` (generated from the OpenAPI schema) and six ADRs in `docs/adr/`.

**Progress: product completion done, except teams.**
- **Matrix view:** a dependency structure matrix of folders. The folder depth is chosen automatically: the shallowest level with at least 4 folders where none holds more than 60% of the files. Rows import columns; folders most depended on sort last, so a clean layering sits on one side of the diagonal. Folders that depend on each other are amber (Django: 39 such pairs among 22 folders). Clicking a folder filters the graph to it.
- **Cycles:** a list of import cycles next to the existing graph overlay; picking one selects its first file and shows the cycle.
- **Ownership in the Inspector:** the CODEOWNERS rule covering the file (`.github/`, root or `docs/`; last match wins, gitignore-style patterns), and the top authors by commits in the fetched history.
- **Hotspots over time:** on the dashboard and repository page. Files are ranked by commits × √(1 + importers) over the 12 weeks up to the latest commit, each with a weekly sparkline, plus change analyses per week with the high-risk share.

- **Galaxy explorer:** the file graph is laid out as a spiral galaxy. The most depended-on files form the core, Louvain communities take segments of two arms, and links stay faint until a file is in focus. Motion: an intro burst, slow rotation while idle (off above 4,000 links), twinkling, and comets along focused links, blast cones and cycles. Reduced-motion preferences and a pause button turn it off.

**Progress: live and verified.**
- **GitHub App from the UI:** Settings creates the App with GitHub's manifest flow and stores its credentials encrypted (`app_config`, migration 0007). It turns on webhooks, check runs, review comments, GitHub sign-in and private repositories. Tested against a recorded GitHub: state check, conversion, encryption at rest, webhook verification with the saved secret, organisation Apps, environment precedence and disconnecting.
- **Without Docker,** approving a generated test is refused up front, and the card offers the test to copy with the command to run it.
- **Live audit, every feature on the deployed site:** sign-in (wrong password refused), the intro, connecting and scanning a repository, the repository page, the explorer (galaxy, inspector, ownership, source drawer, search, symbols, matrix and folder filter), change analysis by commit, comparison, open pull request (zustand #3615) and pasted diff, split diff, show on graph, an AI investigation of a commit on `event-booking-tdd-system` (153 s on the free model; the agents read the changed files and their tests and found nothing likely to break), Markdown and JSON export, the tests, agents, metrics, audit, investigations and settings pages, the phone menu and sign-out: 30 of 30 steps passed with no browser errors.

Not built: teams and workspaces (one installation is one team).

### Production readiness
- Auth (GitHub OAuth sign-in), teams/workspaces, rate limits.
  *Done after Phase 5:* public accounts (email and password, or GitHub). Every repository has an
  owner and each account sees only its own things; the server's owner keeps the server's AI
  keys, GitHub App and token, and other accounts bring their own AI key (stored encrypted).
  Per-account limits on repositories, size, analyses and investigations. Teams (sharing a
  repository between accounts) are still open.
- Deploy: containers for api/worker/web, managed Postgres + Redis, separate isolated sandbox host.
- Observability: structured logs, OpenTelemetry traces (API → worker → agent → LLM call), metrics dashboard (scan time, run cost, failure rate).
- Security pass: dependency scanning, secrets scanning, sandbox escape review, OWASP checks on API.
- **Benchmark & eval suite in CI**: dependency precision, impact recall, evidence coverage, false-positive rate, latency — published on a `/metrics` page.
- Docs: README, self-host guide, API reference, ADRs.

### Exit criteria
- [ ] Opening a PR on a connected repo produces a check run with the impact summary in < 5 min. Verified against a recorded GitHub API; on the live site it needs the GitHub App, which is now two clicks in Settings.
- [x] No GitHub write happens without the configured approval.
- [x] A TypeScript repo produces a usable dependency graph and impact analysis.
- [x] Open to the public: a fresh account on the live site cannot see the owner's repositories or use the owner's AI key (checked by `web/e2e/live-audit.cjs`).
- [x] Deployed environment with traces, audit log and benchmark numbers visible. Audit log and benchmark numbers are visible on the live site. Traces are emitted when an OTLP endpoint is configured; the free deployment has none.

---

## 4. Data model (cumulative)

```
repository(id, provider, owner, name, default_branch, installation_id, settings_json)
revision(id, repository_id, commit_sha, parent_sha, created_at, scanned_at)
file(id, revision_id, path, language, content_hash, loc, parse_status, excluded_reason)
symbol(id, file_id, name, qualified_name, kind, start_line, end_line, signature, is_public, is_test)
dependency_edge(id, revision_id, source_symbol_id, target_symbol_id, source_file_id, target_file_id,
                relationship_type, confidence, evidence)                      -- P2
analysis_run(id, revision_id, base_sha, head_sha, pr_number, kind, status,
             risk_level, risk_factors_json, started_at, completed_at, cost_usd) -- P3
changed_symbol(id, analysis_run_id, symbol_id, change_kind)                   -- P3
impact_finding(id, analysis_run_id, affected_path, depth, severity,
               explanation, evidence_json, source: rules|agent, verified)     -- P3/P4
agent_step(id, analysis_run_id, agent, tool, input_json, output_summary,
           tokens_in, tokens_out, started_at, ended_at)                       -- P4
test_recommendation(id, analysis_run_id, test_path, kind: existing|generated,
                    rationale, generated_code, status, logs)                  -- P3/P4
audit_event(id, actor, action, target, metadata_json, created_at)             -- P1
```

---

## 5. Cross-cutting rules (every phase)

1. **Evidence or it didn't happen** — every number, edge, finding links to code.
2. **Repo content is untrusted input** — never instructions to agents.
3. **Human in control** — approval before running code or writing to GitHub.
4. **Honest uncertainty** — parse gaps, low-confidence edges, and inferred relationships are labeled.
5. **Measure, don't claim** — the benchmark suite (started in P2, extended each phase) is the source of truth for quality numbers.
6. **Ship a screen every phase** — each phase ends with a demo of a complete, styled page.

---

## 6. Risks & mitigations

| Risk | Mitigation |
|---|---|
| Python call resolution is imprecise (dynamic dispatch) | confidence levels on edges; Dependency Mapping agent verifies low-confidence paths; fall back to file-level cone |
| Huge graphs freeze the browser | WebGL (Sigma), server-side cluster collapse, `max nodes` cap, level-of-detail labels |
| LLM hallucinated findings | evidence-only tools, strict schemas, Review agent verification, eval in CI |
| LLM cost per PR | prompt caching of the architecture brief, effort tuning per agent, skip agents for Low-risk diffs |
| Untrusted code execution | Docker with no network, non-root, read-only FS, time/CPU/mem caps, separate host in prod |
| Scope creep (many languages early) | Python-only until P5; Tree-sitter adapter interface defined in P2 so P5 is additive |

---

## 7. Immediate next steps (Phase 1, week 1)

1. Scaffold monorepo (`apps/api`, `apps/worker`, `apps/web`, `packages/*`, `infra/`) + Docker Compose + CI.
2. Design tokens + AppShell (sidebar, control-plane bar, pills) in Next.js — pixel-match the reference look.
3. DB models + migrations for `repository`, `revision`, `file`, `analysis_run`, `audit_event`.
4. Ingestion job for public repo URLs with secret-path filtering and SSE progress.
5. Dashboard grid wired to real data.

> All metrics, file names and numbers shown in wireframes are illustrative targets, not claims about an implemented system.
