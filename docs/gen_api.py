"""Write docs/api.md from the FastAPI app's OpenAPI schema.

    cd backend && .venv/bin/python ../docs/gen_api.py
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from aftermath.api.main import app

OUT = Path(__file__).resolve().parent / "api.md"


def main() -> None:
    spec = app.openapi()
    groups: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            tag = (op.get("tags") or ["other"])[0]
            summary = (op.get("description") or op.get("summary") or "").strip().splitlines()
            groups[tag].append((method.upper(), path, summary[0] if summary else ""))
    lines = [
        "# API reference",
        "",
        "Generated from the OpenAPI schema by `docs/gen_api.py`; do not edit by hand.",
        "A running API serves the full interactive schema at `/docs` and `/openapi.json`.",
        "",
        "Every route except `/api/health`, `/api/auth/*` and `/api/github/webhook` needs a",
        "signed-in session when sign-in is configured. Writes are rate limited per user.",
        "",
    ]
    for tag in sorted(groups):
        lines += [f"## {tag.capitalize()}", "", "| Method | Path | What it does |", "|---|---|---|"]
        for method, path, summary in sorted(groups[tag], key=lambda r: (r[1], r[0])):
            lines.append(f"| `{method}` | `{path}` | {summary.replace('|', '\\|')} |")
        lines.append("")
    OUT.write_text("\n".join(lines))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
