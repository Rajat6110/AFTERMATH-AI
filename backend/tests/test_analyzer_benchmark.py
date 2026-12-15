"""Score the analyzer against the hand-written ground truth in benchmarks/python_shop.

Precision and recall must both be 1.0 on this benchmark; it covers re-exports, relative
imports, src/ layout, star imports, TYPE_CHECKING, try/except imports and a syntax error.
"""

import json
import shutil
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import aliased

from aftermath.db.models import DependencyEdge, File, Symbol
from aftermath.db.session import session_scope
from aftermath.jobs.queue import wait_for_inline_jobs
from tests.conftest import _git, record_benchmark

BENCH = Path(__file__).resolve().parents[2] / "benchmarks" / "python_shop"


@pytest.fixture()
def scanned(client, tmp_path):
    repo = tmp_path / "python_shop"
    shutil.copytree(BENCH / "repo", repo)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "benchmark")
    created = client.post("/api/repos", json={"url": f"file://{repo}"}).json()
    wait_for_inline_jobs()
    repo_out = client.get(f"/api/repos/{created['repository']['id']}").json()
    assert repo_out["status"] == "ready", client.get(f"/api/runs/{created['run']['id']}").json()
    return repo_out


def _edges(revision_id: int):
    sf, tf = aliased(File), aliased(File)
    ss, ts = aliased(Symbol), aliased(Symbol)
    with session_scope() as s:
        return s.execute(
            select(
                DependencyEdge.relationship_type,
                DependencyEdge.confidence,
                DependencyEdge.target_external,
                DependencyEdge.evidence,
                DependencyEdge.line,
                sf.path,
                tf.path,
                ss.qualified_name,
                ts.qualified_name,
                DependencyEdge.runtime,
            )
            .join(sf, sf.id == DependencyEdge.source_file_id)
            .outerjoin(tf, tf.id == DependencyEdge.target_file_id)
            .join(ss, ss.id == DependencyEdge.source_symbol_id)
            .outerjoin(ts, ts.id == DependencyEdge.target_symbol_id)
            .where(DependencyEdge.revision_id == revision_id)
        ).all()


def _score(found: set, expected: set) -> tuple[float, float]:
    tp = len(found & expected)
    precision = tp / len(found) if found else 1.0
    recall = tp / len(expected) if expected else 1.0
    return precision, recall


def test_benchmark_precision_and_recall(scanned):
    truth = json.loads((BENCH / "expected.json").read_text())
    edges = _edges(scanned["latest_revision"]["id"])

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
        "python_analyzer",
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

    inherits = {(e[7], e[8]) for e in edges if e[0] == "inherits"}
    assert inherits == {tuple(x) for x in truth["inherits"]}

    tests = {(e[5], e[6]) for e in edges if e[0] == "tests"}
    assert tests == {tuple(x) for x in truth["tests"]}

    # Every edge carries the line of code that created it.
    assert all(e[3] and e[4] > 0 for e in edges)

    # Only module-level imports run at load time; TYPE_CHECKING and function imports do not.
    lazy = {(e[5], e[4]) for e in edges if e[0] == "imports" and not e[9]}
    assert lazy == {("src/shop/api.py", 7), ("src/shop/api.py", 22)}


def test_parse_failures_are_reported(scanned, client):
    files = {f["path"]: f for f in client.get(f"/api/repos/{scanned['id']}/tree").json()["files"]}
    truth = json.loads((BENCH / "expected.json").read_text())
    failed = {p for p, f in files.items() if f["parse_status"] == "failed"}
    assert failed == set(truth["parse_failed"])
    assert files["src/shop/models.py"]["parse_status"] == "ok"
    assert scanned["stats"]["graph"]["parse_failed"] == 1
    assert scanned["stats"]["analysis"]["parse_errors"]["scripts/broken.py"]


