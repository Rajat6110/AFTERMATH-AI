# 1. Python's own parser for Python, tree-sitter for JavaScript and TypeScript

**Status:** accepted (Phase 2, extended in Phase 5)

## Context
The dependency graph has to be exact enough that a reviewer trusts every edge. Each edge links
to the line that created it.

## Decision
Python files are parsed with the standard `ast` module. JavaScript and TypeScript use
tree-sitter grammars, with our own module resolver (tsconfig `paths`, `baseUrl`, workspace
packages, `.js` specifiers naming `.ts` files). Both feed one graph and one blast cone.

## Consequences
- `ast` is exact for the running Python version and needs no extra dependency.
- tree-sitter tolerates syntax errors, so a file with syntax newer than the grammar is
  *partly parsed* instead of failing. That state is shown to users.
- Adding a language means a parser, an outline for change classification and a resolver.
