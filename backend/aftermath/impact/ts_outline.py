"""Outline of a JavaScript / TypeScript file for change classification (Phase 5).

Same structures as the Python outline. Fingerprints are built from the syntax tree's tokens
with comments dropped and nested definitions replaced by their names, so reformatting and
comment edits are cosmetic, and a change inside a method is not a change of its class.
"""

from __future__ import annotations

import hashlib

from tree_sitter import Node

from aftermath.analyzer.ts_parser import FUNCTION_VALUES, _parser, grammar_for
from aftermath.impact.outline import Def, Outline

DEF_TYPES = {
    "function_declaration": "function",
    "generator_function_declaration": "function",
    "class_declaration": "class",
    "abstract_class_declaration": "class",
    "interface_declaration": "interface",
    "type_alias_declaration": "interface",
    "enum_declaration": "interface",
    "method_definition": "method",
}
SKIP_TOKENS = {";"}


def _hash(*parts: str) -> str:
    return hashlib.sha1("\x00".join(parts).encode()).hexdigest()[:16]


def _def_info(node: Node) -> tuple[str, Node | None] | None:
    """(kind, name node) when ``node`` defines something."""
    if node.type in DEF_TYPES:
        return DEF_TYPES[node.type], node.child_by_field_name("name")
    if node.type == "variable_declarator":
        value = node.child_by_field_name("value")
        name = node.child_by_field_name("name")
        if value is not None and name is not None and name.type == "identifier":
            if value.type in FUNCTION_VALUES:
                return "function", name
            if value.type == "class":
                return "class", name
    if node.type in ("public_field_definition", "field_definition"):
        value = node.child_by_field_name("value")
        if value is not None and value.type in FUNCTION_VALUES:
            return "method", node.child_by_field_name("name")
    return None


def _tokens(node: Node, nested: set[int], name_id: int | None, out: list[str]) -> None:
    if node.type == "comment":
        return
    if node.id in nested:
        info = _def_info(node)
        nm = info[1] if info else None
        out.append(
            f"<def {nm.text.decode(errors='replace') if nm is not None and nm.text else '?'}>"
        )
        return
    if node.child_count == 0:
        if node.id == name_id:
            out.append("<name>")
        else:
            t = node.text.decode("utf-8", errors="replace") if node.text else ""
            if t and t not in SKIP_TOKENS:
                out.append(t)
        return
    for child in node.children:
        _tokens(child, nested, name_id, out)


def ts_outline(source: str, path: str) -> Outline:
    try:
        tree = _parser(grammar_for(path)).parse(source.encode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        return Outline({}, "", ok=False, error=str(exc))
    root = tree.root_node
    found: list[
        tuple[Node, str, Node | None, str, str | None]
    ] = []  # node, kind, name, qual, parent

    def walk(node: Node, scope: str, in_class: bool) -> None:
        for child in node.named_children:
            info = _def_info(child)
            if info and info[1] is not None:
                kind, name = info
                if kind == "function" and in_class and child.type == "method_definition":
                    kind = "method"
                nm = name.text.decode(errors="replace").lstrip("#") if name.text else "?"
                qual = f"{scope}.{nm}" if scope else nm
                found.append((child, kind, name, qual, scope or None))
                walk(child, qual, kind == "class")
            else:
                walk(child, scope, in_class and child.type == "class_body")

    walk(root, "", False)
    def_ids = {n.id for n, *_ in found}
    defs: dict[str, Def] = {}
    for node, kind, name, qual, parent in found:
        nested = {
            d.id
            for d, *_ in found
            if d.id != node.id and d.start_byte >= node.start_byte and d.end_byte <= node.end_byte
        }
        toks: list[str] = []
        _tokens(node, nested, None, toks)
        shape: list[str] = []
        _tokens(node, nested, name.id if name is not None else None, shape)
        value = node.child_by_field_name("value")
        body = node.child_by_field_name("body") or (
            value.child_by_field_name("body") if value is not None else None
        )
        head_end = body.start_byte if body is not None else node.end_byte
        signature = " ".join(
            node.text[: head_end - node.start_byte].decode("utf-8", errors="replace").split()
        )
        # A declarator's range starts at its name; include `export const` on its line.
        start = node.start_point[0] + 1
        if node.type == "variable_declarator" and node.parent is not None:
            stmt = (
                node.parent.parent
                if node.parent.parent is not None and node.parent.parent.type == "export_statement"
                else node.parent
            )
            start = stmt.start_point[0] + 1
        elif node.parent is not None and node.parent.type == "export_statement":
            start = node.parent.start_point[0] + 1
        defs.setdefault(
            qual,
            Def(
                qualname=qual,
                name=qual.rsplit(".", 1)[-1],
                kind=kind,
                parent=parent,
                start=start,
                end=node.end_point[0] + 1,
                signature=signature[:300],
                own=_hash(*toks),
                shape=_hash(kind, *shape),
            ),
        )
    module_tokens: list[str] = []
    top = {n.id for n, _, _, _, parent in found if parent is None}
    _tokens(root, top & def_ids, None, module_tokens)
    return Outline(
        defs,
        _hash(*module_tokens),
        ok=not root.has_error,
        error="syntax error" if root.has_error else None,
    )
