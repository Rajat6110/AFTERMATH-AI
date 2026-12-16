/* End-to-end smoke test: Phase 1 ingestion, Phase 2 dependency explorer, Phase 3 change analysis,
 * Phase 4 investigation UI. The investigation report is rendered from a recorded fixture
 * (e2e/fixtures/investigation.json: scripted agents, real sandbox run) so this test needs no API key.
 * Needs the API (with a worker) on :8000 and the web app on :3000, and network access to GitHub.
 * Usage: node e2e/smoke.cjs [screenshotDir]
 */
const { chromium } = require("playwright");
const fs = require("fs");

const BASE = process.env.WEB_URL ?? "http://localhost:3000";
const OUT = process.argv[2] ?? "test-results";
const REPO = process.env.E2E_REPO ?? "pallets/itsdangerous";

/** A one-hunk unified diff replacing the first line of `text` that contains `find`. */
function lineDiff(path, text, find, replace) {
  const lines = text.split("\n");
  const i = lines.findIndex((l) => l.includes(find));
  if (i < 0) throw new Error(`"${find}" not found in ${path}`);
  const lo = Math.max(0, i - 3);
  const hi = Math.min(lines.length, i + 4);
  const body = [];
  for (let k = lo; k < hi; k++) {
    if (k === i) body.push(`-${lines[k]}`, `+${lines[k].replace(find, replace)}`);
    else body.push(` ${lines[k]}`);
  }
  const n = hi - lo;
  return `diff --git a/${path} b/${path}\n--- a/${path}\n+++ b/${path}\n@@ -${lo + 1},${n} +${lo + 1},${n} @@\n${body.join("\n")}\n`;
}

