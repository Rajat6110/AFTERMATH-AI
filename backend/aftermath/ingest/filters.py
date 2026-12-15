"""Decide which files are indexed and which are excluded (and why).

Excluded files are still recorded with their reason so nothing is silently dropped, but
their contents are never read into the index or served by the API.
"""

from __future__ import annotations

import fnmatch
from pathlib import PurePosixPath

# Sensitive files: never read, never served.
SECRET_PATTERNS = [
    ".env",
    ".env.*",
    "*.env",
    ".envrc",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.keystore",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    "*.ppk",
    ".npmrc",
    ".pypirc",
    ".netrc",
    ".git-credentials",
    "credentials.json",
    "secrets.*",
    "*.secret",
    "*.secrets",
    "service-account*.json",
    "*.tfvars",
    "*.tfstate",
    "*.tfstate.*",
    ".htpasswd",
    "*.kdbx",
]
SECRET_EXEMPT = [".env.example", ".env.sample", ".env.template", "*.env.example"]

# Third-party or generated code that would drown out the repository's own structure.
VENDOR_DIRS = {
    "node_modules",
    "vendor",
    "third_party",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    "dist",
    "build",
    ".next",
    ".nuxt",
    "out",
    "target",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "site-packages",
    "bower_components",
    ".gradle",
    ".idea",
    ".vscode",
    "coverage",
    ".terraform",
}
GENERATED_PATTERNS = [
    "*.min.js",
    "*.min.css",
    "*.map",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Pipfile.lock",
    "uv.lock",
    "Cargo.lock",
    "composer.lock",
    "go.sum",
    "*.pb.go",
    "*_pb2.py",
    "*_pb2_grpc.py",
]


def _match(name: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(name, p) for p in patterns)


def is_secret_path(path: str) -> bool:
    name = PurePosixPath(path).name
    if _match(name, SECRET_EXEMPT):
        return False
    return _match(name, SECRET_PATTERNS)


def exclusion_reason(path: str, size: int, max_bytes: int) -> str | None:
    """Reason a path is excluded based on its name and size (content checked separately)."""
    p = PurePosixPath(path)
    if is_secret_path(path):
        return "secret"
    if any(part in VENDOR_DIRS for part in p.parts[:-1]):
        return "vendored"
    if _match(p.name, GENERATED_PATTERNS):
        return "generated"
    if size > max_bytes:
        return "too_large"
    return None


def looks_binary(head: bytes) -> bool:
    return b"\x00" in head[:8192]
