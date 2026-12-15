"""Mutation-based recall for the change impact engine.

For a git repository with a pytest suite:

1. clone it to a scratch directory and scan the clone with Aftermath (in-process, SQLite);
2. pick functions at random and, one at a time, make each raise on entry;
3. run the repository's tests and record which test files fail (the ground truth);
4. analyse the same diff with Aftermath and compare the recommended tests with the failures.

A mutant that no test notices is reported as a survivor and left out of recall.

    backend/.venv/bin/python benchmarks/mutation_recall.py REPO \
        --src backend/aftermath --tests-cwd backend --samples 40

Only run it on code you trust: it executes the repository's test suite.
"""

from __future__ import annotations

import argparse
import ast
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCRATCH = Path(tempfile.mkdtemp(prefix="aftermath-mutation-"))
os.environ.update(
    AFTERMATH_DATA_DIR=str(SCRATCH / "data"),
    AFTERMATH_ALLOW_LOCAL_REPOS="true",
    AFTERMATH_JOB_BACKEND="inline",
    AFTERMATH_DATABASE_URL=f"sqlite:///{SCRATCH / 'bench.db'}",
)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from aftermath.config import get_settings  # noqa: E402
from aftermath.db import session as db_session  # noqa: E402
from aftermath.db.models import Base  # noqa: E402
from aftermath.jobs.queue import wait_for_inline_jobs  # noqa: E402

FAIL_RE = re.compile(r"^(?:FAILED|ERROR) ([^\s:]+\.py)")
MARK = 'raise RuntimeError("aftermath mutant")'


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True
    ).stdout


def candidates(root: Path, src: str) -> list[tuple[str, str, int, int]]:
    """(path, qualname, insert line, indent) for every function with a body."""
    out = []
    for path in sorted((root / src).rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        if "/tests/" in f"/{rel}" or path.name.startswith("test_"):
            continue
        tree = ast.parse(path.read_text())

        def walk(node: ast.AST, prefix: str) -> None:
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.ClassDef):
                    walk(child, f"{prefix}{child.name}.")
                elif isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                    body = child.body
                    first = body[0]
                    is_doc = isinstance(first, ast.Expr) and isinstance(
                        getattr(first, "value", None), ast.Constant
                    )
                    if is_doc and len(body) == 1:
                        continue  # docstring-only stub (protocols, abstract methods)
                    anchor = body[1] if is_doc else first
                    out.append((rel, prefix + child.name, anchor.lineno, anchor.col_offset))
                    walk(child, f"{prefix}{child.name}.")

        walk(tree, "")
    return out


def mutate(root: Path, path: str, line: int, indent: int) -> None:
    p = root / path
    lines = p.read_text().splitlines(keepends=True)
    lines.insert(line - 1, " " * indent + MARK + "\n")
    p.write_text("".join(lines))


def failing_test_files(root: Path, tests_cwd: str, python: str, timeout: int) -> set[str]:
    cwd = root / tests_cwd
    proc = subprocess.run(
        [python, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=no", "-rfE"],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    prefix = "" if tests_cwd in ("", ".") else tests_cwd.rstrip("/") + "/"
    return {prefix + m.group(1) for ln in proc.stdout.splitlines() if (m := FAIL_RE.match(ln))}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("repo", type=Path, help="git repository (its HEAD is used)")
    ap.add_argument("--src", required=True, help="directory to mutate, relative to the repo")
    ap.add_argument("--tests-cwd", default=".", help="where to run pytest, relative to the repo")
    ap.add_argument("--python", default=sys.executable, help="interpreter that runs the tests")
    ap.add_argument("--samples", type=int, default=40)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--timeout", type=int, default=300)
    args = ap.parse_args()

    work = SCRATCH / "repo"
    subprocess.run(["git", "clone", "-q", str(args.repo.resolve()), str(work)], check=True)

    get_settings.cache_clear()
    engine = db_session.configure(get_settings().database_url)
    Base.metadata.create_all(engine)
    from aftermath.api.main import app

    with TestClient(app) as client:
        created = client.post("/api/repos", json={"url": f"file://{work}"}).json()
        wait_for_inline_jobs(timeout=600)
        rid = created["repository"]["id"]
        repo = client.get(f"/api/repos/{rid}").json()
        assert repo["status"] == "ready", repo

        baseline = failing_test_files(work, args.tests_cwd, args.python, args.timeout)
        if baseline:
            print(f"note: {len(baseline)} test file(s) already fail and are ignored")

        pool = candidates(work, args.src)
        random.Random(args.seed).shuffle(pool)
        rows, survivors, times = [], [], []
        for path, qual, line, indent in pool[: args.samples]:
            mutate(work, path, line, indent)
            try:
                failed = failing_test_files(work, args.tests_cwd, args.python, args.timeout)
                failed -= baseline
                diff = git(work, "diff", "--no-color")
                t = time.perf_counter()
                r = client.post(f"/api/repos/{rid}/analyses", json={"kind": "diff", "diff": diff})
                wait_for_inline_jobs()
                times.append(time.perf_counter() - t)
                a = client.get(f"/api/analyses/{r.json()['id']}").json()
            finally:
                git(work, "checkout", "--", ".")
            assert a["status"] == "done", a["error"]
            recommended = {x["test_path"] for x in a["tests"]}
            if not failed:
                survivors.append(f"{path}:{qual}")
                continue
            hit = failed & recommended
            rows.append((f"{path}:{qual}", len(failed), len(hit), len(recommended)))
            print(
                f"{len(hit)}/{len(failed)} failing test files recommended "
                f"({len(recommended)} recommended)  {path}:{qual}"
                + ("" if hit == failed else f"  missed={sorted(failed - recommended)}")
            )

    if not rows:
        print("no mutant was detected by the test suite; nothing to score")
        return 1
    total_failed = sum(r[1] for r in rows)
    total_hit = sum(r[2] for r in rows)
    full = sum(1 for r in rows if r[1] == r[2])
    print()
    print(f"mutants scored:      {len(rows)} (+{len(survivors)} not caught by any test)")
    print(f"test-file recall:    {total_hit / total_failed:.3f} ({total_hit}/{total_failed})")
    print(f"mutants fully found: {full}/{len(rows)}")
    print(f"mean recommended:    {sum(r[3] for r in rows) / len(rows):.1f} test files")
    print(f"analysis time:       median {sorted(times)[len(times) // 2] * 1000:.0f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
