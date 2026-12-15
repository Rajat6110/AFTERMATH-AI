/* End-to-end smoke test: Phase 1 ingestion and Phase 2 dependency explorer.
 * Needs the API (with a worker) on :8000 and the web app on :3000, and network access to GitHub.
 * Usage: node e2e/smoke.cjs [screenshotDir]
 */
const { chromium } = require("playwright");
const fs = require("fs");

const BASE = process.env.WEB_URL ?? "http://localhost:3000";
const OUT = process.argv[2] ?? "test-results";
const REPO = process.env.E2E_REPO ?? "pallets/itsdangerous";

function check(cond, msg) {
  if (!cond) throw new Error(`FAILED: ${msg}`);
  console.log(`  ok  ${msg}`);
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));

  // Start clean: remove the test repository if an earlier run left it behind.
  const existing = await (await fetch(`${BASE}/api/repos`)).json();
  for (const r of existing.filter((r) => r.url.endsWith(`/${REPO}.git`))) {
    await fetch(`${BASE}/api/repos/${r.id}`, { method: "DELETE" });
  }

  await page.goto(BASE);
  await page.getByText("system nominal").waitFor({ timeout: 15000 });
  check(true, "top bar reports system nominal");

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
  const card = page.locator("a", { hasText: name }).first();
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

  // Audit log.
  await page.goto(`${BASE}/audit`);
  await page.getByText("repo.scan.completed").first().waitFor({ timeout: 10000 });
  check(true, "audit log records the completed scan");

  await page.goto(`${BASE}/settings`);
  await page.getByText("Never read").waitFor();
  check(true, "settings page renders exclusion rules");

  // The 422 is the deliberate invalid-URL request above.
  const real = errors.filter((e) => !e.includes("favicon") && !e.includes("status of 422"));
  check(real.length === 0, `no browser errors (${real.join(" | ")})`);
  await browser.close();
  console.log("Smoke test passed (phases 1 and 2)");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
