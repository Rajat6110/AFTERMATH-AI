# Features

Everything Aftermath does today, in detail. The [README](../README.md) has the overview.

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
- **Dependency explorer** (`/explorer`): a WebGL graph of files or symbols, drawn as a spiral
  galaxy.
  - The most depended-on files form the bright core. Louvain communities (files that mostly
    link to each other) take segments of two spiral arms. Unlinked files drift in a halo.
  - Links are faint threads until a file is hovered or selected; then comets flow along its
    imports (violet, outward) and importers (mint, inward). Blast cones and import cycles get
    comets too.
  - The galaxy forms with a short burst, turns slowly while idle, and twinkles over a
    parallax starfield. A play/pause control stops the motion, and it is off for people who
    prefer reduced motion. Graphs with more than 4,000 links don't rotate.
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
  - **Set up from the UI:** Settings → GitHub → *Create GitHub App* uses GitHub's manifest flow.
    GitHub creates the App with the right permissions (checks and pull requests write; contents
    and metadata read), its webhook pointing at this deployment, and an OAuth callback for
    sign-in. The credentials are saved in the database, secrets encrypted with a key derived
    from `AFTERMATH_SECRET_KEY`; values from the environment always win. *Install on GitHub*
    picks the repositories; *Disconnect* forgets an App created this way.
  - The App also turns on **Sign in with GitHub** for the account that created it, and its
    installation token clones and lists pull requests of **private repositories**.
  - A signed webhook (`/api/github/webhook`) analyses every opened or updated pull request on a
    connected repository, and rescans after a push to the default branch.
  - With the repository's permission, Aftermath posts a **check run**: risk, blast radius, the
    top 3 findings, the tests to run and a link to the full report.
  - **Review comments** are drafted from an investigation's findings, anchored to lines in the
    diff, editable, and posted one at a time when a person clicks *Post*.
  - Every GitHub write is off per repository until someone turns it on (repository page →
    GitHub), and every write and webhook is in the audit log. Without an App,
    `AFTERMATH_GITHUB_TOKEN` is used.
- **Without Docker** (free hosts), approving a test is refused with the reason, and each test
  card offers *Copy test* with the file path and the command to run it in your own clone.
- **Intro and sign-in:** each browser session opens with a short intro: a change goes off, its
  shockwave lights up the code it reaches, the name settles and the app is revealed. Any key or
  click skips it, and it is off for reduced motion. The sign-in page shows the same shockwave
  field.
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
