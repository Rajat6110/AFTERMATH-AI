"""Measure AI investigations on the labelled python_shop scenarios (Phase 4 exit criteria).

For each scenario in benchmarks/python_shop/changes.json: apply the change, run the change
analysis, run an investigation with Claude, then (with --run-tests) approve every generated test
and run it in the Docker sandbox on both sides of the change.

Reports per scenario and in total:
- findings kept, evidence references verified / cited, claims removed by the evidence checks;
- findings outside the labelled affected files (a proxy for unsupported claims; people still
  need to judge them in the UI to measure the real mistake rate);
- generated tests that pass on the unchanged base, and tests that catch the change
  (pass before, fail after);
- time and cost per investigation.

    AFTERMATH_ANTHROPIC_API_KEY=... backend/.venv/bin/python benchmarks/investigation_eval.py \\
        --run-tests --out investigation-eval.json

    # Any configured provider and model, e.g. through OpenRouter:
    AFTERMATH_OPENROUTER_API_KEY=... backend/.venv/bin/python benchmarks/investigation_eval.py \\
        --provider openrouter --model <model id> --run-tests

--scripted uses the deterministic test agents from backend/tests instead of Claude (free; checks
that this script works, its numbers mean nothing). Spends real money without it.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRATCH = Path(tempfile.mkdtemp(prefix="aftermath-inv-eval-"))
os.environ.update(
    AFTERMATH_DATA_DIR=str(SCRATCH / "data"),
    AFTERMATH_ALLOW_LOCAL_REPOS="true",
    AFTERMATH_JOB_BACKEND="inline",
    AFTERMATH_DATABASE_URL=f"sqlite:///{SCRATCH / 'eval.db'}",
)
sys.path.insert(0, str(HERE.parent / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from aftermath.config import get_settings  # noqa: E402
from aftermath.db import session as db_session  # noqa: E402
from aftermath.db.models import Base  # noqa: E402
from aftermath.jobs.queue import wait_for_inline_jobs  # noqa: E402


def git(cwd: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "eval", "GIT_AUTHOR_EMAIL": "eval@example.invalid",
           "GIT_COMMITTER_NAME": "eval", "GIT_COMMITTER_EMAIL": "eval@example.invalid"}  # fmt: skip
    return subprocess.run(
        ["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True
    ).stdout


def apply(repo: Path, edits: list[dict]) -> None:
    for e in edits:
        p = repo / e["path"]
        if e.get("delete"):
            p.unlink()
        elif "append" in e:
            p.write_text(p.read_text() + e["append"])
        else:
            p.write_text(p.read_text().replace(e["find"], e["replace"], 1))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--scenarios", type=int, default=0, help="only the first N scenarios")
    ap.add_argument("--run-tests", action="store_true", help="approve and run generated tests")
    ap.add_argument("--scripted", action="store_true", help="use the test agents, not Claude")
    ap.add_argument("--out", type=Path, help="write the full results as JSON")
    ap.add_argument("--provider", help="provider id (default: the server's default)")
    ap.add_argument("--model", help="model id for that provider")
    args = ap.parse_args()

    if args.scripted:
        from aftermath.agents import pipeline
        from tests.test_agents import Scripted

        os.environ.setdefault("ANTHROPIC_API_KEY", "scripted")
        backend = Scripted()
        pipeline.make_backend = lambda provider, settings: backend  # type: ignore[assignment]

    get_settings.cache_clear()
    Base.metadata.create_all(db_session.configure(get_settings().database_url))
    from aftermath.api.main import app

    scenarios = json.loads((HERE / "python_shop" / "changes.json").read_text())["scenarios"]
    if args.scenarios:
        scenarios = scenarios[: args.scenarios]
    repo = SCRATCH / "python_shop"
    shutil.copytree(HERE / "python_shop" / "repo", repo)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "benchmark")

    rows = []
    with TestClient(app) as client:
        rid = client.post("/api/repos", json={"url": f"file://{repo}"}).json()["repository"]["id"]
        wait_for_inline_jobs(timeout=600)
        for sc in scenarios:
            apply(repo, sc["edits"])
            diff = git(repo, "diff", "--no-color")
            git(repo, "checkout", "--", ".")
            r = client.post(f"/api/repos/{rid}/analyses", json={"kind": "diff", "diff": diff, "title": sc["name"]})
            wait_for_inline_jobs()
            aid = r.json()["id"]
            t0 = time.monotonic()
            choice = {k: v for k, v in (("provider", args.provider), ("model", args.model)) if v}
            r = client.post(f"/api/analyses/{aid}/investigations", json=choice or None)
            if r.status_code != 202:
                print(f"cannot start: {r.json()}")
                return 1
            wait_for_inline_jobs(timeout=1800)
            inv = client.get(f"/api/investigations/{r.json()['id']}").json()
            wall = time.monotonic() - t0
            report = inv["report"] or {}
            expected = set(sc["affected"]) | {e["path"] for e in sc["edits"]}
            outside = [f["path"] for f in inv["findings"] if f["path"] not in expected]
            tests = []
            if args.run_tests:
                for t in inv["tests"]:
                    client.post(f"/api/tests/{t['id']}/approve")
                    wait_for_inline_jobs(timeout=1800)
                    tests.append(client.get(f"/api/tests/{t['id']}").json())
            row = {
                "scenario": sc["name"],
                "status": inv["status"],
                "error": inv["error"],
                "seconds": round(wall, 1),
                "cost_usd": inv["cost_usd"],
                "findings": len(inv["findings"]),
                "refs_cited": (report.get("evidence") or {}).get("refs", 0),
                "refs_verified": (report.get("evidence") or {}).get("verified", 0),
                "claims_removed": len(report.get("rejected_claims") or []),
                "findings_outside_labels": outside,
                "tests_generated": len(inv["tests"]),
                "tests_green_on_base": sum(
                    1 for t in tests if (t["results"].get("base") or {}).get("outcome") == "passed"
                ),
                "tests_catching_change": sum(1 for t in tests if t["results"].get("verdict") == "catches"),
                "early_exit": report.get("early_exit", False),
            }
            rows.append(row)
            print(
                f"{row['status']:>6} {row['seconds']:>6.1f}s ${row['cost_usd']:.3f} "
                f"findings={row['findings']} refs={row['refs_verified']}/{row['refs_cited']} "
                f"removed={row['claims_removed']} outside={len(outside)} "
                f"tests={row['tests_generated']} green_on_base={row['tests_green_on_base']} "
                f"catches={row['tests_catching_change']}  {sc['name']}"
            )

    done = [r for r in rows if r["status"] == "done"]
    ran = [r for r in done if not r["early_exit"]]
    gen = sum(r["tests_generated"] for r in done)
    summary = {
        "investigations": len(rows),
        "finished": len(done),
        "median_seconds": sorted(r["seconds"] for r in ran)[len(ran) // 2] if ran else None,
        "max_seconds": max((r["seconds"] for r in ran), default=None),
        "total_cost_usd": round(sum(r["cost_usd"] for r in rows), 4),
        "findings": sum(r["findings"] for r in done),
        "claims_removed": sum(r["claims_removed"] for r in done),
        "findings_outside_labels": sum(len(r["findings_outside_labels"]) for r in done),
        "tests_generated": gen,
        "tests_green_on_base": sum(r["tests_green_on_base"] for r in done) if args.run_tests else None,
        "tests_catching_change": sum(r["tests_catching_change"] for r in done) if args.run_tests else None,
    }
    print("\n" + json.dumps(summary, indent=1))
    if args.out:
        args.out.write_text(json.dumps({"summary": summary, "scenarios": rows}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
