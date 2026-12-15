"""Phase 3: diff parsing, change classification, blast cone, risk, and the analyses API.

``test_impact_benchmark`` scores the engine against hand-labelled scenarios in
benchmarks/python_shop/changes.json and requires recall of affected modules >= 85%.
"""

from __future__ import annotations

import difflib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from aftermath.impact.classify import classify_file, detect_moves
from aftermath.impact.diff import DiffError, apply_hunks, parse_unified
from aftermath.impact.risk import RiskInputs, score
from aftermath.jobs.queue import wait_for_inline_jobs
from tests.conftest import _git, record_benchmark

BENCH = Path(__file__).resolve().parents[2] / "benchmarks" / "python_shop"

GIT_DIFF = """\
diff --git a/pkg/a.py b/pkg/a.py
index 1111111..2222222 100644
--- a/pkg/a.py
+++ b/pkg/a.py
@@ -1,4 +1,5 @@
 def f(x):
-    return x
+    y = x + 1
+    return y


@@ -10,2 +11,2 @@ def g():
-    pass
+    return 1
 # end
diff --git a/old.py b/new.py
similarity index 90%
rename from old.py
rename to new.py
diff --git a/gone.py b/gone.py
deleted file mode 100644
--- a/gone.py
+++ /dev/null
@@ -1 +0,0 @@
-X = 1
diff --git a/img.png b/img.png
new file mode 100644
Binary files /dev/null and b/img.png differ
"""


# ── diff parsing ─────────────────────────────────────────────────────────────────────


def test_parse_git_diff():
    files = parse_unified(GIT_DIFF)
    assert [(f.path, f.status) for f in files] == [
        ("pkg/a.py", "modified"),
        ("new.py", "renamed"),
        ("gone.py", "deleted"),
        ("img.png", "added"),
    ]
    a = files[0]
    assert (a.additions, a.deletions) == (3, 2)
    assert a.removed_lines() == {2, 10}
    assert a.added_lines() == {2, 3, 11}
    assert files[3].binary
    assert files[2].removed_lines() == {1}


def test_parse_plain_unified_diff_and_errors():
    files = parse_unified("--- x.py\n+++ x.py\n@@ -1 +1 @@\n-a = 1\n+a = 2\n")
    assert [(f.path, f.status, f.additions) for f in files] == [("x.py", "modified", 1)]
    with pytest.raises(DiffError):
        parse_unified("just some text\n")


def test_content_that_looks_like_a_header_stays_content():
    text = "--- a/x.py\n+++ b/x.py\n@@ -1,2 +1,2 @@\n--- not a header\n+++ also content\n a\n"
    (f,) = parse_unified(text)
    assert f.hunks[0].lines == ["--- not a header", "+++ also content", " a"]


def test_apply_hunks_round_trip_and_mismatch():
    old = "def f(x):\n    return x\n\n\nA = 1\n"
    (fd,) = parse_unified(
        "--- a/m.py\n+++ b/m.py\n@@ -1,2 +1,3 @@\n"
        " def f(x):\n-    return x\n+    y = x\n+    return y\n"
    )
    assert apply_hunks(old, fd) == "def f(x):\n    y = x\n    return y\n\n\nA = 1\n"
    assert apply_hunks("something else\n", fd) is None


# ── classification ───────────────────────────────────────────────────────────────────


def _classify(old: str, new: str, path: str = "m.py"):
    text = "".join(
        difflib.unified_diff(
            old.splitlines(keepends=True),
            new.splitlines(keepends=True),
            f"a/{path}",
            f"b/{path}",
            n=3,
        )
    )
    (fd,) = parse_unified(text)
    return {(c.qualname, c.change_kind) for c in classify_file(fd, old, new).changes}


BASE = '''import os

LIMIT = 3


class Cart:
    """A cart."""

    def add(self, item):
        return item

    def _key(self):
        return 1


def total(cart, tax=0):
    return 1
'''


