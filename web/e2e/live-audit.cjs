// Live feature audit: every feature on a deployed Aftermath, with pass/fail per step.
//
//   PW=<sign-in password> node e2e/live-audit.cjs                    # the default deployment
//   BASE=https://your-host PW=... AI=1 OUT=audit node e2e/live-audit.cjs
//
// AI=1 also runs an AI investigation (it spends provider requests). Screenshots go to OUT.
// It connects pallets/itsdangerous again from scratch, and analyses commits, a comparison,
// an open zustand pull request and a pasted diff.
const fs = require('fs');
const { chromium, devices } = require('playwright');
const BASE = process.env.BASE || 'https://aftermath-web-wu84.onrender.com';
const OUT = process.env.OUT || 'audit';
const results = [];
const AI = process.env.AI === '1';
fs.mkdirSync(OUT, { recursive: true });

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(e.message));
  const step = async (name, fn) => {
    const t0 = Date.now();
    try { const note = await fn(); results.push({ name, ok: true, note: note ?? '', s: ((Date.now() - t0) / 1000).toFixed(1) }); }
    catch (e) { results.push({ name, ok: false, note: String(e.message).split('\n')[0].slice(0, 160) }); }
  };
  const api = (path, method = 'GET', body) => p.evaluate(async ({ path, method, body }) => {
    const r = await fetch(path, { method, headers: { 'content-type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
    const t = await r.text(); let j = null; try { j = JSON.parse(t); } catch {}
    return { status: r.status, json: j, text: t.slice(0, 300) };
  }, { path, method, body });
  const shot = (n) => p.screenshot({ path: `${OUT}/${n}.png` });
  const until = async (fn, ms, every = 2000) => { const end = Date.now() + ms; let v; while (Date.now() < end) { v = await fn(); if (v) return v; await p.waitForTimeout(every); } throw new Error('timed out'); };

  // ── sign-in ────────────────────────────────────────────────────────────────────────
  await step('sign-in page shows the shockwave hero', async () => {
    await p.goto(BASE + '/login', { timeout: 180000 });
    await p.locator('input[type=password]').waitFor({ timeout: 180000 });
    if (!(await p.locator('canvas').count())) throw new Error('no canvas');
    await p.waitForTimeout(2500); await shot('01-sign-in');
  });
  await step('wrong password is refused', async () => {
    await p.locator('input[type=password]').fill('not-the-password');
    await p.getByRole('button', { name: /^sign in$/i }).click();
    await p.locator('p[role=alert]').waitFor({ timeout: 20000 });
    return await p.locator('p[role=alert]').innerText();
  });
  await step('password sign-in, then the intro plays', async () => {
    await p.locator('input[type=password]').fill(process.env.PW);
    await p.getByRole('button', { name: /^sign in$/i }).click();
    await p.waitForURL((u) => !u.pathname.startsWith('/login'), { timeout: 60000 });
    await p.locator('.intro-overlay').waitFor({ state: 'visible', timeout: 10000 });
    await p.waitForTimeout(1300); await shot('02-intro');
    await p.locator('.intro-overlay').waitFor({ state: 'detached', timeout: 15000 });
  });

  // ── overview ───────────────────────────────────────────────────────────────────────
  await step('overview: summary, hotspots, analyses, repositories', async () => {
    await p.getByTestId('overview-summary').waitFor({ timeout: 30000 });
    await p.getByTestId('hotspots').locator('li').first().waitFor({ timeout: 60000 });
    await p.waitForTimeout(1200); await shot('03-overview');
    return await p.getByTestId('overview-summary').innerText();
  });

  // ── connect a repository ───────────────────────────────────────────────────────────
  let repos = (await api('/api/repos')).json;
  const own = repos.find((r) => r.name === 'event-booking-tdd-system') || repos.find((r) => r.name === 'zustand');
  const demo = 'pallets/itsdangerous';
  await step('connect a repository: live scan progress to the end', async () => {
    const existing = repos.find((r) => r.full_name === demo);
    if (existing) await api(`/api/repos/${existing.id}`, 'DELETE');
    await p.goto(BASE + '/');
    await p.getByRole('button', { name: /connect repository/i }).first().click();
    await p.getByRole('dialog').locator('input').first().fill(demo);
    await p.getByRole('dialog').getByRole('button', { name: /^connect/i }).click();
    await p.waitForTimeout(1500); await shot('04-connect');
    await p.getByRole('button', { name: 'Open repository' }).waitFor({ timeout: 240000 });
    await p.getByRole('button', { name: 'Open repository' }).click();
    await p.waitForURL(/\/repos\/\d+/, { timeout: 30000 });
  });
  repos = (await api('/api/repos')).json;
  const its = repos.find((r) => r.full_name === demo);

  // ── repository page ────────────────────────────────────────────────────────────────
  await step('repository page: files, file viewer, commits, hotspots, GitHub', async () => {
    await p.goto(`${BASE}/repos/${own.id}`);
    await p.getByRole('heading', { name: 'Recent commits' }).waitFor({ timeout: 60000 });
    await p.getByTestId('hotspots').waitFor({ timeout: 30000 });
    await p.waitForTimeout(1000); await shot('05-repository');
    const tree = await api(`/api/repos/${own.id}/tree`);
    if (tree.status !== 200) throw new Error('tree ' + tree.status);
    const c = await api(`/api/repos/${own.id}/commits?limit=5`);
    return `${c.json.length} commits listed`;
  });

  // ── explorer ───────────────────────────────────────────────────────────────────────
  await step('explorer: the galaxy draws', async () => {
    await p.goto(`${BASE}/explorer?repo=${own.id}`);
    await p.locator('[data-testid="graph-canvas"] canvas').first().waitFor({ timeout: 90000 });
    await p.waitForTimeout(4500); await shot('06-explorer');
  });
  const hot = (await api(`/api/repos/${own.id}/hotfiles?limit=3`)).json;
  await step('explorer: select a file, inspector, ownership, evidence drawer', async () => {
    await p.goto(`${BASE}/explorer?repo=${own.id}&node=${encodeURIComponent(hot[0].path)}`);
    await p.getByTestId('file-inspector').waitFor({ timeout: 60000 });
    await p.getByTestId('inspector-ownership').getByText(/commit/).first().waitFor({ timeout: 60000 });
    await p.waitForTimeout(3000); await shot('07-explorer-selected');
    const ev = p.locator('[data-testid="inspector-incoming"] button[title*="open"]').first();
    await ev.click();
    await p.getByRole('dialog').waitFor({ timeout: 30000 });
    await p.waitForTimeout(900); await shot('08-source-drawer');
    await p.keyboard.press('Escape');
    return hot[0].path;
  });
  await step('explorer: search jumps to a symbol', async () => {
    await p.goto(`${BASE}/explorer?repo=${own.id}`);
    await p.locator('[data-testid="graph-canvas"] canvas').first().waitFor({ timeout: 60000 });
    const sym = (await api(`/api/repos/${own.id}/symbols?q=create&limit=1`)).json?.[0];
    if (!sym) return 'no symbol named like "create"';
    await p.getByLabel('Search the graph').fill(sym.name.slice(0, 6));
    // Click inside the search results, not a hot-file button with the same text.
    await p.getByLabel('Search the graph').locator('xpath=..').getByRole('button', { name: new RegExp(sym.name) }).first().click({ timeout: 20000 });
    await p.getByTestId('file-inspector').waitFor({ timeout: 60000 });
    await p.keyboard.press('Escape');
    await p.getByRole('dialog').waitFor({ state: 'detached', timeout: 10000 }).catch(() => {});
    return sym.name;
  });
  await step('explorer: symbols graph', async () => {
    await p.getByRole('tab', { name: 'Symbols' }).click();
    await p.getByTestId('shown-count').getByText(/symbols/).waitFor({ timeout: 60000 });
  });
  await step('explorer: matrix view and folder filter', async () => {
    await p.getByRole('tab', { name: 'Matrix' }).click();
    await p.getByTestId('dependency-matrix').locator('tbody tr').first().waitFor({ timeout: 60000 });
    await p.waitForTimeout(800); await shot('09-matrix');
    const rows = await p.getByTestId('dependency-matrix').locator('tbody tr').count();
    await p.getByTestId('dependency-matrix').locator('tbody th button:not([disabled])').first().click();
    await p.waitForURL(/folder=/, { timeout: 20000 });
    return `${rows} folders`;
  });

  // ── change analysis ────────────────────────────────────────────────────────────────
  const commits = (await api(`/api/repos/${own.id}/commits?limit=40`)).json;
  let analysis;
  await step('change analysis from a commit (UI)', async () => {
    await p.goto(`${BASE}/changes`);
    await p.getByRole('heading', { name: /change analysis/i }).first().waitFor({ timeout: 30000 });
    await p.waitForTimeout(800); await shot('10-changes');
    // pick a code-changing commit through the API, as the UI list does
    for (const c of commits.filter((c) => !/^(docs|chore)/i.test(c.subject)).slice(0, 10)) {
      const r = await api(`/api/repos/${own.id}/analyses`, 'POST', { kind: 'commit', commit: c.sha });
      const a = await until(async () => { const x = (await api(`/api/analyses/${r.json.id}`)).json; return ['done', 'failed'].includes(x.status) && x; }, 120000);
      if (a.status === 'done' && a.findings.length > 0) { analysis = a; break; }
    }
    if (!analysis) throw new Error('no analysed commit with findings');
    await p.goto(`${BASE}/changes/${analysis.id}`);
    await p.getByTestId('risk-factors').waitFor({ timeout: 60000 });
    await p.waitForTimeout(1500); await shot('11-change-analysis');
    return `${analysis.title.slice(0, 50)}: ${analysis.risk_level} risk, ${analysis.findings.length} files affected`;
  });
  await step('change analysis: split diff view', async () => {
    await p.getByRole('tab', { name: /split/i }).click();
    await p.waitForTimeout(600);
    if ((await p.getByRole('tab', { name: /split/i }).getAttribute('aria-selected')) !== 'true') throw new Error('not selected');
  });
  await step('change analysis: show on graph', async () => {
    await p.getByRole('link', { name: /show on graph/i }).first().click();
    await p.getByTestId('blast-banner').waitFor({ timeout: 60000 });
    await p.waitForTimeout(4000); await shot('12-blast-on-graph');
  });
  await step('change analysis: compare two commits', async () => {
    const r = await api(`/api/repos/${own.id}/analyses`, 'POST', { kind: 'compare', base: commits[5].sha, head: commits[0].sha });
    const a = await until(async () => { const x = (await api(`/api/analyses/${r.json.id}`)).json; return ['done', 'failed'].includes(x.status) && x; }, 120000);
    if (a.status !== 'done') throw new Error(a.error);
    return `${a.files_changed} files, ${a.risk_level} risk`;
  });
  await step('change analysis: pasted diff', async () => {
    const tree = (await api(`/api/repos/${its.id}/tree`)).json;
    const r = await api(`/api/repos/${its.id}/analyses`, 'POST', { kind: 'diff', diff: '--- a/src/itsdangerous/exc.py\n+++ b/src/itsdangerous/exc.py\n@@ -1,3 +1,4 @@\n+# note\n from __future__ import annotations\n \n import typing as t\n' });
    if (r.status !== 202) throw new Error(r.text);
    const a = await until(async () => { const x = (await api(`/api/analyses/${r.json.id}`)).json; return ['done', 'failed'].includes(x.status) && x; }, 120000);
    return `${a.status}${a.error ? ': ' + a.error.slice(0, 80) : ''}`;
  });
  await step('change analysis: an open pull request', async () => {
    let zs = repos.find((r) => r.name === 'zustand');
    if (!zs) {
      const c = await api('/api/repos', 'POST', { url: 'pmndrs/zustand' });
      zs = c.json.repository;
      await until(async () => (await api(`/api/repos/${zs.id}`)).json.status === 'ready', 240000);
    }
    const r = await api(`/api/repos/${zs.id}/pulls`);
    if (r.status !== 200 || !r.json.available) throw new Error(`${r.status} ${r.text}`);
    const pr = r.json.pulls.find((x) => !x.draft) || r.json.pulls[0];
    if (!pr) return 'no open pull requests to analyse';
    const c = await api(`/api/repos/${zs.id}/analyses`, 'POST', { kind: 'pr', pr: pr.number });
    if (c.status !== 202) throw new Error(c.text);
    const a = await until(async () => { const x = (await api(`/api/analyses/${c.json.id}`)).json; return ['done', 'failed'].includes(x.status) && x; }, 180000);
    if (a.status !== 'done') throw new Error(a.error);
    return `${r.json.pulls.length} open; #${pr.number} analysed: ${a.files_changed} files, ${a.risk_level} risk`;
  });

  // ── AI investigation ───────────────────────────────────────────────────────────────
  let inv;
  if (AI) {
    await step('AI investigation runs and reports', async () => {
      const r = await api(`/api/analyses/${analysis.id}/investigations`, 'POST', {});
      if (r.status !== 202) throw new Error(r.text);
      await p.goto(`${BASE}/investigations/${r.json.id}`);
      await p.waitForTimeout(25000); await shot('13-investigation-running');
      inv = await until(async () => { const x = (await api(`/api/investigations/${r.json.id}`)).json; return ['done', 'failed'].includes(x.status) && x; }, 900000, 10000);
      await p.goto(`${BASE}/investigations/${inv.id}`); await p.waitForTimeout(3000); await shot('14-investigation');
      if (inv.status !== 'done') throw new Error(inv.error);
      return `${inv.findings.length} findings, ${inv.tests.length} tests, ${(inv.duration_ms / 1000).toFixed(0)} s, ${inv.model}`;
    });
    if (inv && inv.status === 'done') {
      await step('investigation: export Markdown and JSON', async () => {
        const md = await api(`/api/investigations/${inv.id}/export?format=md`);
        const js = await api(`/api/investigations/${inv.id}/export?format=json`);
        if (md.status !== 200 || js.status !== 200) throw new Error(`${md.status}/${js.status}`);
      });
      await step('investigation: mark a finding right', async () => {
        if (!inv.findings.length) return 'no findings to mark';
        const v = await api(`/api/investigation-findings/${inv.findings[0].id}/verdict`, 'POST', { verdict: 'confirmed' });
        if (v.status !== 200) throw new Error(v.text);
      });
      await step('investigation: draft review comments', async () => {
        const d = await api(`/api/investigations/${inv.id}/review-drafts`, 'POST');
        return `${d.status}: ${Array.isArray(d.json) ? d.json.length + ' drafts' : d.text.slice(0, 120)}`;
      });
    }
  }

  // ── tests, agents, metrics, audit, settings ────────────────────────────────────────
  await step('generated tests page (copy instead of run without Docker)', async () => {
    await p.goto(`${BASE}/tests`);
    await p.getByRole('heading', { name: 'Generated tests' }).waitFor({ timeout: 30000 });
    await p.waitForTimeout(1500); await shot('15-tests');
    const t = (await api('/api/tests')).json;
    if (t.length) {
      const r = await api(`/api/tests/${t[0].id}/approve`, 'POST');
      return `approve without Docker: ${r.status}; copy button: ${await p.getByRole('button', { name: /copy test/i }).count()}`;
    }
    return 'no generated tests yet';
  });
  for (const [path, name, testid] of [['/agents', 'agents', 'agent-card'], ['/metrics', 'metrics', 'benchmarks'], ['/audit', 'audit', null], ['/investigations', 'investigations', null]]) {
    await step(`${name} page`, async () => {
      await p.goto(BASE + path);
      if (testid) await p.getByTestId(testid).first().waitFor({ timeout: 30000 });
      await p.waitForTimeout(1800); await shot(`16-${name}`);
    });
  }
  await step('settings: GitHub setup card and AI providers', async () => {
    await p.goto(BASE + '/settings');
    await p.getByTestId('github-card').waitFor({ timeout: 30000 });
    await p.locator('[data-testid="ai-providers"] tbody tr').nth(10).waitFor({ timeout: 30000 });
    await p.waitForTimeout(800); await shot('17-settings');
    const gh = (await api('/api/github/status')).json;
    const form = await api('/api/github/manifest');
    return `app connected: ${gh.app_configured}; manifest form: ${form.status}`;
  });
  await step('phone: menu navigation', async () => {
    const m = await b.newPage({ ...devices['iPhone 14'], storageState: await ctx.storageState() });
    await m.addInitScript(() => sessionStorage.setItem('aftermath.intro', '1'));
    await m.goto(BASE + '/'); await m.getByLabel('Open menu').click();
    await m.getByRole('link', { name: 'Explorer' }).click(); await m.waitForURL(/explorer/, { timeout: 30000 });
    await m.close();
  });
  await step('sign out', async () => {
    await p.goto(BASE + '/');
    await p.getByRole('button', { name: 'Sign out' }).click();
    await p.waitForURL(/\/login/, { timeout: 30000 });
    const r = await api('/api/repos');
    if (r.status !== 401) throw new Error('still signed in: ' + r.status);
  });
  results.push({ name: 'browser errors', ok: errors.length === 0, note: errors.slice(0, 3).join(' | ') });
  for (const r of results) console.log(`${r.ok ? 'PASS' : 'FAIL'}  ${r.name}${r.note ? '  — ' + r.note : ''}${r.s ? `  (${r.s} s)` : ''}`);
  await b.close();
})();
