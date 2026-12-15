"""Extract definitions, imports, calls and base classes from one Python file using ``ast``.

The parser never executes code. It records *references* by their dotted text
(``foo``, ``mod.func``, ``self.method``); resolving them to files and symbols happens later,
once every file in the repository has been parsed.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field

MAX_SIGNATURE = 300


@dataclass
class ParsedSymbol:
    name: str
    qualname: str  # relative to the module, e.g. "Signer.sign"
    kind: str  # class | function | method
    start_line: int
    end_line: int
    signature: str | None
    docstring: str | None
    parent: str | None  # qualname of the enclosing class/function
    params: list[str] = field(default_factory=list)  # functions: argument names
    is_fixture: bool = False  # decorated with pytest's @fixture


# Decorators that only wrap a function. Any other decorator on a module-level function is
# treated as a registration (@app.route, @router.get, @click.command, @receiver, ...): the
# module hands the function to something at import time.
WRAPPING_DECORATORS = {
    "overload",
    "wraps",
    "lru_cache",
    "cache",
    "cached",
    "contextmanager",
    "asynccontextmanager",
    "staticmethod",
    "classmethod",
    "property",
    "cached_property",
    "abstractmethod",
    "final",
    "override",
    "deprecated",
    "singledispatch",
    "total_ordering",
    "dataclass",
    "fixture",
}


def _decorator_name(deco: ast.expr) -> str | None:
    """``fixture`` for ``@pytest.fixture`` and ``@pytest.fixture(scope=...)``."""
    target = dotted(deco.func if isinstance(deco, ast.Call) else deco)
    return target.split(".")[-1] if target else None


@dataclass
class ImportRef:
    module: str | None  # "a.b" for `import a.b` / `from a.b import x`; None for `from . import x`
    names: list[tuple[str, str | None]] | None  # [(name, asname)] for from-imports
    alias: str | None  # `import a.b as c` -> "c"
    level: int  # relative import depth (0 = absolute)
    line: int
    scope: str  # enclosing symbol qualname ("" = module level)
    type_only: bool = False  # inside `if TYPE_CHECKING:`


@dataclass
class Reference:
    target: str  # dotted text: "foo", "mod.func", "self.method"
    line: int
    scope: str  # enclosing symbol qualname ("" = module level)


@dataclass
class ParsedFile:
    symbols: list[ParsedSymbol] = field(default_factory=list)
    imports: list[ImportRef] = field(default_factory=list)
    calls: list[Reference] = field(default_factory=list)
    bases: list[Reference] = field(default_factory=list)
    registrations: list[Reference] = field(default_factory=list)
    error: str | None = None


def dotted(node: ast.AST) -> str | None:
    """``a.b.c`` for Name/Attribute chains; None for anything dynamic."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def _signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    sig = f"{prefix} {node.name}({ast.unparse(node.args)})"
    if node.returns is not None:
        sig += f" -> {ast.unparse(node.returns)}"
    return sig[:MAX_SIGNATURE]


def _first_line(doc: str | None) -> str | None:
    if not doc:
        return None
    return doc.strip().splitlines()[0][:300] if doc.strip() else None