def test_classify_kinds():
    assert _classify(BASE, BASE.replace("return item", "return [item]")) == {
        ("Cart.add", "body_changed")
    }
    assert _classify(BASE, BASE.replace("tax=0", "tax=0, *, rate=1")) == {
        ("total", "signature_changed")
    }
    assert _classify(BASE, BASE.replace('"""A cart."""', '"""A shopping cart."""')) == {
        ("Cart", "cosmetic")
    }
    assert _classify(BASE, BASE.replace("def _key(self):", "def _cache_key(self):")) == {
        ("Cart._cache_key", "renamed")
    }
    assert _classify(BASE, BASE.replace("LIMIT = 3", "LIMIT = 4")) == {("", "body_changed")}
    assert _classify(BASE, BASE.replace("LIMIT = 3", "LIMIT = 3  # max items")) == {
        ("", "cosmetic")
    }
    removed = BASE.replace("    def _key(self):\n        return 1\n\n", "")
    assert _classify(BASE, removed) == {("Cart._key", "removed")}
    assert ("helper", "added") in _classify(BASE, BASE + "\n\ndef helper():\n    return 2\n")


def test_classify_decorator_change_belongs_to_the_function():
    new = BASE.replace("def total(", "@cached\ndef total(")
    assert _classify(BASE, new) == {("total", "body_changed")}


def test_detect_moves_across_files():
    a_old, a_new = "def fmt(v):\n    return str(v)\n", ""
    b_old, b_new = "X = 1\n", "X = 1\n\n\ndef fmt(v):\n    return str(v)\n"
    changes = []
    for path, old, new in (("a.py", a_old, a_new), ("b.py", b_old, b_new)):
        text = "".join(
            difflib.unified_diff(
                old.splitlines(True), new.splitlines(True), f"a/{path}", f"b/{path}"
            )
        )
        (fd,) = parse_unified(text)
        changes += classify_file(fd, old, new).changes
    detect_moves(changes)
    moved = [c for c in changes if c.change_kind == "moved"]
    assert [(c.path, c.qualname, c.old_path) for c in moved] == [("b.py", "fmt", "a.py")]


def test_risk_levels_and_factors():
    low = score(RiskInputs(graph_files=100, direct=0, transitive=0))
    assert low[1] == "low" and len(low[2]) == 6
    assert all({"name", "points", "max", "value", "detail"} <= set(f) for f in low[2])
    high = score(
        RiskInputs(
            graph_files=100,
            direct=12,
            transitive=20,
            breaking=[("charge", 5)],
            hot_changed=[("models.py", 0, 40)],
            coverage_total=10,
            coverage_hit=2,
            churn_avg=9,
            churn_window=200,
        )
    )
    assert high[1] == "high" and high[0] >= 80
    assert sum(f["max"] for f in high[2]) == 100


# ── end to end: benchmark scenarios ──────────────────────────────────────────────────


@pytest.fixture()
def shop(client, tmp_path):
    repo = tmp_path / "python_shop"
    shutil.copytree(BENCH / "repo", repo)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "benchmark")
    created = client.post("/api/repos", json={"url": f"file://{repo}"}).json()
    wait_for_inline_jobs()
    rid = created["repository"]["id"]
    assert client.get(f"/api/repos/{rid}").json()["status"] == "ready"
    return rid, repo


def _apply(repo: Path, edits: list[dict]) -> None:
    for e in edits:
        p = repo / e["path"]
        if e.get("delete"):
            p.unlink()
        elif "append" in e:
            p.write_text(p.read_text() + e["append"])
        else:
            text = p.read_text()
            assert e["find"] in text, e
            p.write_text(text.replace(e["find"], e["replace"], 1))