def test_graph_endpoints(scanned, client):
    rid = scanned["id"]
    g = client.get(f"/api/repos/{rid}/graph").json()
    ids = {n["id"] for n in g["nodes"]}
    assert "src/shop/models.py" in ids and "scripts/broken.py" in ids
    assert g["stats"]["files"] == len(ids) == 11
    models = next(n for n in g["nodes"] if n["id"] == "src/shop/models.py")
    assert models["importers"] == 4 and models["hot"]
    assert all(e["source"] in ids and e["target"] in ids for e in g["edges"])

    small = client.get(f"/api/repos/{rid}/graph", params={"max": 10, "include_tests": False})
    assert all(not n["is_test"] for n in small.json()["nodes"])

    hot = client.get(f"/api/repos/{rid}/hotfiles").json()
    assert hot[0]["path"] == "src/shop/models.py"
    assert all(not h["path"].startswith("tests/") and h["importers"] > 0 for h in hot)
    # The limit applies after test files and unimported files are filtered out.
    eligible = len(hot)
    assert len(client.get(f"/api/repos/{rid}/hotfiles?limit=2").json()) == min(2, eligible)
    assert eligible >= 3

    detail = client.get(
        f"/api/repos/{rid}/graph/file", params={"path": "src/shop/models.py"}
    ).json()
    importers = {e["source_path"] for e in detail["incoming"]}
    assert {"src/shop/api.py", "src/shop/services/billing.py", "src/shop/__init__.py"} <= importers
    assert detail["outgoing_external"] == ["dataclasses", "datetime"]
    assert detail["tested_by"] == ["tests/test_billing.py"]
    order = next(s for s in detail["symbols"] if s["name"] == "Order")
    assert order["used_by"] >= 3 and order["signature"] == "class Order(Base)"
    assert all(e["evidence"] for e in detail["incoming"])

    found = client.get(f"/api/repos/{rid}/symbols", params={"q": "charge"}).json()
    charge = next(s for s in found if s["qualified_name"] == "shop.services.billing.charge")
    sym = client.get(f"/api/repos/{rid}/symbols/{charge['id']}").json()
    callers = {e["source_symbol"]["qualified_name"] for e in sym["callers"]}
    assert {"shop.api.Handler.handle", "test_billing.test_charge"} <= callers
    callees = {e["target_symbol"]["qualified_name"] for e in sym["callees"]}
    assert "shop.utils.money.fmt" in callees

    sg = client.get(f"/api/repos/{rid}/graph", params={"level": "symbol"}).json()
    assert any(n["label"] == "charge" for n in sg["nodes"])

    health = client.get(f"/api/repos/{rid}/health").json()
    assert 0 <= health["score"] <= 100
    assert any(f["name"] == "Unparseable files" for f in health["factors"])
    assert client.get(f"/api/repos/{rid}/cycles").json() == []


def _cycle_repo(client, tmp_path, name, b_source):
    from tests.conftest import write

    repo = tmp_path / name
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    write(repo, "pkg/__init__.py", "")
    write(repo, "pkg/a.py", "from pkg import b\n\ndef fa():\n    return b.fb()\n")
    write(repo, "pkg/b.py", b_source)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "cycle")
    rid = client.post("/api/repos", json={"url": f"file://{repo}"}).json()["repository"]["id"]
    wait_for_inline_jobs()
    return rid


def test_lazy_import_does_not_count_as_cycle(client, tmp_path):
    rid = _cycle_repo(
        client, tmp_path, "lazy", "def fb():\n    from pkg.a import fa\n    return fa\n"
    )
    assert client.get(f"/api/repos/{rid}/cycles").json() == []
    # The dependency itself is still in the graph.
    edges = client.get(f"/api/repos/{rid}/graph").json()["edges"]
    assert {(e["source"], e["target"]) for e in edges} >= {
        ("pkg/a.py", "pkg/b.py"),
        ("pkg/b.py", "pkg/a.py"),
    }


def test_cycles_are_detected(client, tmp_path):
    from tests.conftest import write

    repo = tmp_path / "cyclic"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    write(repo, "pkg/__init__.py", "")
    write(repo, "pkg/a.py", "from pkg import b\n\ndef fa():\n    return b.fb()\n")
    write(repo, "pkg/b.py", "from pkg.a import fa\n\ndef fb():\n    return fa\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "cycle")
    rid = client.post("/api/repos", json={"url": f"file://{repo}"}).json()["repository"]["id"]
    wait_for_inline_jobs()
    assert client.get(f"/api/repos/{rid}/cycles").json() == [["pkg/a.py", "pkg/b.py"]]
    g = client.get(f"/api/repos/{rid}/graph").json()
    assert {n["id"] for n in g["nodes"] if n["in_cycle"]} == {"pkg/a.py", "pkg/b.py"}