class _Visitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.out = ParsedFile()
        self.stack: list[tuple[str, str]] = []  # (qualname, kind)
        self.type_checking = 0

    @property
    def scope(self) -> str:
        return self.stack[-1][0] if self.stack else ""

    def _qual(self, name: str) -> str:
        return f"{self.scope}.{name}" if self.scope else name

    # --- definitions -------------------------------------------------------------------
    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        qual = self._qual(node.name)
        bases = ", ".join(ast.unparse(b) for b in node.bases)
        self.out.symbols.append(
            ParsedSymbol(
                name=node.name,
                qualname=qual,
                kind="class",
                start_line=node.lineno,
                end_line=node.end_lineno or node.lineno,
                signature=f"class {node.name}({bases})" if bases else f"class {node.name}",
                docstring=_first_line(ast.get_docstring(node)),
                parent=self.scope or None,
            )
        )
        for base in node.bases:
            target = dotted(base)
            if target:
                self.out.bases.append(Reference(target, base.lineno, qual))
        for deco in node.decorator_list:
            self._decorator(deco)
        self.stack.append((qual, "class"))
        for stmt in node.body:
            self.visit(stmt)
        self.stack.pop()

    def _function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        qual = self._qual(node.name)
        in_class = bool(self.stack) and self.stack[-1][1] == "class"
        self.out.symbols.append(
            ParsedSymbol(
                name=node.name,
                qualname=qual,
                kind="method" if in_class else "function",
                start_line=node.lineno,
                end_line=node.end_lineno or node.lineno,
                signature=_signature(node),
                docstring=_first_line(ast.get_docstring(node)),
                parent=self.scope or None,
                params=[
                    a.arg
                    for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)
                    if a.arg not in ("self", "cls")
                ],
                is_fixture=any(_decorator_name(d) == "fixture" for d in node.decorator_list),
            )
        )
        for deco in node.decorator_list:
            self._decorator(deco)
        if not self.stack and any(
            (_decorator_name(d) or "fixture") not in WRAPPING_DECORATORS
            and not (dotted(d.func if isinstance(d, ast.Call) else d) or "").startswith(
                ("pytest.mark", "mark.")
            )
            for d in node.decorator_list
        ):
            # Registered at import time: the module itself uses the function.
            self.out.registrations.append(Reference(node.name, node.lineno, ""))
        # Defaults and annotations are evaluated in the enclosing scope.
        for expr in [*node.args.defaults, *node.args.kw_defaults]:
            if expr is not None:
                self.visit(expr)
        self.stack.append((qual, "function"))
        for stmt in node.body:
            self.visit(stmt)
        self.stack.pop()

    visit_FunctionDef = _function
    visit_AsyncFunctionDef = _function

    def _decorator(self, deco: ast.expr) -> None:
        # `@name` uses `name` like a call; `@name(...)` is visited as a normal call.
        target = dotted(deco)
        if target:
            self.out.calls.append(Reference(target, deco.lineno, self.scope))
        else:
            self.visit(deco)

    # --- imports -----------------------------------------------------------------------
    def visit_If(self, node: ast.If) -> None:
        guard = dotted(node.test)
        if guard and guard.split(".")[-1] == "TYPE_CHECKING":
            self.visit(node.test)
            self.type_checking += 1
            for stmt in node.body:
                self.visit(stmt)
            self.type_checking -= 1
            for stmt in node.orelse:
                self.visit(stmt)
        else:
            self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.out.imports.append(
                ImportRef(
                    alias.name,
                    None,
                    alias.asname,
                    0,
                    node.lineno,
                    self.scope,
                    self.type_checking > 0,
                )
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        names = [(a.name, a.asname) for a in node.names]
        self.out.imports.append(
            ImportRef(
                node.module,
                names,
                None,
                node.level or 0,
                node.lineno,
                self.scope,
                self.type_checking > 0,
            )
        )

    # --- usage -------------------------------------------------------------------------
    def visit_Call(self, node: ast.Call) -> None:
        target = dotted(node.func)
        if target:
            self.out.calls.append(Reference(target, node.lineno, self.scope))
        self.generic_visit(node)


def parse_python(source: str, filename: str = "<file>") -> ParsedFile:
    try:
        tree = ast.parse(source, filename=filename, type_comments=False)
    except (SyntaxError, ValueError, RecursionError) as exc:
        msg = exc.msg if isinstance(exc, SyntaxError) else str(exc)
        line = getattr(exc, "lineno", None)
        return ParsedFile(error=f"{msg} (line {line})" if line else msg)
    visitor = _Visitor()
    try:
        visitor.visit(tree)
    except RecursionError:
        return ParsedFile(error="file is nested too deeply to analyse")
    return visitor.out