def _working_diff(repo: Path) -> str:
    return subprocess.run(
        ["git", "diff", "--no-color"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout


def _analyse(client, rid: int, body: dict) -> dict:
    r = client.post(f"/api/repos/{rid}/analyses", json=body)
    assert r.status_code == 202, r.text
    wait_for_inline_jobs()
    out = client.get(f"/api/analyses/{r.json()['id']}").json()
    assert out["status"] == "done", out["error"]
    return out


def test_impact_benchmark(client, shop):
    rid, repo = shop
    scenarios = json.loads((BENCH / "changes.json").read_text())["scenarios"]
    tp = fp = fn = 0
    report = []
    for sc in scenarios:
        _apply(repo, sc["edits"])
        a = _analyse(client, rid, {"kind": "diff", "diff": _working_diff(repo)})
        _git(repo, "checkout", "--", ".")

        got_changes = {
            (c["path"], c["qualified_name"], c["change_kind"]) for c in a["changed_symbols"]
        }
        for path, qual, kind in sc["changes"]:
            assert (path, qual, kind) in got_changes, (sc["name"], got_changes)

        predicted = {f["path"] for f in a["findings"] if f["depth"] <= 3}
        expected = set(sc["affected"])
        tp += len(predicted & expected)
        fp += len(predicted - expected)
        fn += len(expected - predicted)
        report.append((sc["name"], sorted(expected - predicted), sorted(predicted - expected)))

        for f in a["findings"]:
            assert f["evidence"], f  # every affected file shows why
            assert all(step["path"] and step["line"] for step in f["evidence"]), f
        for path in sc.get("breaking", []):
            sev = {f["path"]: f["severity"] for f in a["findings"]}
            assert sev.get(path) == "breaking", (sc["name"], path, sev)
        recommended = {t["test_path"] for t in a["tests"]}
        assert set(sc.get("tests", [])) <= recommended, (sc["name"], recommended)
        assert len(a["risk_factors"]) == 6

    recall = tp / (tp + fn) if tp + fn else 1.0
    precision = tp / (tp + fp) if tp + fp else 1.0
    print(f"\nimpact benchmark: recall={recall:.3f} precision={precision:.3f}")
    for name, missed, extra in report:
        print(f"  {name}: missed={missed} extra={extra}")
    record_benchmark(
        "python_impact",
        {"recall": round(recall, 3), "precision": round(precision, 3), "scenarios": len(scenarios)},
    )
    assert recall >= 0.85, report
    assert precision >= 0.8, report


def test_finding_explains_the_path(client, shop):
    rid, repo = shop
    _apply(repo, [{"path": "src/shop/utils/money.py", "find": ".2f", "replace": ".3f"}])
    a = _analyse(client, rid, {"kind": "diff", "diff": _working_diff(repo), "title": "fmt"})
    assert a["title"] == "fmt"
    billing = next(f for f in a["findings"] if f["path"] == "src/shop/services/billing.py")
    assert billing["depth"] == 1 and billing["confirmed"]
    step = billing["evidence"][0]
    assert step["via"] == "calls" and "m.fmt(" in step["evidence"]
    assert "charge() calls fmt()" in billing["explanation"]
    cli = next(f for f in a["findings"] if f["path"] == "src/shop/cli.py")
    assert cli["depth"] == 3 and len(cli["evidence"]) == 3

    cone = client.get(f"/api/analyses/{a['id']}/cone").json()
    assert cone["seeds"] == ["src/shop/utils/money.py"]
    assert {x["path"] for x in cone["affected"]} >= {"src/shop/cli.py"}
    diff = client.get(f"/api/analyses/{a['id']}/diff").json()
    assert diff["files"][0]["hunks"][0]["lines"]
    # The explorer overlay asks for the cone to be included even past the node limit.
    capped = client.get(f"/api/repos/{rid}/graph?max=10&analysis={a['id']}").json()
    shown = {n["id"] for n in capped["nodes"]}
    assert {"src/shop/utils/money.py", "src/shop/cli.py"} <= shown

    listed = client.get(f"/api/repos/{rid}/analyses").json()
    assert listed[0]["id"] == a["id"] and listed[0]["repository_name"]
    assert client.get("/api/analyses").json()[0]["id"] == a["id"]
    repo_out = client.get(f"/api/repos/{rid}").json()
    assert repo_out["latest_analysis"]["id"] == a["id"]
    assert client.delete(f"/api/analyses/{a['id']}").status_code == 204
    assert client.get(f"/api/analyses/{a['id']}").status_code == 404


def test_compare_branches(client, shop):
    rid, repo = shop
    _git(repo, "checkout", "-q", "-b", "feature")
    _apply(repo, [{"path": "src/shop/models.py", "find": "def full_name", "replace": "def name"}])
    _git(repo, "commit", "-q", "-am", "Rename full_name")
    _git(repo, "checkout", "-q", "main")

    a = _analyse(client, rid, {"kind": "compare", "base": "main", "head": "feature"})
    assert (a["base_ref"], a["head_ref"]) == ("main", "feature")
    assert a["head_sha"] and a["files_changed"] == 1
    assert {(c["qualified_name"], c["change_kind"]) for c in a["changed_symbols"]} == {
        ("User.name", "renamed")
    }
    assert "src/shop/api.py" in {f["path"] for f in a["findings"]}
    branches = client.get(f"/api/repos/{rid}/branches").json()
    assert {"main", "feature"} <= set(branches["branches"])

    bad = client.post(f"/api/repos/{rid}/analyses", json={"kind": "compare", "head": "nope"})
    wait_for_inline_jobs()
    failed = client.get(f"/api/analyses/{bad.json()['id']}").json()
    assert failed["status"] == "failed" and "not found" in failed["error"]


def test_commit_analysis_hides_secrets(client, sample_repo):
    created = client.post("/api/repos", json={"url": f"file://{sample_repo}"}).json()
    wait_for_inline_jobs()
    rid = created["repository"]["id"]
    head = client.get(f"/api/repos/{rid}/commits?limit=1").json()[0]["sha"]
    a = _analyse(client, rid, {"kind": "commit", "commit": head})
    assert a["title"] == "Add config and assets"
    by_path = {f["path"]: f for f in a["files"]}
    assert "secret" in by_path[".env"]["note"]
    assert (
        by_path[".env.example"]["note"] is None or "secret" not in by_path[".env.example"]["note"]
    )
    diff = client.get(f"/api/analyses/{a['id']}/diff").json()
    assert "do-not-read" not in json.dumps(diff)
    assert "PRIVATE KEY" not in json.dumps(diff)
    assert "do-not-read" not in json.dumps(a)


def test_create_validation(client, shop):
    rid, _ = shop
    assert client.post(f"/api/repos/{rid}/analyses", json={"kind": "commit"}).status_code == 422
    assert (
        client.post(
            f"/api/repos/{rid}/analyses", json={"kind": "diff", "diff": "hello"}
        ).status_code
        == 422
    )
    assert client.post(f"/api/repos/{rid}/analyses", json={"kind": "weird"}).status_code == 422
    assert client.post("/api/repos/999/analyses", json={"kind": "pr", "pr": 1}).status_code == 404


FIXTURE_REPO = {
    "app/__init__.py": "",
    "app/registry.py": (
        "ROUTES = {}\n\n\ndef route(path):\n    def deco(fn):\n"
        "        ROUTES[path] = fn\n        return fn\n\n    return deco\n"
    ),
    "app/routes.py": (
        "from app.registry import route\n\n\ndef helper(x):\n    return x + 1\n\n\n"
        '@route("/a")\ndef view_a():\n    return helper(1)\n'
    ),
    "app/main.py": 'from app import routes\n\nAPP = {"routes": routes}\n',
    "tests/conftest.py": (
        "import pytest\n\n\n@pytest.fixture\ndef server():\n"
        "    from app.main import APP\n\n    return APP\n"
    ),
    "tests/test_server.py": "def test_serve(server):\n    assert server\n",
    "tests/test_other.py": "def test_nothing():\n    assert True\n",
}


def test_registration_and_fixtures_carry_the_blast(client, tmp_path):
    """Route decorators and pytest fixtures are invisible to imports and calls alone.

    helper ← view_a (same file) ← routes module (registered by @route) ← app/main.py
    ← conftest `server` fixture ← test_serve(server).
    """
    repo = tmp_path / "fixtures_app"
    for rel, text in FIXTURE_REPO.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "app")
    rid = client.post("/api/repos", json={"url": f"file://{repo}"}).json()["repository"]["id"]
    wait_for_inline_jobs()

    _apply(repo, [{"path": "app/routes.py", "find": "x + 1", "replace": "x + 2"}])
    a = _analyse(client, rid, {"kind": "diff", "diff": _working_diff(repo)})
    depth = {f["path"]: f["depth"] for f in a["findings"]}
    assert depth == {"app/main.py": 1, "tests/conftest.py": 2, "tests/test_server.py": 3}
    test_server = next(f for f in a["findings"] if f["path"] == "tests/test_server.py")
    assert test_server["evidence"][-1]["from"].endswith("test_serve")
    assert {t["test_path"] for t in a["tests"]} == {"tests/test_server.py"}


def test_missing_clone_is_cloned_again(client, shop):
    """Hosts with an ephemeral disk lose clones on restart; analyses still work."""
    from aftermath.config import get_settings
    from aftermath.ingest.scanner import repo_path

    rid, repo = shop
    clone = repo_path(get_settings(), rid)
    shutil.rmtree(clone)
    assert client.get(f"/api/repos/{rid}/commits").json()  # cloned again on demand
    shutil.rmtree(clone)
    _apply(repo, [{"path": "src/shop/utils/money.py", "find": ".2f", "replace": ".3f"}])
    a = _analyse(client, rid, {"kind": "diff", "diff": _working_diff(repo)})
    assert (clone / "HEAD").exists()
    assert any(f["path"] == "src/shop/services/billing.py" for f in a["findings"])
