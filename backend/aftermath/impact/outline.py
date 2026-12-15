"""Outline of a Python file for change classification.

Each definition gets its full line range (decorators included), its signature, and two
fingerprints of its syntax tree, so a changed line can be attributed to the innermost
definition and a change can be told apart from a reformat, a rename or a move.
"""

from __future__ import annotations

import ast
import hashlib
from dataclasses import dataclass

from aftermath.analyzer.python_parser import _signature

DefNode = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef


@dataclass
class Def:
    qualname: str  # relative to the module, e.g. "Signer.sign"
    name: str
    kind: str  # class | function | method
    parent: str | None
    start: int  # first line, decorators included
    end: int
    signature: str
    own: str  # fingerprint of this definition, nested definitions excluded
    shape: str  # fingerprint ignoring the name, for rename and move detection

    @property
    def is_public(self) -> bool:
        for part in self.qualname.split("."):
            if part.startswith("_") and not (part.startswith("__") and part.endswith("__")):
                return False
        return True


@dataclass
class Outline:
    defs: dict[str, Def]
    module_own: str  # fingerprint of module-level code, definitions excluded
    ok: bool = True
    error: str | None = None

    def innermost(self, line: int) -> Def | None:
        best: Def | None = None
        for d in self.defs.values():
            if d.start <= line <= d.end and (best is None or d.start >= best.start):
                best = d
        return best


def _hash(*parts: str) -> str:
    return hashlib.sha1("\x00".join(parts).encode()).hexdigest()[:16]


def _strip_doc(body: list[ast.stmt]) -> list[ast.stmt]:
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        return body[1:]
    return body


def _own_body(body: list[ast.stmt]) -> str:
    """Dump statements with nested definitions reduced to their names."""
    parts = []
    for stmt in _strip_doc(body):
        if isinstance(stmt, DefNode):
            parts.append(f"<def {stmt.name}>")
        else:
            parts.append(ast.dump(stmt))
    return "|".join(parts)


def _class_signature(node: ast.ClassDef) -> str:
    args = [ast.unparse(b) for b in node.bases] + [ast.unparse(k) for k in node.keywords]
    return f"class {node.name}({', '.join(args)})" if args else f"class {node.name}"


def outline(source: str) -> Outline:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError) as exc:
        return Outline({}, "", ok=False, error=f"{type(exc).__name__}: {exc}")

    defs: dict[str, Def] = {}

    def walk(body: list[ast.stmt], parent: str | None, parent_kind: str | None) -> None:
        for stmt in body:
            if not isinstance(stmt, DefNode):
                # Definitions under if/try/with at any level still belong to this scope.
                for field in ("body", "orelse", "finalbody", "handlers"):
                    inner = getattr(stmt, field, None)
                    if isinstance(inner, list):
                        if field == "handlers":
                            for h in inner:
                                walk(h.body, parent, parent_kind)
                        else:
                            walk(inner, parent, parent_kind)
                continue
            qual = f"{parent}.{stmt.name}" if parent else stmt.name
            start = min([stmt.lineno, *(d.lineno for d in stmt.decorator_list)])
            decos = [ast.dump(d) for d in stmt.decorator_list]
            if isinstance(stmt, ast.ClassDef):
                kind = "class"
                sig = _class_signature(stmt)
                head = ast.dump(ast.Tuple(elts=[*stmt.bases, *(k.value for k in stmt.keywords)]))
            else:
                kind = "method" if parent_kind == "class" else "function"
                sig = _signature(stmt)
                head = ast.dump(stmt.args) + (ast.dump(stmt.returns) if stmt.returns else "")
            own_body = _own_body(stmt.body)
            defs.setdefault(
                qual,
                Def(
                    qualname=qual,
                    name=stmt.name,
                    kind=kind,
                    parent=parent,
                    start=start,
                    end=stmt.end_lineno or stmt.lineno,
                    signature=sig,
                    own=_hash(sig, *decos, own_body),
                    shape=_hash(
                        kind, head, *decos, ast.dump(ast.Module(_strip_doc(stmt.body), []))
                    ),
                ),
            )
            walk(stmt.body, qual, kind)

    walk(tree.body, None, None)
    return Outline(defs, _hash(_own_body(tree.body)))
