"""CODEOWNERS rules and git authorship for a file."""

from __future__ import annotations

import re
from dataclasses import dataclass

CODEOWNERS_PATHS = (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")


@dataclass(frozen=True)
class Rule:
    pattern: str
    owners: tuple[str, ...]
    line: int
    regex: re.Pattern[str]


def _translate(pattern: str) -> re.Pattern[str]:
    """A CODEOWNERS (gitignore-style) pattern as a regex over repository paths."""
    p = pattern
    anchored = p.startswith("/") or "/" in p.rstrip("/")
    p = p.strip("/")
    out, i = [], 0
    while i < len(p):
        c = p[i]
        if p.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif p.startswith("**", i):
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    prefix = "^" if anchored else "^(?:.*/)?"
    # A pattern naming a directory covers everything inside it.
    return re.compile(prefix + "".join(out) + "(?:/.*)?$")


def parse_codeowners(text: str) -> list[Rule]:
    rules = []
    for n, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        line = re.split(r"\s+#", line, maxsplit=1)[0]
        parts = line.split()
        pattern, owners = parts[0], tuple(parts[1:])
        try:
            rules.append(Rule(pattern, owners, n, _translate(pattern)))
        except re.error:
            continue
    return rules


def owners_for(rules: list[Rule], path: str) -> Rule | None:
    """The last matching rule wins, as on GitHub."""
    match = None
    for rule in rules:
        if rule.regex.match(path):
            match = rule
    return match
