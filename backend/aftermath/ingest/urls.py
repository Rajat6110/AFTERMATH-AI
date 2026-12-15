"""Validate and normalise repository URLs.

Only HTTPS URLs on an allow-listed host are accepted (prevents the server being used to
reach internal hosts). ``file://`` URLs are accepted only when local repos are enabled.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

_SHORTHAND = re.compile(r"^(?P<owner>[A-Za-z0-9_.-]+)/(?P<name>[A-Za-z0-9_.-]+)$")
_SEGMENT = re.compile(r"^[A-Za-z0-9_.-]+$")


class InvalidRepoUrl(ValueError):
    pass


@dataclass(frozen=True)
class RepoRef:
    provider: str  # github | git | local
    owner: str
    name: str
    url: str  # canonical clone URL


def parse_repo_url(raw: str, allowed_hosts: list[str], allow_local: bool) -> RepoRef:
    value = raw.strip()
    if not value:
        raise InvalidRepoUrl("Repository URL is required.")

    m = _SHORTHAND.match(value)
    if m and "github.com" in allowed_hosts:
        value = f"https://github.com/{m['owner']}/{m['name']}"

    parsed = urlparse(value)

    if parsed.scheme == "file":
        if not allow_local:
            raise InvalidRepoUrl("Local repositories are disabled on this server.")
        path = Path(parsed.path).resolve()
        if not (path / ".git").exists() and not (path / "HEAD").exists():
            raise InvalidRepoUrl(f"No git repository found at {path}.")
        name = path.name.removesuffix(".git")
        return RepoRef("local", "local", name, f"file://{path}")

    if parsed.scheme != "https":
        raise InvalidRepoUrl("Only https:// repository URLs are supported.")
    if parsed.username or parsed.password:
        raise InvalidRepoUrl("Do not put credentials in the URL; configure a token instead.")

    host = (parsed.hostname or "").lower()
    if host not in [h.lower() for h in allowed_hosts]:
        raise InvalidRepoUrl(f"Host '{host}' is not allowed. Allowed: {', '.join(allowed_hosts)}.")
    if parsed.port not in (None, 443):
        raise InvalidRepoUrl("Custom ports are not allowed.")

    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        raise InvalidRepoUrl("URL must look like https://host/owner/repository.")
    owner, name = parts[0], parts[1].removesuffix(".git")
    if not (_SEGMENT.match(owner) and _SEGMENT.match(name)) or name in {".", ".."}:
        raise InvalidRepoUrl("Invalid owner or repository name.")

    provider = "github" if host == "github.com" else "git"
    return RepoRef(provider, owner, name, f"https://{host}/{owner}/{name}.git")
