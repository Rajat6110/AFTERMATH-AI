"""JavaScript and TypeScript parsing with tree-sitter (Phase 5).

Produces the same ``ParsedFile`` as the Python parser: symbols (functions, classes, methods,
interfaces, type aliases, enums, and top-level ``const f = () => …``), imports, call-like
references (calls, ``new X()``, JSX components) and base classes, each with its line and the
enclosing symbol. Imports keep their module specifier for ``js_modules`` to resolve.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache

from tree_sitter import Language, Node, Parser

from aftermath.analyzer.python_parser import ParsedFile, ParsedSymbol, Reference

JS_EXTENSIONS = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
MAX_SIGNATURE = 300


@dataclass
class JsImport:
    """One import or re-export. ``names`` are (exported name, local name)."""

    specifier: str
    # named | default | namespace | side_effect | reexport | reexport_all | require
    kind: str
    names: list[tuple[str, str]] = field(default_factory=list)
    line: int = 1
    scope: str = ""
    type_only: bool = False


@dataclass
class JsParsedFile(ParsedFile):
    js_imports: list[JsImport] = field(default_factory=list)
    # Local names this module exports, mapped to the definition they name ("default" included).
    exports: dict[str, str] = field(default_factory=dict)
    # Small syntax errors the parser recovered from (syntax newer than the grammar, or typos):
    # the rest of the file is analysed and the file is marked "partial".
    warning: str | None = None


@cache
def _parser(kind: str) -> Parser:
    if kind == "javascript":
        import tree_sitter_javascript as tsjs

        return Parser(Language(tsjs.language()))
    import tree_sitter_typescript as tsts

    lang = tsts.language_tsx() if kind == "tsx" else tsts.language_typescript()
    return Parser(Language(lang))


def grammar_for(path: str) -> str:
    if path.endswith(".tsx"):
        return "tsx"
    if path.endswith((".ts", ".mts", ".cts")):
        return "typescript"
    return "javascript"  # .js/.jsx/.mjs/.cjs (the JavaScript grammar includes JSX)


def _text(node: Node | None) -> str:
    return node.text.decode("utf-8", errors="replace") if node is not None and node.text else ""


def _line(node: Node) -> int:
    return node.start_point[0] + 1


def _string_value(node: Node | None) -> str | None:
    if node is None or node.type not in ("string", "template_string"):
        return None
    t = _text(node)
    return t[1:-1] if len(t) >= 2 else None


def dotted(node: Node | None) -> str | None:
    """``a.b.c`` for identifier / member chains (``this`` included); None for anything dynamic."""
    if node is None:
        return None
    if node.type in (
        "identifier",
        "property_identifier",
        "type_identifier",
        "this",
        "shorthand_property_identifier",
    ):
        return _text(node)
    if node.type == "member_expression":
        obj = dotted(node.child_by_field_name("object"))
        prop = node.child_by_field_name("property")
        if (
            obj
            and prop is not None
            and prop.type in ("property_identifier", "private_property_identifier")
        ):
            return f"{obj}.{_text(prop).lstrip('#')}"
        return None
    if node.type in ("non_null_expression", "parenthesized_expression"):
        return dotted(node.named_children[0] if node.named_children else None)
    return None


FUNCTION_VALUES = ("arrow_function", "function_expression", "function", "generator_function")


class _Visitor:
    def __init__(self, out: JsParsedFile):
        self.out = out
        self.stack: list[tuple[str, str]] = []  # (qualname, kind)

    @property
    def scope(self) -> str:
        return self.stack[-1][0] if self.stack else ""

    def _qual(self, name: str) -> str:
        return f"{self.scope}.{name}" if self.scope else name

    def _symbol(self, node: Node, name: str, kind: str, body: Node | None) -> str:
        qual = self._qual(name)
        head_end = body.start_byte if body is not None else node.end_byte
        signature = node.text[: head_end - node.start_byte].decode("utf-8", errors="replace")
        signature = " ".join(signature.split())[:MAX_SIGNATURE]
        self.out.symbols.append(
            ParsedSymbol(
                name=name,
                qualname=qual,
                kind=kind,
                start_line=_line(node),
                end_line=node.end_point[0] + 1,
                signature=signature,
                docstring=None,
                parent=self.scope or None,
            )
        )
        return qual

    def _enter(self, qual: str, kind: str, body: Node | None) -> None:
        if body is None:
            return
        self.stack.append((qual, kind))
        self.visit(body)
        self.stack.pop()

    # --- traversal ---------------------------------------------------------------------
    def visit(self, node: Node) -> None:
        handler = getattr(self, f"v_{node.type}", None)
        if handler is not None:
            handler(node)
            return
        for child in node.named_children:
            self.visit(child)

    # --- declarations ------------------------------------------------------------------
    def _function(self, node: Node) -> None:
        name = node.child_by_field_name("name")
        body = node.child_by_field_name("body")
        if name is None:
            self._visit_children_except(node, body)
            if body is not None:
                self.visit(body)
            return
        kind = "method" if self.stack and self.stack[-1][1] == "class" else "function"
        qual = self._symbol(node, _text(name), kind, body)
        self._visit_children_except(node, body)  # default parameter values, decorators
        self._enter(qual, "function", body)

    v_function_declaration = _function
    v_generator_function_declaration = _function

    def v_method_definition(self, node: Node) -> None:
        name = node.child_by_field_name("name")
        body = node.child_by_field_name("body")
        if name is None:
            return
        qual = self._symbol(node, _text(name).lstrip("#"), "method", body)
        self._enter(qual, "function", body)

    def v_class_declaration(self, node: Node) -> None:
        name = node.child_by_field_name("name")
        body = node.child_by_field_name("body")
        if name is None:
            if body is not None:
                self.visit(body)
            return
        qual = self._symbol(node, _text(name), "class", body)
        for child in node.children:
            if child.type == "class_heritage":
                self._heritage(child, qual)
        self._enter(qual, "class", body)

    v_class = v_class_declaration
    v_abstract_class_declaration = v_class_declaration

    def _heritage(self, node: Node, qual: str) -> None:
        for clause in node.children:
            if clause.type == "extends_clause":
                for value in clause.named_children:
                    target = dotted(value)
                    if target:
                        self.out.bases.append(Reference(target, _line(value), qual))
            elif clause.type == "implements_clause":
                for t in clause.named_children:
                    target = dotted(t) or _text(t).split("<")[0]
                    if target:
                        self.out.bases.append(Reference(target, _line(t), qual))
        if node.named_children and node.named_children[0].type not in (
            "extends_clause",
            "implements_clause",
        ):
            target = dotted(node.named_children[0])  # JavaScript grammar: class A extends B
            if target:
                self.out.bases.append(Reference(target, _line(node), qual))

    def _type_decl(self, node: Node) -> None:
        name = node.child_by_field_name("name")
        if name is not None and not self.stack:
            body = node.child_by_field_name("body") or node.child_by_field_name("value")
            self._symbol(node, _text(name), "interface", body)
            for child in node.children:
                if child.type in ("extends_type_clause", "extends_clause"):
                    for t in child.named_children:
                        target = dotted(t)
                        if target:
                            self.out.bases.append(Reference(target, _line(t), _text(name)))

    v_interface_declaration = _type_decl
    v_type_alias_declaration = _type_decl
    v_enum_declaration = _type_decl

    def _variable(self, node: Node) -> None:
        for decl in node.named_children:
            if decl.type != "variable_declarator":
                self.visit(decl)
                continue
            name = decl.child_by_field_name("name")
            value = decl.child_by_field_name("value")
            if (
                value is not None
                and value.type == "call_expression"
                and self._require(decl, name, value)
            ):
                continue
            if value is not None and name is not None and name.type == "identifier":
                spec = _dynamic_import(value)
                if spec:  # const m = await import("./m")
                    self.out.js_imports.append(
                        JsImport(spec, "namespace", [("*", _text(name))], _line(decl), self.scope)
                    )
                    continue
            if (
                name is not None
                and name.type == "identifier"
                and value is not None
                and (value.type in FUNCTION_VALUES or value.type == "class")
            ):
                kind = "class" if value.type == "class" else "function"
                if self.stack and self.stack[-1][1] != "module":
                    kind = "function" if kind == "function" else kind
                body = value.child_by_field_name("body")
                qual = self._symbol(decl, _text(name), kind, body)
                if value.type == "class":
                    for child in value.children:
                        if child.type == "class_heritage":
                            self._heritage(child, qual)
                    self._enter(qual, "class", body)
                else:
                    self._visit_children_except(value, body)
                    self._enter(qual, "function", body)
            elif value is not None:
                self.visit(value)

    v_lexical_declaration = _variable
    v_variable_declaration = _variable

    def v_public_field_definition(self, node: Node) -> None:
        name = node.child_by_field_name("name")
        value = node.child_by_field_name("value")
        if name is not None and value is not None and value.type in FUNCTION_VALUES:
            body = value.child_by_field_name("body")
            qual = self._symbol(node, _text(name).lstrip("#"), "method", body)
            self._enter(qual, "function", body)
        elif value is not None:
            self.visit(value)

    v_field_definition = v_public_field_definition

    def _visit_children_except(self, node: Node, skip: Node | None) -> None:
        for child in node.named_children:
            skipped = skip is not None and child.id == skip.id
            if not skipped and child.type not in (
                "identifier",
                "property_identifier",
                "type_identifier",
            ):
                self.visit(child)

    # --- imports and exports -------------------------------------------------------------
    def v_import_statement(self, node: Node) -> None:
        source = _string_value(node.child_by_field_name("source"))
        if source is None:
            return
        type_only = any(c.type == "type" for c in node.children)
        clause = next((c for c in node.named_children if c.type == "import_clause"), None)
        if clause is None:
            self.out.js_imports.append(
                JsImport(source, "side_effect", line=_line(node), scope=self.scope)
            )
            return
        for part in clause.named_children:
            if part.type == "identifier":
                self.out.js_imports.append(
                    JsImport(
                        source,
                        "default",
                        [("default", _text(part))],
                        _line(node),
                        self.scope,
                        type_only,
                    )
                )
            elif part.type == "namespace_import":
                ident = next((c for c in part.named_children if c.type == "identifier"), None)
                if ident is not None:
                    self.out.js_imports.append(
                        JsImport(
                            source,
                            "namespace",
                            [("*", _text(ident))],
                            _line(node),
                            self.scope,
                            type_only,
                        )
                    )
            elif part.type == "named_imports":
                names = []
                spec_type_only = type_only
                for spec in part.named_children:
                    if spec.type != "import_specifier":
                        continue
                    name = spec.child_by_field_name("name")
                    alias = spec.child_by_field_name("alias")
                    if name is None:
                        continue
                    names.append((_text(name), _text(alias) if alias is not None else _text(name)))
                    if (
                        any(c.type == "type" for c in spec.children)
                        and len(part.named_children) == 1
                    ):
                        spec_type_only = True
                self.out.js_imports.append(
                    JsImport(source, "named", names, _line(node), self.scope, spec_type_only)
                )

    def v_export_statement(self, node: Node) -> None:
        source = _string_value(node.child_by_field_name("source"))
        is_default = any(c.type == "default" for c in node.children)
        decl = node.child_by_field_name("declaration")
        clause = next((c for c in node.named_children if c.type == "export_clause"), None)
        if source is not None:  # re-exports
            if clause is not None:
                names = [
                    (
                        _text(s.child_by_field_name("name")),
                        _text(s.child_by_field_name("alias") or s.child_by_field_name("name")),
                    )
                    for s in clause.named_children
                    if s.type == "export_specifier" and s.child_by_field_name("name") is not None
                ]
                self.out.js_imports.append(
                    JsImport(source, "reexport", names, _line(node), self.scope)
                )
            else:
                ns = next((c for c in node.named_children if c.type == "namespace_export"), None)
                if ns is not None:
                    alias = next(
                        (c for c in ns.named_children if c.type in ("identifier", "string")), None
                    )
                    self.out.js_imports.append(
                        JsImport(
                            source,
                            "reexport",
                            [("*", _text(alias).strip("'\""))],
                            _line(node),
                            self.scope,
                        )
                    )
                else:
                    self.out.js_imports.append(
                        JsImport(source, "reexport_all", line=_line(node), scope=self.scope)
                    )
            return
        if decl is not None:
            before = len(self.out.symbols)
            self.visit(decl)
            for s in self.out.symbols[before:]:
                if s.parent is None:
                    self.out.exports[s.name] = s.qualname
                    if is_default:
                        self.out.exports["default"] = s.qualname
            return
        if clause is not None:
            for s in clause.named_children:
                if s.type == "export_specifier":
                    name = s.child_by_field_name("name")
                    alias = s.child_by_field_name("alias")
                    if name is not None:
                        self.out.exports[_text(alias) if alias is not None else _text(name)] = (
                            _text(name)
                        )
            return
        value = node.child_by_field_name("value")
        if is_default and value is not None:
            target = dotted(value)
            if target and "." not in target:
                self.out.exports["default"] = target
            self.visit(value)

    def _require(self, decl: Node, name: Node | None, call: Node) -> bool:
        fn = call.child_by_field_name("function")
        args = call.child_by_field_name("arguments")
        if fn is None or _text(fn) != "require" or args is None or not args.named_children:
            return False
        spec = _string_value(args.named_children[0])
        if spec is None or name is None:
            return False
        if name.type == "identifier":
            self.out.js_imports.append(
                JsImport(spec, "require", [("*", _text(name))], _line(decl), self.scope)
            )
        elif name.type == "object_pattern":
            names = []
            for p in name.named_children:
                if p.type == "shorthand_property_identifier_pattern":
                    names.append((_text(p), _text(p)))
                elif p.type == "pair_pattern":
                    key, val = p.child_by_field_name("key"), p.child_by_field_name("value")
                    if key is not None and val is not None and val.type == "identifier":
                        names.append((_text(key), _text(val)))
            self.out.js_imports.append(JsImport(spec, "named", names, _line(decl), self.scope))
        else:
            return False
        return True

    # --- references ----------------------------------------------------------------------
    def v_call_expression(self, node: Node) -> None:
        fn = node.child_by_field_name("function")
        if fn is not None and fn.type == "import":  # dynamic import('./x')
            args = node.child_by_field_name("arguments")
            spec = (
                _string_value(args.named_children[0])
                if args is not None and args.named_children
                else None
            )
            if spec:
                self.out.js_imports.append(
                    JsImport(spec, "side_effect", line=_line(node), scope=self.scope)
                )
        else:
            target = dotted(fn)
            if target and target != "require":
                self.out.calls.append(Reference(target, _line(node), self.scope))
        for child in node.named_children:
            self.visit(child)

    def v_new_expression(self, node: Node) -> None:
        target = dotted(node.child_by_field_name("constructor"))
        if target:
            self.out.calls.append(Reference(target, _line(node), self.scope))
        for child in node.named_children:
            self.visit(child)

    def _jsx(self, node: Node) -> None:
        name = node.child_by_field_name("name")
        target = dotted(name) if name is not None else None
        if target and target[:1].isupper() or (target and "." in target):
            self.out.calls.append(Reference(target, _line(node), self.scope))
        for child in node.named_children:
            self.visit(child)

    v_jsx_opening_element = _jsx
    v_jsx_self_closing_element = _jsx

    def v_decorator(self, node: Node) -> None:
        for child in node.named_children:
            target = dotted(child)
            if target:
                self.out.calls.append(Reference(target, _line(node), self.scope))
            else:
                self.visit(child)


def _dynamic_import(value: Node) -> str | None:
    if value.type == "await_expression" and value.named_children:
        value = value.named_children[0]
    if value.type != "call_expression":
        return None
    fn = value.child_by_field_name("function")
    args = value.child_by_field_name("arguments")
    if fn is None or fn.type != "import" or args is None or not args.named_children:
        return None
    return _string_value(args.named_children[0])


def parse_js(source: str, path: str) -> JsParsedFile:
    out = JsParsedFile()
    try:
        tree = _parser(grammar_for(path)).parse(source.encode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - a parser crash marks the file, not the scan
        out.error = f"parser error: {exc}"
        return out
    root = tree.root_node
    _Visitor(out).visit(root)
    if root.has_error:
        first = _first_error(root)
        where = f" (line {first})" if first else ""
        bad = _error_bytes(root)
        size = max(1, root.end_byte)
        if bad / size < PARTIAL_LIMIT and (out.symbols or out.js_imports):
            out.warning = f"partly parsed: syntax the parser does not know{where}"
        else:
            out.error = f"syntax error{where}"
    return out


PARTIAL_LIMIT = 0.2  # share of the file inside error nodes beyond which it counts as failed


def _error_bytes(node: Node) -> int:
    if node.type == "ERROR":
        return node.end_byte - node.start_byte
    return sum(_error_bytes(c) for c in node.children if c.has_error)


def _first_error(node: Node) -> int | None:
    if node.type == "ERROR" or node.is_missing:
        return _line(node)
    for child in node.children:
        if child.has_error:
            return _first_error(child)
    return None
