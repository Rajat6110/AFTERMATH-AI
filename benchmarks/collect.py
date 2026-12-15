"""Re-measure the benchmark tests and write backend/aftermath/data/benchmarks.json.

    cd backend && .venv/bin/python ../benchmarks/collect.py

Runs the analyzer and impact benchmark tests with AFTERMATH_BENCHMARK_OUT set, then stores
their numbers under "measured". The "recorded" section holds measurements that need a large
third-party checkout, Docker or a model key; those are kept as they are and edited by hand.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
OUT = BACKEND / "aftermath" / "data" / "benchmarks.json"
TESTS = [
    "tests/test_analyzer_benchmark.py",
    "tests/test_impact.py",
    "tests/test_ts_analyzer.py",
]


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "bench.json"
        env = {**os.environ, "AFTERMATH_BENCHMARK_OUT": str(raw)}
        code = subprocess.call(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *TESTS],
            cwd=BACKEND,
            env=env,
        )
        measured = json.loads(raw.read_text()) if raw.exists() else {}
    if code != 0 or not measured:
        print("benchmark tests failed; benchmarks.json left unchanged", file=sys.stderr)
        return 1
    data = json.loads(OUT.read_text()) if OUT.exists() else {}
    data["measured"] = measured
    data["measured_at"] = dt.date.today().isoformat()
    OUT.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {OUT.relative_to(BACKEND)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
