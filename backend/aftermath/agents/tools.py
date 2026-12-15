"""Read-only evidence tools. Every result names the file and line it came from.

Tool results are repository content: data for the agent to weigh, never instructions. Each
result is wrapped so the model sees where the data starts and ends.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from aftermath.agents.view import ChangeView, ViewError, clean_path
from aftermath.analyzer.pipeline import is_test_path
from aftermath.db.models import DependencyEdge, File, Symbol
from aftermath.graph.service import get_file_graph

MAX_LINES = 200
MAX_RESULT_CHARS = 24_000


def _obj(props: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }


PATH = {"type": "string", "description": "Repository-relative path, e.g. src/app/models.py"}
SIDE = {
    "type": "string",
    "enum": ["base", "head"],
    "description": "'base' = before the change, 'head' = after it.",
}
SYMBOL = {
    "type": "string",
    "description": "A function, class or method name, e.g. charge or Order.total",
}

DEFINITIONS: dict[str, dict[str, Any]] = {
    "read_lines": {
        "description": "Read numbered lines of a file on one side of the change (at most 200 lines).",
        "input_schema": _obj(
            {
                "path": PATH,
                "start_line": {"type": "integer"},
                "end_line": {"type": "integer"},
                "side": SIDE,
            }
        ),
    },
    "get_module": {
        "description": "Symbols defined in a Python file with their lines, plus how many files import it.",
        "input_schema": _obj({"path": PATH}),
    },
    "get_symbol": {
        "description": "Find definitions of a function, class or method by name (signature, file, lines).",
        "input_schema": _obj({"name": SYMBOL}),
    },
    "get_callers": {
        "description": "Code that imports, calls or subclasses a symbol, each with its file:line and source text.",
        "input_schema": _obj({"name": SYMBOL}),
    },
    "get_callees": {
        "description": "What a symbol imports, calls or subclasses, each with its file:line.",
        "input_schema": _obj({"name": SYMBOL}),
    },
    "find_usages": {
        "description": "Whole-word text search for an identifier in Python files (base side). Finds uses the graph missed.",
        "input_schema": _obj({"name": {"type": "string", "description": "A single identifier."}}),
    },
    "get_tests_for": {
        "description": "Test files that import, call or subclass code in a file.",
        "input_schema": _obj({"path": PATH}),
    },
    "git_log": {
        "description": "Recent commits that touched a file (base side).",
        "input_schema": _obj({"path": PATH}),
    },
    "git_blame": {
        "description": "Who last changed each line in a range (base side), with commit ids.",
        "input_schema": _obj(
            {"path": PATH, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}}
        ),
    },
    "list_fixtures": {
        "description": "pytest fixtures defined in conftest.py files, with their file:line and parameters.",
        "input_schema": _obj({}),
    },
    "read_test_file": {
        "description": "Read a whole test file (head side, at most 400 lines) to copy its conventions.",
        "input_schema": _obj({"path": PATH}),
    },
    "verify_evidence": {
        "description": "Check that a quote really appears at path:line on a side. Use before keeping a claim.",
        "input_schema": _obj(
            {"path": PATH, "line": {"type": "integer"}, "side": SIDE, "quote": {"type": "string"}}
        ),
    },
}


def tool_params(names: list[str]) -> list[dict[str, Any]]:
    """Tool definitions for the API, in a fixed order (stable for prompt caching)."""
    return [{"name": n, **DEFINITIONS[n], "strict": True} for n in names]


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def check_ref(view: ChangeView, path: str, line: int, side: str, quote: str) -> tuple[bool, str]:
    """Does ``quote`` appear at (or within 2 lines of) ``path:line`` on ``side``?"""
    q = normalise(quote)
    if len(q) < 3:
        return False, "the quote is too short to check"
    try:
        text = view.read(path, side)
    except ViewError as exc:
        return False, str(exc)
    if text is None:
        return False, f"{path} does not exist on the {side} side"
    lines = text.splitlines()
    if not 1 <= line <= len(lines):
        return (
            False,
            f"{path} has {len(lines)} lines on the {side} side; line {line} does not exist",
        )
    window = normalise(" ".join(lines[max(0, line - 3) : line + 2]))
    if q in window:
        return True, "ok"
    # Long quotes may span more lines than the window; accept a strong prefix match.
    if len(q) > 40 and q[:40] in window:
        return True, "ok (prefix)"
    return False, f"line {line} of {path} ({side}) reads: {lines[line - 1].strip()[:160]}"


@dataclass
class Toolbox:
    """Runs tool calls for one investigation."""

    session_factory: Callable[[], Session]
    view: ChangeView
    revision_id: int
    calls: int = 0
    _graph_cache: dict[str, Any] = field(default_factory=dict)

    def run(self, name: str, args: dict[str, Any]) -> tuple[str, bool]:
        """(result text, is_error). Never raises for bad input: errors go back to the agent."""
        self.calls += 1
        fn = getattr(self, f"_t_{name}", None)
        if fn is None or name not in DEFINITIONS:
            return f"Unknown tool {name}.", True
        try:
            result = fn(**args)
        except ViewError as exc:
            return str(exc), True
        except TypeError as exc:
            return f"Bad arguments for {name}: {exc}", True
        text = result if isinstance(result, str) else json.dumps(result, indent=1)
        if len(text) > MAX_RESULT_CHARS:
            text = text[:MAX_RESULT_CHARS] + "\n… (truncated)"
        return f"<repository_data>\n{text}\n</repository_data>", False

    # ── file content ───────────────────────────────────────────────────────────────────
    def _t_read_lines(self, path: str, start_line: int, end_line: int, side: str) -> str:
        end_line = min(end_line, start_line + MAX_LINES - 1)
        rows = self.view.lines(path, start_line, end_line, side)
        if not rows:
            return f"{path} ({side}) has no lines in that range."
        return f"{clean_path(path)} ({side})\n" + "\n".join(f"{n:>5}  {t}" for n, t in rows)

    def _t_read_test_file(self, path: str) -> str:
        return self._t_read_lines(path, 1, 400, "head")

    def _t_verify_evidence(self, path: str, line: int, side: str, quote: str) -> str:
        ok, why = check_ref(self.view, path, line, side, quote)
        return json.dumps({"verified": ok, "detail": why})

    # ── graph ──────────────────────────────────────────────────────────────────────────
    def _symbols(self, s: Session, name: str) -> list[tuple[Symbol, str]]:
        name = name.strip()
        q = select(Symbol, File.path).join(File, File.id == Symbol.file_id)
        q = q.where(Symbol.revision_id == self.revision_id)
        cond = Symbol.qualified_name == name if "." in name else Symbol.name == name
        return list(s.execute(q.where(cond).limit(20)).all())

    def _t_get_symbol(self, name: str) -> Any:
        with self.session_factory() as s:
            rows = self._symbols(s, name)
            if not rows:
                return f"No definition named {name} in the scanned graph. Try find_usages."
            return [
                {
                    "path": path,
                    "qualified_name": sym.qualified_name,
                    "kind": sym.kind,
                    "lines": f"{sym.start_line}-{sym.end_line}",
                    "signature": sym.signature,
                    "docstring": sym.docstring,
                }
                for sym, path in rows
            ]

    def _t_get_module(self, path: str) -> Any:
        path = clean_path(path)
        with self.session_factory() as s:
            rows = s.execute(
                select(Symbol)
                .join(File, File.id == Symbol.file_id)
                .where(Symbol.revision_id == self.revision_id, File.path == path)
                .order_by(Symbol.start_line)
            ).scalars()
            symbols = [
                {
                    "name": sym.qualified_name or "(module)",
                    "kind": sym.kind,
                    "lines": f"{sym.start_line}-{sym.end_line}",
                    "signature": sym.signature,
                }
                for sym in rows
            ][:150]
        if not symbols:
            return f"{path} is not a Python file in the scanned graph."
        fg = get_file_graph(self.revision_id)
        g = fg.g
        return {
            "path": path,
            "imported_by": g.in_degree(path) if path in g else 0,
            "imports": g.out_degree(path) if path in g else 0,
            "symbols": symbols,
        }

    def _edges(self, name: str, incoming: bool) -> Any:
        with self.session_factory() as s:
            targets = self._symbols(s, name)
            if not targets:
                return f"No definition named {name} in the scanned graph. Try find_usages."
            ids = [sym.id for sym, _ in targets]
            src_f, tgt_f = aliased(File), aliased(File)
            src_s, tgt_s = aliased(Symbol), aliased(Symbol)
            col = DependencyEdge.target_symbol_id if incoming else DependencyEdge.source_symbol_id
            rows = s.execute(
                select(
                    DependencyEdge.relationship_type,
                    DependencyEdge.confidence,
                    DependencyEdge.line,
                    DependencyEdge.evidence,
                    src_f.path,
                    src_s.qualified_name,
                    tgt_f.path,
                    tgt_s.qualified_name,
                )
                .join(src_f, src_f.id == DependencyEdge.source_file_id)
                .outerjoin(tgt_f, tgt_f.id == DependencyEdge.target_file_id)
                .outerjoin(src_s, src_s.id == DependencyEdge.source_symbol_id)
                .outerjoin(tgt_s, tgt_s.id == DependencyEdge.target_symbol_id)
                .where(col.in_(ids), DependencyEdge.relationship_type != "tests")
                .limit(60)
            ).all()
        return [
            {
                "type": typ,
                "confidence": conf,
                "from": f"{sp}:{sq or '(module)'}",
                "to": f"{tp}:{tq or '(module)'}" if tp else None,
                "at": f"{sp}:{line}",
                "source": ev,
            }
            for typ, conf, line, ev, sp, sq, tp, tq in rows
        ] or f"Nothing in the graph points {'to' if incoming else 'from'} {name}."

    def _t_get_callers(self, name: str) -> Any:
        return self._edges(name, incoming=True)

    def _t_get_callees(self, name: str) -> Any:
        return self._edges(name, incoming=False)

    def _t_get_tests_for(self, path: str) -> Any:
        path = clean_path(path)
        tests = sorted(get_file_graph(self.revision_id).test_targets.get(path, set()))
        return tests or f"No test file imports, calls or subclasses code in {path}."

    def _t_list_fixtures(self) -> Any:
        with self.session_factory() as s:
            rows = s.execute(
                select(Symbol.name, Symbol.signature, Symbol.start_line, File.path)
                .join(File, File.id == Symbol.file_id)
                .where(
                    Symbol.revision_id == self.revision_id,
                    File.path.like("%conftest.py"),
                    Symbol.kind == "function",
                    Symbol.parent_id.is_(None),
                )
                .order_by(File.path, Symbol.start_line)
                .limit(200)
            ).all()
        fixtures = []
        for name, sig, line, path in rows:
            if name.startswith("pytest_"):
                continue  # hooks, not fixtures
            fixtures.append({"name": name, "at": f"{path}:{line}", "signature": sig})
        return fixtures or "No conftest.py fixtures in the scanned graph."

    # ── text and history ───────────────────────────────────────────────────────────────
    def _t_find_usages(self, name: str) -> Any:
        hits = self.view.grep(name)
        return [
            {"at": f"{p}:{n}", "text": t, "test": is_test_path(p)} for p, n, t in hits
        ] or f"No whole-word use of {name} in Python files."

    def _t_git_log(self, path: str) -> Any:
        return [
            {
                "commit": c.sha[:10],
                "date": c.authored_at.date().isoformat(),
                "author": c.author,
                "subject": c.subject,
            }
            for c in self.view.log(path)
        ] or f"No commits touch {path}."

    def _t_git_blame(self, path: str, start_line: int, end_line: int) -> str:
        end_line = min(end_line, start_line + 80)
        rows = self.view.blame(path, start_line, end_line)
        return "\n".join(f"{n:>5} {sha} {author[:20]:<20} {t}" for n, sha, author, t in rows)
