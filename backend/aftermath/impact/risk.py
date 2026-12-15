"""Risk model v1: deterministic and explainable.

Six factors, each worth a fixed maximum number of points (100 in total). The score is the sum,
and every factor reports its raw value and the reason for its points, so the level can always
be traced back to facts about the change.
"""

from __future__ import annotations

from dataclasses import dataclass, field

MAX = {
    "reach": 30,
    "interface": 25,
    "shared": 15,
    "coverage": 15,
    "churn": 10,
    "confidence": 5,
}
HIGH, MEDIUM = 50, 25


@dataclass
class RiskInputs:
    graph_files: int  # source files in the dependency graph
    direct: int  # affected non-test files at depth 1
    transitive: int  # affected non-test files at depth 2+
    breaking: list[tuple[str, int]] = field(default_factory=list)  # (public symbol, dependants)
    hot_changed: list[tuple[str, int, int]] = field(default_factory=list)  # (path, rank, importers)
    coverage_total: int = 0  # changed + affected source files
    coverage_hit: int = 0  # ... of which at least one test reaches
    churn_avg: float = 0.0  # commits touching each changed file, on average
    churn_window: int = 0  # commits looked at
    inferred: int = 0  # affected files reached only through low-confidence edges
    affected: int = 0
    parse_failed: list[str] = field(default_factory=list)


def _factor(key: str, name: str, points: float, value: str, detail: str) -> dict:
    return {
        "key": key,
        "name": name,
        "points": round(min(points, MAX[key])),
        "max": MAX[key],
        "value": value,
        "detail": detail,
    }


def score(i: RiskInputs) -> tuple[int, str, list[dict]]:
    factors = []

    weighted = i.direct + 0.5 * i.transitive
    scale = max(10.0, 0.05 * i.graph_files)
    factors.append(
        _factor(
            "reach",
            "Reach",
            MAX["reach"] * min(1.0, weighted / scale),
            f"{i.direct} direct · {i.transitive} transitive",
            f"{i.direct + i.transitive} source files depend on the changed code"
            f" ({i.graph_files} source files in the dependency graph).",
        )
    )

    used = [(n, d) for n, d in i.breaking if d > 0]
    if used:
        names = ", ".join(n for n, _ in used[:3]) + (" …" if len(used) > 3 else "")
        pts, detail = MAX["interface"], f"Public interface changed and still in use: {names}."
    elif i.breaking:
        names = ", ".join(n for n, _ in i.breaking[:3])
        pts, detail = (
            8,
            f"Public interface changed ({names}), but nothing in the repository uses it.",
        )
    else:
        pts, detail = 0, "No public function, class or method was removed, renamed or re-signed."
    factors.append(_factor("interface", "Interface change", pts, str(len(i.breaking)), detail))

    if i.hot_changed:
        path, rank, importers = min(i.hot_changed, key=lambda h: h[1])
        pts = MAX["shared"] * (1 - rank / 10)
        detail = f"{path} is the #{rank + 1} most-imported file ({importers} files import it)."
    else:
        pts, detail = 0, "None of the changed files is among the 10 most-imported files."
    factors.append(_factor("shared", "Shared module", pts, str(len(i.hot_changed)), detail))

    if i.coverage_total:
        share = i.coverage_hit / i.coverage_total
        pts = MAX["coverage"] * (1 - share)
        value = f"{round(share * 100)}%"
        detail = (
            f"{i.coverage_hit} of {i.coverage_total} changed or affected source files are"
            " imported, called or subclassed by at least one test."
        )
    else:
        pts, value, detail = 0, "–", "No changed or affected source files to cover."
    factors.append(_factor("coverage", "Test coverage gap", pts, value, detail))

    pts = MAX["churn"] * min(1.0, i.churn_avg / 8)
    factors.append(
        _factor(
            "churn",
            "Churn",
            pts,
            f"{i.churn_avg:.1f}",
            f"Each changed file was touched by {i.churn_avg:.1f} of the last {i.churn_window}"
            " commits on average."
            if i.churn_window
            else "No history available.",
        )
    )

    share = i.inferred / i.affected if i.affected else 0.0
    pts = MAX["confidence"] * share + (MAX["confidence"] if i.parse_failed else 0)
    detail = f"{i.inferred} of {i.affected} affected files are reached only through inferred links."
    if i.parse_failed:
        detail += f" Could not parse: {', '.join(i.parse_failed[:3])}."
    factors.append(
        _factor("confidence", "Analysis confidence", pts, f"{round(share * 100)}%", detail)
    )

    total = min(100, sum(f["points"] for f in factors))
    level = "high" if total >= HIGH else "medium" if total >= MEDIUM else "low"
    return total, level, factors
