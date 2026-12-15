"""Phase 5: JavaScript / TypeScript analysis, scored against benchmarks/ts_shop.

The benchmark's expected edges and change labels were written by reading the code, before the
analyzer was run on it. It covers tsconfig path aliases (with comments), barrel files with
``export *`` and renamed re-exports, default / namespace / type-only imports, class
inheritance, JSX components, CommonJS ``require``, a dynamic import, a Jest-style test and a
syntax error.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from aftermath.analyzer.js_modules import JsModuleIndex, strip_jsonc
from aftermath.analyzer.ts_parser import parse_js
from aftermath.db.models import Symbol
from aftermath.db.session import session_scope
from aftermath.impact.ts_outline import ts_outline
from aftermath.jobs.queue import wait_for_inline_jobs
from tests.conftest import _git, record_benchmark
from tests.test_analyzer_benchmark import _edges, _score

BENCH = Path(__file__).resolve().parents[2] / "benchmarks" / "ts_shop"


@pytest.fixture()
def ts_shop(client, tmp_path):
    repo = tmp_path / "ts_shop"
    shutil.copytree(BENCH / "repo", repo)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "benchmark")
    created = client.post("/api/repos", json={"url": f"file://{repo}"}).json()
    wait_for_inline_jobs()
    out = client.get(f"/api/repos/{created['repository']['id']}").json()
    assert out["status"] == "ready", out
    return out, repo


# ── units ───────────────────────────────────────────────────────────────────────────────────


def test_module_resolution():
    files = [
        "src/a.ts", "src/b/index.tsx", "src/c.js", "lib/x.ts", "packages/ui/src/index.ts",
        "packages/ui/src/button.tsx", "app/page.tsx",
    ]  # fmt: skip
    idx = JsModuleIndex(files, None)
    idx.add_config(
        "tsconfig.json",
        '{ // comment\n "compilerOptions": {"baseUrl": "src", "paths": {"#lib/*": ["../lib/*"],},}, }',
    )
    idx.add_package("packages/ui/package.json", '{"name": "@acme/ui", "main": "dist/index.js"}')
    assert idx.resolve("src/c.js", "./a") == ("src/a.ts", None)
    assert idx.resolve("src/c.js", "./a.js") == ("src/a.ts", None)  # ESM TypeScript style
    assert idx.resolve("src/a.ts", "./b") == ("src/b/index.tsx", None)
    assert idx.resolve("src/a.ts", "#lib/x") == ("lib/x.ts", None)  # paths alias
    assert idx.resolve("app/page.tsx", "a") == ("src/a.ts", None)  # baseUrl
    assert idx.resolve("app/page.tsx", "@acme/ui") == (
        "packages/ui/src/index.ts",
        None,
    )  # workspace
    assert idx.resolve("app/page.tsx", "@acme/ui/button") == ("packages/ui/src/button.tsx", None)
    assert idx.resolve("src/a.ts", "@tanstack/react-query/devtools") == (
        None,
        "@tanstack/react-query",
    )
    assert idx.resolve("src/a.ts", "node:fs") == (None, "node:fs")
    assert idx.resolve("src/a.ts", "./missing") == (None, None)
    assert json.loads(strip_jsonc('{"u": "http://x//y", /* c */ "a": [1,],}')) == {
        "u": "http://x//y",
        "a": [1],
    }


def test_outline_tells_cosmetic_from_real_changes():
    base = "export function fmt(v: number): string {\n  return v.toFixed(2);\n}\n"
    same = ts_outline(
        "// money\nexport function fmt(v: number): string {\n  return v.toFixed( 2 )\n}\n", "m.ts"
    )
    real = ts_outline(base.replace("2", "3"), "m.ts")
    renamed = ts_outline(base.replace("fmt", "format"), "m.ts")
    b = ts_outline(base, "m.ts")
    assert b.defs["fmt"].start == 1 and b.defs["fmt"].end == 3
    assert same.defs["fmt"].own == b.defs["fmt"].own and same.module_own == b.module_own
    assert real.defs["fmt"].own != b.defs["fmt"].own
    assert renamed.defs["format"].shape == b.defs["fmt"].shape  # rename detection
    cls = ts_outline("class A {\n  m() { return 1; }\n  n() { return 2; }\n}\n", "a.ts")
    cls2 = ts_outline("class A {\n  m() { return 1; }\n  n() { return 3; }\n}\n", "a.ts")
    assert cls.defs["A"].own == cls2.defs["A"].own  # a method change is not a class change
    assert cls.defs["A.n"].own != cls2.defs["A.n"].own


def test_parser_handles_jsx_and_commonjs():
    pf = parse_js(
        "const { a } = require('./a');\nexport default () => <Widget.Item onClick={() => a()} />;\n",
        "x.jsx",
    )
    assert [(i.kind, i.specifier, i.names) for i in pf.js_imports] == [
        ("named", "./a", [("a", "a")])
    ]
    assert {c.target for c in pf.calls} == {"Widget.Item", "a"}
    assert pf.error is None
    assert parse_js("export function (", "b.ts").error.startswith("syntax error")


# ── the benchmark ───────────────────────────────────────────────────────────────────────────


def test_ts_benchmark_precision_and_recall(ts_shop):
    repo_out, _ = ts_shop
    truth = json.loads((BENCH / "expected.json").read_text())
    rev = repo_out["latest_revision"]["id"]
    edges = _edges(rev)

    imports = {(e[5], e[6]) for e in edges if e[0] == "imports" and e[6] and e[5] != e[6]}
    expected_imports = {tuple(x) for x in truth["file_imports"]}
    assert _score(imports, expected_imports) == (1.0, 1.0), (
        imports - expected_imports,
        expected_imports - imports,
    )

    externals: dict[str, set] = {}
    for e in edges:
        if e[0] == "imports" and e[2]:
            externals.setdefault(e[5], set()).add(e[2])
    assert externals == {k: set(v) for k, v in truth["external_imports"].items()}

    calls = {(e[7], e[8], e[1]) for e in edges if e[0] == "calls" and e[8]}
    expected_calls = {tuple(x) for x in truth["calls"]}
    record_benchmark(
        "typescript_analyzer",
        {
            "imports": dict(
                zip(("precision", "recall"), _score(imports, expected_imports), strict=True)
            ),
            "calls": dict(zip(("precision", "recall"), _score(calls, expected_calls), strict=True)),
        },
    )
    assert _score(calls, expected_calls) == (1.0, 1.0), (
        calls - expected_calls,
        expected_calls - calls,
    )

    assert {(e[7], e[8]) for e in edges if e[0] == "inherits"} == {
        tuple(x) for x in truth["inherits"]
    }
    assert {(e[5], e[6]) for e in edges if e[0] == "tests"} == {tuple(x) for x in truth["tests"]}
    assert all(e[3] and e[4] > 0 for e in edges)
    # Type-only and dynamic imports are not load-time dependencies.
    lazy = {(e[5], e[4]) for e in edges if e[0] == "imports" and not e[9]}
    assert lazy == {("src/services/billing.ts", 3), ("src/legacy/lazy.ts", 2)}

    with session_scope() as s:
        from aftermath.db.models import File

        rows = (
            s.query(File.path, Symbol.qualified_name, File.parse_status)
            .join(Symbol, Symbol.file_id == File.id)
            .filter(File.revision_id == rev)
        )
        by_file: dict[str, set] = {}
        status = {}
        for path, qn, st in rows:
            by_file.setdefault(path, set()).add(qn)
            status[path] = st
    for path, names in truth["symbols"].items():
        mod = path.rsplit(".", 1)[0]
        assert {f"{mod}.{n}" for n in names} <= by_file[path], by_file[path]
    assert [p for p, st in status.items() if st == "failed"] == truth["parse_failed"]


def test_ts_graph_and_health(ts_shop, client):
    repo_out, _ = ts_shop
    rid = repo_out["id"]
    graph = client.get(f"/api/repos/{rid}/graph").json()
    labels = {n["id"]: n["label"] for n in graph["nodes"]}
    assert labels["src/utils/index.ts"] == "utils/index.ts" and "src/cli.js" in labels
    health = client.get(f"/api/repos/{rid}/health").json()
    assert health["summary"]["files"] == 13


def _diff(repo: Path) -> str:
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    out = subprocess.run(
        ["git", "diff", "--cached", "--no-color"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    subprocess.run(["git", "reset", "-q", "--hard"], cwd=repo, check=True)
    return out


def test_ts_impact_benchmark(ts_shop, client):
    repo_out, repo = ts_shop
    rid = repo_out["id"]
    scenarios = json.loads((BENCH / "changes.json").read_text())["scenarios"]
    tp = fp = fn = 0
    report = []
    for sc in scenarios:
        for e in sc["edits"]:
            p = repo / e["path"]
            if e.get("delete"):
                p.unlink()
            elif "append" in e:
                p.write_text(p.read_text() + e["append"])
            else:
                assert e["find"] in p.read_text(), e
                p.write_text(p.read_text().replace(e["find"], e["replace"], 1))
        r = client.post(f"/api/repos/{rid}/analyses", json={"kind": "diff", "diff": _diff(repo)})
        wait_for_inline_jobs()
        a = client.get(f"/api/analyses/{r.json()['id']}").json()
        assert a["status"] == "done", a["error"]
        got = {(c["path"], c["qualified_name"], c["change_kind"]) for c in a["changed_symbols"]}
        for triple in sc["changes"]:
            assert tuple(triple) in got, (sc["name"], got)
        predicted = {f["path"] for f in a["findings"]}
        expected = set(sc["affected"])
        tp += len(predicted & expected)
        fp += len(predicted - expected)
        fn += len(expected - predicted)
        report.append((sc["name"], sorted(expected - predicted), sorted(predicted - expected)))
        sev = {f["path"]: f["severity"] for f in a["findings"]}
        for path in sc.get("breaking", []):
            assert sev.get(path) == "breaking", (sc["name"], path, sev)
        assert set(sc.get("tests", [])) <= {t["test_path"] for t in a["tests"]}, sc["name"]
    recall = tp / (tp + fn) if tp + fn else 1.0
    precision = tp / (tp + fp) if tp + fp else 1.0
    print(f"\nts impact benchmark: recall={recall:.3f} precision={precision:.3f}")
    for row in report:
        print("  ", row)
    record_benchmark(
        "typescript_impact",
        {"recall": round(recall, 3), "precision": round(precision, 3), "scenarios": len(scenarios)},
    )
    assert recall >= 0.85 and precision >= 0.8, report
