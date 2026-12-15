"""End-to-end Phase 1 flow through the HTTP API with a real git repository."""

from aftermath.jobs.queue import wait_for_inline_jobs


def connect(client, repo_path):
    resp = client.post("/api/repos", json={"url": f"file://{repo_path}"})
    assert resp.status_code == 201, resp.text
    wait_for_inline_jobs()
    return resp.json()


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "nominal" and body["database"] is True


def test_connect_scan_and_stats(client, sample_repo):
    created = connect(client, sample_repo)
    repo_id = created["repository"]["id"]

    run = client.get(f"/api/runs/{created['run']['id']}").json()
    assert run["status"] == "done", run
    assert run["progress"] == 100

    repo = client.get(f"/api/repos/{repo_id}").json()
    assert repo["status"] == "ready"
    assert repo["full_name"] == "local/shop-api"
    assert repo["default_branch"] == "main"
    assert repo["latest_revision"]["message"] == "Add config and assets"

    stats = repo["stats"]
    assert stats["primary_language"] == "Python"
    # app/{__init__,main,models}.py, tests/test_models.py, README.md, scripts/deploy, .env.example
    assert stats["file_count"] == 7
    assert stats["excluded_by_reason"] == {
        "secret": 2,
        "vendored": 1,
        "binary": 1,
        "generated": 1,
        "too_large": 1,
        "symlink": 1,
    }
    assert stats["contributors"][0] == {"name": "Ada Dev", "commits": 2}


def test_tree_marks_excluded_files(client, sample_repo):
    repo_id = connect(client, sample_repo)["repository"]["id"]
    files = {f["path"]: f for f in client.get(f"/api/repos/{repo_id}/tree").json()["files"]}
    assert files[".env"]["excluded_reason"] == "secret"
    assert files["config/server.pem"]["excluded_reason"] == "secret"
    assert files["node_modules/left-pad/index.js"]["excluded_reason"] == "vendored"
    assert files["static/logo.png"]["excluded_reason"] == "binary"
    assert files["app/main.py"]["language"] == "Python"
    assert files["app/main.py"]["loc"] == 5
    assert files["scripts/deploy"]["language"] == "Shell"
    assert files[".env.example"]["excluded_reason"] is None


def test_file_content_never_serves_secrets(client, sample_repo):
    repo_id = connect(client, sample_repo)["repository"]["id"]
    ok = client.get(f"/api/repos/{repo_id}/file", params={"path": "app/models.py"})
    assert ok.status_code == 200 and "class User" in ok.json()["content"]
    secret = client.get(f"/api/repos/{repo_id}/file", params={"path": ".env"})
    assert secret.status_code == 403
    assert "do-not-read" not in secret.text
    assert client.get(f"/api/repos/{repo_id}/file", params={"path": "nope.py"}).status_code == 404


def test_commits_duplicates_rescan_and_audit(client, sample_repo):
    created = connect(client, sample_repo)
    repo_id = created["repository"]["id"]

    commits = client.get(f"/api/repos/{repo_id}/commits").json()
    assert [c["subject"] for c in commits] == ["Add config and assets", "Initial commit"]

    dup = client.post("/api/repos", json={"url": f"file://{sample_repo}"})
    assert dup.status_code == 409

    run = client.post(f"/api/repos/{repo_id}/scan").json()
    wait_for_inline_jobs()
    assert client.get(f"/api/runs/{run['id']}").json()["status"] == "done"
    assert len(client.get(f"/api/repos/{repo_id}/runs").json()) == 2

    actions = [e["action"] for e in client.get("/api/audit").json()]
    assert actions.count("repo.scan.completed") == 2
    assert "repo.connected" in actions

    overview = client.get("/api/overview").json()
    assert overview["repositories"] == 1 and overview["files_indexed"] == 7


def test_sse_stream_ends_with_final_state(client, sample_repo):
    created = connect(client, sample_repo)
    with client.stream("GET", f"/api/runs/{created['run']['id']}/events") as resp:
        body = "".join(resp.iter_text())
    assert "event: progress" in body and "event: end" in body
    assert '"status": "done"' in body


def test_invalid_url_and_failed_clone(client, tmp_path):
    bad = client.post("/api/repos", json={"url": "https://evil.example/a/b"})
    assert bad.status_code == 422

    empty = tmp_path / "empty"
    (empty / ".git").mkdir(parents=True)  # passes validation but git cannot clone it
    created = client.post("/api/repos", json={"url": f"file://{empty}"}).json()
    wait_for_inline_jobs()
    run = client.get(f"/api/runs/{created['run']['id']}").json()
    assert run["status"] == "failed" and run["error"]
    assert client.get(f"/api/repos/{created['repository']['id']}").json()["status"] == "failed"


def test_delete_repo(client, sample_repo):
    repo_id = connect(client, sample_repo)["repository"]["id"]
    assert client.delete(f"/api/repos/{repo_id}").status_code == 204
    assert client.get(f"/api/repos/{repo_id}").status_code == 404
    assert client.get("/api/repos").json() == []