function check(cond, msg) {
  if (!cond) throw new Error(`FAILED: ${msg}`);
  console.log(`  ok  ${msg}`);
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  // The once-per-session intro is checked on its own below; the rest of the run skips it.
  const skipIntro = () => sessionStorage.setItem("aftermath.intro", "1");
  await page.addInitScript(skipIntro);
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));

  // Start clean: remove the test repository if an earlier run left it behind.
  const existing = await (await fetch(`${BASE}/api/repos`)).json();
  for (const r of existing.filter((r) => r.url.endsWith(`/${REPO}.git`))) {
    await fetch(`${BASE}/api/repos/${r.id}`, { method: "DELETE" });
  }

  await page.goto(BASE);
  await page.getByRole("status").getByText("All systems normal").waitFor({ timeout: 15000 });
  check(true, "top bar reports all systems normal");

  // Invalid URL is rejected with a readable message.
  await page.getByRole("button", { name: "Connect repository" }).first().click();
  await page.getByPlaceholder(/owner\/repository/).fill("https://evil.example/a/b");
  await page.getByRole("button", { name: "Connect and scan" }).click();
  await page.getByText(/is not allowed/).waitFor({ timeout: 10000 });
  check(true, "disallowed host shows an error");

  // Connect a real repository and follow the live scan.
  await page.getByPlaceholder(/owner\/repository/).fill(REPO);
  await page.getByRole("button", { name: "Connect and scan" }).click();
  await page.getByText(/cloning|indexing|stats|queued/).first().waitFor({ timeout: 15000 });
  await page.screenshot({ path: `${OUT}/p1-connect-progress.png` });
  await page.getByRole("button", { name: "Open repository" }).waitFor({ timeout: 180000 });
  check(true, `${REPO} cloned and indexed (live progress reached 100%)`);
  await page.getByText("Close", { exact: true }).click();

  // Dashboard card.
  const name = REPO.split("/")[1];
  const card = page.locator("a", { hasText: name }).filter({ hasText: "indexed" }).first();
  await card.getByText("indexed").waitFor({ timeout: 10000 });
  check(true, "dashboard card shows indexed status");
  await page.mouse.move(10, 10);
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${OUT}/p1-dashboard.png` });

  // Repository page: tree, languages, commits, file preview.
  await card.click();
  await page.getByRole("heading", { name }).waitFor();
  await page.getByText("Languages").first().waitFor();
  await page.locator("td", { hasText: /^Python/ }).first().waitFor({ timeout: 10000 });
  check(true, "languages card lists Python");
  await page.getByRole("heading", { name: "Recent commits" }).waitFor();
  await page.locator("li p.font-mono").first().waitFor({ timeout: 10000 });
  check(true, "recent commits card lists commits");
  await page.screenshot({ path: `${OUT}/p1-repo.png` });

  await page.getByRole("button", { name: new RegExp(`^${name}`) }).click();
  await page.getByRole("button", { name: /^signer\.py/ }).click();
  await page.getByText("class Signer").first().waitFor({ timeout: 10000 });
  check(true, "file preview shows source code");
  await page.screenshot({ path: `${OUT}/p1-file.png` });

  // Phase 2: dependency explorer.
  await page.getByRole("link", { name: /Open explorer/ }).click();
  await page.waitForURL(/\/explorer\?repo=\d+/);
  await page.locator('[data-testid="graph-canvas"] canvas').first().waitFor({ timeout: 30000 });
  await page.waitForFunction(() => !document.body.innerText.includes("Laying out"), null, { timeout: 30000 });
  check(true, "explorer draws the dependency graph");
  const hot = page.locator('[data-testid="hot-files"] button');
  await hot.first().waitFor({ timeout: 10000 });
  check((await hot.first().innerText()).includes("exc.py"), "hot files list exc.py first (most imported)");
  await page.waitForTimeout(600);
  await page.screenshot({ path: `${OUT}/p2-explorer.png` });

  await hot.first().click();
  await page.locator('[data-testid="inspector-title"]', { hasText: "src/itsdangerous/exc.py" }).waitFor();
  const incoming = page.locator('[data-testid="inspector-incoming"]');
  await incoming.getByText("src/itsdangerous/__init__.py").waitFor();
  check(true, "inspector lists the files that import exc.py");
  const evidence = incoming.getByRole("button", { name: /from \.exc import BadData/ }).first();
  await evidence.waitFor();
  check(true, "each dependency shows the source line that created it");
  await page.getByTestId("inspector-ownership").getByText(/commit/).first().waitFor({ timeout: 15000 });
  check(true, "inspector shows who changed the file");
  await page.waitForTimeout(700);
  await page.screenshot({ path: `${OUT}/p2-inspector.png` });

  await evidence.click();
  const dialog = page.getByRole("dialog");
  await dialog.locator("tr.bg-accent\\/10", { hasText: "from .exc import BadData" }).waitFor({ timeout: 10000 });
  check(true, "clicking evidence opens the source at the highlighted line");
  await page.screenshot({ path: `${OUT}/p2-code.png` });
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "detached" });

  await page.getByLabel("Search the graph").fill("Signer");
  await page.getByRole("button", { name: /^class\s*Signer/ }).first().click();
  await page.locator('[data-testid="inspector-title"]', { hasText: "src/itsdangerous/signer.py" }).waitFor();
  await page.getByRole("dialog").getByText("class Signer").first().waitFor({ timeout: 10000 });
  check(true, "symbol search jumps to the file and definition");
  await page.keyboard.press("Escape");

  await page.getByRole("tab", { name: "Symbols" }).click();
  await page.getByTestId("shown-count").getByText(/symbols/).waitFor({ timeout: 15000 });
  await page.locator('[data-testid="graph-canvas"] canvas').first().waitFor({ timeout: 30000 });
  check(true, "symbol-level graph renders");
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${OUT}/p2-symbols.png` });

  await page.getByRole("tab", { name: "Matrix" }).click();
  await page.getByTestId("dependency-matrix").locator("tbody tr").first().waitFor({ timeout: 15000 });
  check((await page.getByTestId("dependency-matrix").locator("tbody tr").count()) >= 2, "matrix shows folder dependencies");
  await page.getByRole("tab", { name: "Files" }).click();

  // Phase 3: change analysis of a pasted diff.
  const repoId = Number(new URL(page.url()).searchParams.get("repo"));
  const exc = await (await fetch(`${BASE}/api/repos/${repoId}/file?path=src/itsdangerous/exc.py`)).json();
  const diff = lineDiff("src/itsdangerous/exc.py", exc.content, "super().__init__(message)", "super().__init__(str(message))");

  await page.goto(`${BASE}/changes`);
  await page.getByRole("heading", { name: "Change analysis" }).waitFor();
  await page.getByLabel("Repository").selectOption(String(repoId));
  await page.locator('[data-testid="commit-presets"] button').first().waitFor({ timeout: 10000 });
  check(true, "change picker offers recent commits");
  await page.getByRole("tab", { name: "Paste diff" }).click();
  await page.getByLabel("Unified diff").fill(diff);
  await page.getByLabel("Title").fill("Coerce BadData messages to str");
  await page.screenshot({ path: `${OUT}/p3-picker.png` });
  await page.getByRole("button", { name: "Analyse diff" }).click();
  await page.waitForURL(/\/changes\/\d+$/);
  await page.getByTestId("analysis-title").getByText("Coerce BadData messages to str").waitFor();
  await page.locator('[data-testid="changed-symbols"]').getByText("BadData.__init__").waitFor({ timeout: 60000 });
  check(true, "analysis finds the changed method BadData.__init__");
  const findings = page.locator('[data-testid="finding"]');
  await findings.first().waitFor();
  check((await findings.count()) >= 3, `blast radius lists affected files (${await findings.count()})`);
  await findings.first().locator("button").first().click();
  await page.locator('[data-testid="evidence-chain"]').first().waitFor();
  check(true, "an affected file expands into its evidence chain");
  check((await page.locator('[data-testid="risk-factors"] li').count()) === 6, "risk score lists its six factors");
  await page.locator('[data-testid="recommended-tests"] li').first().waitFor();
  check(true, "recommended tests are listed with a pytest command");
  await page.screenshot({ path: `${OUT}/p3-analysis.png`, fullPage: true });

  await page.getByRole("tab", { name: "split" }).click();
  await page.getByText("str(message)").first().waitFor();
  check(true, "diff renders side by side");

  await page.getByRole("link", { name: /Show on graph/ }).click();
  await page.waitForURL(/analysis=\d+/);
  await page.getByTestId("blast-banner").getByText("affected").waitFor({ timeout: 30000 });
  await page.getByText("Blast cone").waitFor();
  await page.waitForFunction(() => !document.body.innerText.includes("Laying out"), null, { timeout: 30000 });
  check(true, "explorer overlays the blast cone");
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${OUT}/p3-explorer.png` });

  await page.goto(`${BASE}/`);
  await page.getByRole("heading", { name: "Recent change analyses" }).waitFor();
  check(true, "overview lists recent change analyses");

  // Phase 4: live pages against the real API.
  const ai = await (await fetch(`${BASE}/api/ai/status`)).json();
  await page.goto(`${BASE}/agents`);
  await page.getByTestId("agent-card").nth(4).waitFor();
  check((await page.getByTestId("agent-card").count()) === 5, "agents page lists the five agents");
  await page.getByTestId("human-review").getByText("Mistake rate", { exact: true }).waitFor();
  check(true, "agents page shows the human-review mistake rate");
  await page.goto(`${BASE}/metrics`);
  await page.getByTestId("benchmarks").waitFor();
  check(
    (await page.getByTestId("benchmarks").textContent()).includes("Mutation recall"),
    "metrics page shows the benchmarks",
  );
  await page.goto(`${BASE}/tests`);
  await page.getByRole("heading", { name: "Generated tests" }).waitFor();
  check(true, "generated tests page renders");
  if (!ai.configured) {
    await page.goto(`${BASE}/investigations`);
    await page.getByText("AFTERMATH_ANTHROPIC_API_KEY").first().waitFor();
    check(true, "investigations page explains the missing API key");
    await page.goto(`${BASE}/changes`);
    await page.locator('[data-testid="analysis-row"]').first().click();
    await page.waitForSelector('button:has-text("Investigate with AI"):disabled', { timeout: 10000 });
    check(true, "Investigate with AI is disabled without a key");
  }

  // Phase 4: the investigation report, rendered from the recorded fixture.
  const fx = JSON.parse(fs.readFileSync(require("path").join(__dirname, "fixtures/investigation.json"), "utf8"));
  const inv = fx.investigation;
  const json = (body) => ({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  const stubbed = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  await stubbed.addInitScript(skipIntro);
  stubbed.on("pageerror", (e) => errors.push(String(e)));
  await stubbed.route(`**/api/investigations/${inv.id}`, (r) => r.fulfill(json(inv)));
  await stubbed.route(`**/api/investigations/${inv.id}/events**`, (r) => r.fulfill(json(fx.events)));
  await stubbed.route(`**/api/analyses/${inv.analysis_id}`, (r) => r.fulfill(json(fx.analysis)));
  await stubbed.route(`**/api/analyses/${inv.analysis_id}/source**`, (r) => r.fulfill(json(fx.source)));
  await stubbed.goto(`${BASE}/investigations/${inv.id}`);
  await stubbed.getByTestId("report-headline").waitFor({ timeout: 15000 });
  await stubbed.locator('[data-testid="agent-timeline"] li[data-status="done"]').nth(4).waitFor({ timeout: 10000 });
  const done = await stubbed.locator('[data-testid="agent-timeline"] li[data-status="done"]').count();
  check(done === 5, `timeline shows all five agents finished (${done})`);
  check((await stubbed.getByTestId("ai-finding").count()) === inv.findings.length, "report lists the verified findings");
  await stubbed.getByTestId("evidence-summary").getByText(/removed/).waitFor();
  check(true, "report states how many claims were removed for bad evidence");
  await stubbed.getByText("Show removed claims").click();
  await stubbed.getByText(inv.report.rejected_claims[0].title).waitFor();
  check(true, "removed claims are listed with the reason");
  await stubbed.getByTestId("generated-test").getByText(/Catches the change/).waitFor();
  check(true, "generated test shows its sandbox result on both sides");
  await stubbed.screenshot({ path: `${OUT}/p4-investigation.png`, fullPage: true });
  await stubbed.getByTestId("ai-finding").first().getByRole("button", { name: /utils\/money\.py:2/ }).click();
  await stubbed.getByRole("dialog").locator("tr.bg-accent\\/10", { hasText: ".3f" }).waitFor();
  check(true, "evidence opens the code after the change at the cited line");
  await stubbed.keyboard.press("Escape");
  await stubbed.getByRole("button", { name: /Export/ }).click();
  check((await stubbed.getByRole("menuitem").count()) === 3, "report exports as Markdown, JSON or PDF");
  await stubbed.close();

  // Audit log.
  await page.goto(`${BASE}/audit`);
  await page.getByText("repo.scan.completed").first().waitFor({ timeout: 10000 });
  check(true, "audit log records the completed scan");
  await page.getByText("change.analysis.completed").first().waitFor({ timeout: 10000 });
  check(true, "audit log records the completed analysis");

  await page.goto(`${BASE}/settings`);
  await page.getByText("Never read").waitFor();
  check(true, "settings page renders exclusion rules");
  await page.locator('[data-testid="ai-providers"] tbody tr').nth(10).waitFor({ timeout: 15000 });
  const providerRows = await page.locator('[data-testid="ai-providers"] tbody tr').count();
  check(providerRows === 11, `settings lists the ${providerRows} supported AI providers`);
  await page.getByText("GitHub App", { exact: true }).waitFor();
  check(true, "settings shows the GitHub App and webhook status");

  // Phase 5: per-repository GitHub write policy (everything starts off).
  await page.goto(`${BASE}/repos/${repoId}`);
  await page.getByTestId("hotspots").waitFor({ timeout: 15000 });
  check(true, "repository page shows hotspots");
  const policy = page.getByTestId("github-policy");
  await policy.waitFor({ timeout: 15000 });
  const checksSwitch = policy.getByRole("switch", { name: "Post a check run on pull requests" });
  check((await checksSwitch.getAttribute("aria-checked")) === "false", "GitHub check runs are off until enabled");
  await checksSwitch.click();
  await page.waitForFunction(() => document.querySelector('[role="switch"][aria-label="Post a check run on pull requests"]')?.getAttribute("aria-checked") === "true");
  await page.reload();
  await page.getByRole("switch", { name: "Post a check run on pull requests" }).waitFor();
  check((await page.getByRole("switch", { name: "Post a check run on pull requests" }).getAttribute("aria-checked")) === "true", "enabling check runs is saved");
  await page.screenshot({ path: `${OUT}/p5-repo-github.png`, fullPage: true });
  await page.getByRole("switch", { name: "Post a check run on pull requests" }).click();
  await page.waitForFunction(() => document.querySelector('[role="switch"][aria-label="Post a check run on pull requests"]')?.getAttribute("aria-checked") === "false");
  check(true, "and can be switched off again");

  // The 422 is the deliberate invalid-URL request above.
  const real = errors.filter((e) => !e.includes("favicon") && !e.includes("status of 422"));
  check(real.length === 0, `no browser errors (${real.join(" | ")})`);
  // The intro: plays on a fresh session, clears itself, and does not replay on the next page.
  const fresh = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await fresh.goto(BASE);
  await fresh.locator(".intro-overlay").waitFor({ state: "visible", timeout: 10000 });
  check(true, "intro plays when a session starts");
  await fresh.locator(".intro-overlay").waitFor({ state: "detached", timeout: 15000 });
  check(true, "intro clears itself");
  await fresh.reload();
  await fresh.waitForTimeout(800);
  check(!(await fresh.locator(".intro-overlay").isVisible()), "intro does not replay in the same session");
  await fresh.close();

  await browser.close();
  console.log("Smoke test passed (phases 1 to 5)");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
