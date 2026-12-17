"""Test setup: isolated data dir, local repos allowed, inline jobs.

Uses SQLite by default; set AFTERMATH_TEST_DATABASE_URL to run against PostgreSQL.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="aftermath-test-"))
os.environ["AFTERMATH_DATA_DIR"] = str(_TMP / "data")
os.environ["AFTERMATH_ALLOW_LOCAL_REPOS"] = "true"
os.environ["AFTERMATH_JOB_BACKEND"] = "inline"
os.environ["AFTERMATH_RATE_LIMIT_PER_MINUTE"] = "0"  # test_auth turns limits on itself
os.environ["AFTERMATH_MAX_INVESTIGATIONS_PER_DAY"] = "0"
os.environ["AFTERMATH_DATABASE_URL"] = os.environ.get(
    "AFTERMATH_TEST_DATABASE_URL", f"sqlite:///{_TMP / 'test.db'}"
)

from fastapi.testclient import TestClient  # noqa: E402

from aftermath.config import get_settings  # noqa: E402
from aftermath.db import session as db_session  # noqa: E402
from aftermath.db.models import Base  # noqa: E402

get_settings.cache_clear()


@pytest.fixture()
def db_engine():
    engine = db_session.configure(get_settings().database_url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    from aftermath import access

    access.forget()  # sign-ins cached from an earlier test's database
    access.ensure_owner()
    yield engine
    Base.metadata.drop_all(engine)


@pytest.fixture()
def client(db_engine):
    from aftermath.api.main import app

    with TestClient(app) as c:
        yield c


def _git(cwd: Path, *args: str) -> None:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Ada Dev",
        "GIT_AUTHOR_EMAIL": "ada@example.com",
        "GIT_COMMITTER_NAME": "Ada Dev",
        "GIT_COMMITTER_EMAIL": "ada@example.com",
    }
    subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True)


def write(root: Path, rel: str, content: str | bytes) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        p.write_bytes(content)
    else:
        p.write_text(content)


@pytest.fixture()
def sample_repo(tmp_path: Path) -> Path:
    """A small Python project with files that must be excluded."""
    root = tmp_path / "shop-api"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    write(root, "app/__init__.py", "")
    write(root, "app/main.py", "from app.models import User\n\n\ndef run():\n    return User()\n")
    write(root, "app/models.py", "class User:\n    name = 'x'\n")
    write(
        root,
        "tests/test_models.py",
        "from app.models import User\n\ndef test_user():\n    assert User()\n",
    )
    write(root, "README.md", "# Shop API\n")
    write(root, "scripts/deploy", "#!/usr/bin/env bash\necho deploy\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "Initial commit")

    write(root, ".env", "SECRET_KEY=do-not-read\n")
    write(root, ".env.example", "SECRET_KEY=\n")
    write(root, "config/server.pem", "-----BEGIN PRIVATE KEY-----\n")
    write(root, "node_modules/left-pad/index.js", "module.exports = 1\n")
    write(root, "static/logo.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00binary")
    write(root, "static/app.min.js", "var a=1;\n")
    write(root, "data/huge.csv", "x\n" * 600_000)
    (root / "link.py").symlink_to("app/main.py")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "Add config and assets")
    return root


def record_benchmark(name: str, data: dict) -> None:
    """Add a benchmark result to the file named by AFTERMATH_BENCHMARK_OUT (if set)."""
    out = os.environ.get("AFTERMATH_BENCHMARK_OUT")
    if not out:
        return
    import json

    path = Path(out)
    results = json.loads(path.read_text()) if path.exists() else {}
    results[name] = data
    path.write_text(json.dumps(results, indent=2, sort_keys=True))
