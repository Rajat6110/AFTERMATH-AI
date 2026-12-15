import pytest

from aftermath.ingest.filters import exclusion_reason, is_secret_path, looks_binary
from aftermath.ingest.languages import detect_language
from aftermath.ingest.urls import InvalidRepoUrl, parse_repo_url

HOSTS = ["github.com"]


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("https://github.com/pallets/flask", "https://github.com/pallets/flask.git"),
        ("https://github.com/pallets/flask.git", "https://github.com/pallets/flask.git"),
        ("https://github.com/pallets/flask/tree/main/src", "https://github.com/pallets/flask.git"),
        ("pallets/flask", "https://github.com/pallets/flask.git"),
    ],
)
def test_parse_valid_urls(raw, expected):
    ref = parse_repo_url(raw, HOSTS, allow_local=False)
    assert ref.url == expected
    assert (ref.provider, ref.owner, ref.name) == ("github", "pallets", "flask")


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "http://github.com/a/b",  # not https
        "https://evil.internal/a/b",  # host not allowed
        "https://user:pw@github.com/a/b",  # credentials in URL
        "https://github.com:8443/a/b",  # custom port
        "https://github.com/only-owner",
        "git@github.com:a/b.git",
        "file:///etc",  # local disabled
    ],
)
def test_parse_rejects(raw):
    with pytest.raises(InvalidRepoUrl):
        parse_repo_url(raw, HOSTS, allow_local=False)


def test_local_repo_requires_git_dir(tmp_path):
    with pytest.raises(InvalidRepoUrl):
        parse_repo_url(f"file://{tmp_path}", HOSTS, allow_local=True)
    (tmp_path / ".git").mkdir()
    ref = parse_repo_url(f"file://{tmp_path}", HOSTS, allow_local=True)
    assert ref.provider == "local"


@pytest.mark.parametrize(
    "path,lang",
    [
        ("a/b.py", "Python"),
        ("x.tsx", "TypeScript"),
        ("Dockerfile", "Dockerfile"),
        ("Dockerfile.prod", "Dockerfile"),
        ("Makefile", "Makefile"),
        ("unknown.zzz", None),
    ],
)
def test_detect_language(path, lang):
    assert detect_language(path) == lang


def test_detect_language_shebang():
    assert detect_language("bin/run", "#!/usr/bin/env python3") == "Python"
    assert detect_language("bin/run", "#!/bin/bash") == "Shell"


@pytest.mark.parametrize(
    "path,reason",
    [
        (".env", "secret"),
        ("deploy/.env.production", "secret"),
        ("certs/server.pem", "secret"),
        ("home/.ssh/id_rsa", "secret"),
        ("infra/prod.tfvars", "secret"),
        ("node_modules/x/index.js", "vendored"),
        ("pkg/__pycache__/m.pyc", "vendored"),
        ("web/app.min.js", "generated"),
        ("package-lock.json", "generated"),
        ("src/app.py", None),
        (".env.example", None),
    ],
)
def test_exclusion_reason(path, reason):
    assert exclusion_reason(path, 10, 1_000_000) == reason


def test_size_limit_and_binary():
    assert exclusion_reason("big.py", 2_000_000, 1_000_000) == "too_large"
    assert looks_binary(b"abc\x00def")
    assert not looks_binary(b"print('hi')\n")
    assert is_secret_path("config/credentials.json")
