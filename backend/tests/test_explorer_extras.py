"""Folder matrix, CODEOWNERS and authorship, and churn hotspots."""

from __future__ import annotations

import shutil

import pytest

from aftermath.graph.ownership import owners_for, parse_codeowners
from aftermath.jobs.queue import wait_for_inline_jobs
from tests.conftest import _git, write
from tests.test_impact import BENCH


def test_codeowners_rules():
    rules = parse_codeowners(
        "# comment\n"
        "*            @org/everyone\n"
        "*.md         @org/docs   # inline comment\n"
        "/src/shop/   @org/shop\n"
        "utils/       @org/utils\n"
        "src/**/api.py @alice @bob\n"
    )
    assert owners_for(rules, "README.md").owners == ("@org/docs",)
    assert owners_for(rules, "src/shop/models.py").owners == ("@org/shop",)
    # Unanchored directory: matches at any depth; the later rule wins.
    assert owners_for(rules, "src/shop/utils/money.py").owners == ("@org/utils",)
    assert owners_for(rules, "src/shop/api.py").owners == ("@alice", "@bob")
    assert owners_for(rules, "scripts/broken.py").owners == ("@org/everyone",)
    # An anchored pattern does not match deeper copies of the name.
    assert owners_for(parse_codeowners("/src/ @x\n"), "lib/src/a.py") is None


@pytest.fixture()
def owned_shop(client, tmp_path):
    repo = tmp_path / "python_shop"
    shutil.copytree(BENCH / "repo", repo)
    _git(repo, "init", "-q", "-b", "main")
    write(repo, ".github/CODEOWNERS", "*  @org/all\n/src/shop/utils/  @org/utils\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "start")
    for i in range(3):  # money.py changes three times, billing.py once
        p = repo / "src/shop/utils/money.py"
        p.write_text(p.read_text() + f"\n# change {i}\n")
        _git(repo, "commit", "-q", "-am", f"money {i}")
    p = repo / "src/shop/services/billing.py"
    p.write_text(p.read_text() + "\n# tweak\n")
    _git(repo, "commit", "-q", "-am", "billing", "--author", "Bo Other <bo@example.com>")
    created = client.post("/api/repos", json={"url": f"file://{repo}"}).json()
    wait_for_inline_jobs()
    return created["repository"]["id"]


def test_matrix(client, owned_shop):
    m = client.get(f"/api/repos/{owned_shop}/matrix?depth=3").json()
    names = [g["name"] for g in m["groups"]]
    assert {"src/shop", "src/shop/services", "src/shop/utils"} <= set(names)
    cells = {(c["from"], c["to"]): c for c in m["cells"]}
    assert cells[("src/shop/services", "src/shop/utils")]["count"] >= 1
    # The most depended-on group sorts last.
    assert names.index("src/shop/utils") > names.index("src/shop/services")
    auto = client.get(f"/api/repos/{owned_shop}/matrix").json()
    assert auto["depth"] == 3 and len(auto["groups"]) >= 4
    tests_too = client.get(f"/api/repos/{owned_shop}/matrix?depth=1&include_tests=true").json()
    assert "tests" in [g["name"] for g in tests_too["groups"]]


def test_ownership(client, owned_shop):
    o = client.get(f"/api/repos/{owned_shop}/ownership?path=src/shop/utils/money.py").json()
    assert o["codeowners"] == {
        "file": ".github/CODEOWNERS",
        "owners": ["@org/utils"],
        "pattern": "/src/shop/utils/",
        "line": 2,
    }
    assert o["commits"] == 4 and o["authors"][0] == {
        **o["authors"][0],
        "name": "Ada Dev",
        "commits": 4,
    }
    b = client.get(f"/api/repos/{owned_shop}/ownership?path=src/shop/services/billing.py").json()
    assert b["codeowners"]["owners"] == ["@org/all"]
    assert {a["name"] for a in b["authors"]} == {"Ada Dev", "Bo Other"}


def test_hotspots(client, owned_shop):
    h = client.get(f"/api/repos/{owned_shop}/hotspots?weeks=4").json()
    files = {f["path"]: f for f in h["files"]}
    money = files["src/shop/utils/money.py"]
    assert money["commits"] == 4 and len(money["weekly"]) == 4 and money["weekly"][-1] == 4
    assert (
        money["importers"] >= 1 and money["score"] > files["src/shop/services/billing.py"]["score"]
    )
    assert h["files"][0]["path"] == "src/shop/utils/money.py"
    assert all(not f["path"].startswith("tests/") for f in h["files"])
    assert len(h["risk"]) == 4


def test_hotspots_count_every_analysis(client, owned_shop):
    sha = client.get(f"/api/repos/{owned_shop}/commits?limit=1").json()[0]["sha"]
    levels = []
    for _ in range(2):  # the newest analysis must land in the last week too
        r = client.post(f"/api/repos/{owned_shop}/analyses", json={"kind": "commit", "commit": sha})
        assert r.status_code == 202, r.text
        wait_for_inline_jobs()
        a = client.get(f"/api/analyses/{r.json()['id']}").json()
        assert a["status"] == "done", (a["status"], a.get("error"), a.get("created_at"))
        levels.append(a["risk_level"])
    risk = client.get(f"/api/repos/{owned_shop}/hotspots?weeks=4").json()["risk"]
    assert sum(r["analyses"] for r in risk) == 2, risk
    assert risk[-1]["analyses"] == 2 and risk[-1]["high"] == levels.count("high")
