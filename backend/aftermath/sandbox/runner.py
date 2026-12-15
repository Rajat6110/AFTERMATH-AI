"""Run an approved generated test in Docker, on both sides of the change.

Nothing runs without a person's approval: the runner itself refuses any test whose status is
not ``approved``, whatever called it.

Per run:
1. Export the repository at the base and head side into two scratch folders (``git archive``;
   for a pasted diff the head side is the base with the diff applied). Secret-looking files are
   deleted from both before anything else sees them.
2. Build (once per repository revision) an image with the project's dependencies installed.
   This is the only step with network access, and it runs inside a Docker build.
3. Run pytest on the generated test file in each folder with no network, a read-only root
   filesystem and workspace, CPU, memory and process limits, a non-root user and a timeout.
"""

from __future__ import annotations

import hashlib
import io
import logging
import os
import shutil
import subprocess
import tarfile
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aftermath.agents.view import ChangeView, clean_path
from aftermath.config import Settings, get_settings
from aftermath.db import audit
from aftermath.db.models import ChangeAnalysis, Revision, TestRecommendation
from aftermath.db.session import session_scope
from aftermath.ingest import git
from aftermath.ingest.filters import is_secret_path
from aftermath.ingest.scanner import ensure_clone
from aftermath.telemetry import span

log = logging.getLogger(__name__)

MAX_LOG = 60_000
DEPS_DOCKERFILE = """\
FROM {image}
RUN useradd --create-home --uid 1000 runner || true
{cert}COPY . /tmp/deps-src
WORKDIR /tmp/deps-src
# Dependencies only: the code under test is mounted read-only at run time.
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN pip install pytest \\
 && (if [ -f pyproject.toml ] || [ -f setup.py ]; then pip install . || true; fi) \\
 && (for g in tests test; do pip install --group "$g" 2>/dev/null && break; done; true) \\
 && (for f in requirements.txt requirements-test.txt \\
              requirements/tests.txt requirements/test.txt; do \\
       [ -f "$f" ] && pip install -r "$f" || true; done) \\
 && rm -rf /tmp/deps-src
WORKDIR /work
"""


class SandboxError(Exception):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def docker_available() -> bool:
    try:
        return (
            subprocess.run(
                ["docker", "info", "--format", "{{.ServerVersion}}"],
                capture_output=True,
                timeout=10,
                check=False,
            ).returncode
            == 0
        )
    except (OSError, subprocess.TimeoutExpired):
        return False


def _safe_extract(data: bytes, dest: Path) -> None:
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(dest, filter="data")  # refuses absolute paths and links out of dest


def _drop_secrets(root: Path) -> int:
    removed = 0
    for path in list(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if (path.is_file() or path.is_symlink()) and is_secret_path(rel):
            path.unlink()
            removed += 1
    return removed


def materialize(view: ChangeView, side: str, dest: Path) -> None:
    """Write the repository as it is on ``side`` into ``dest``."""
    sha = view.head_sha if side == "head" and view.head_sha else view.base_sha
    proc = subprocess.run(
        ["git", *git.SAFE_CONFIG, "archive", "--format=tar", sha],
        cwd=view.repo_dir,
        capture_output=True,
        timeout=300,
        check=False,
    )
    if proc.returncode != 0:
        raise SandboxError(f"Cannot export revision {sha[:10]} of the repository.")
    dest.mkdir(parents=True, exist_ok=True)
    _safe_extract(proc.stdout, dest)
    if side == "head" and not view.head_sha:
        # Pasted diff: apply it on top of the base export.
        for key, fd in view.diffs.items():
            if fd.old_path and fd.old_path != fd.new_path:
                (dest / fd.old_path).unlink(missing_ok=True)
            if fd.new_path and key == fd.new_path:
                text = view.read(fd.new_path, "head")
                if text is None:
                    raise SandboxError(f"The diff does not apply cleanly to {fd.new_path}.")
                target = dest / clean_path(fd.new_path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text)
    _drop_secrets(dest)


def _deps_image(settings: Settings, repo_id: int, base: Path, sha: str, logs: list[str]) -> str:
    manifest = b""
    for name in ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt"):
        p = base / name
        if p.is_file():
            manifest += p.read_bytes()
    digest = hashlib.sha256(
        manifest + settings.sandbox_image.encode() + DEPS_DOCKERFILE.encode()
    ).hexdigest()[:12]
    tag = f"aftermath-sandbox:r{repo_id}-{digest}"
    exists = subprocess.run(["docker", "image", "inspect", tag], capture_output=True, check=False)
    if exists.returncode == 0:
        logs.append(f"Reusing dependency image {tag}.")
        return tag
    logs.append(f"Building dependency image {tag} (revision {sha[:10]})…")
    cert = ""
    if settings.sandbox_pip_cert:
        shutil.copyfile(settings.sandbox_pip_cert, base / ".aftermath-ca.crt")
        cert = (
            "COPY .aftermath-ca.crt /etc/ssl/certs/aftermath-ca.crt\n"
            "ENV PIP_CERT=/etc/ssl/certs/aftermath-ca.crt\n"
        )
    (base / ".aftermath.Dockerfile").write_text(
        DEPS_DOCKERFILE.format(image=settings.sandbox_image, cert=cert)
    )
    proc = subprocess.run(
        ["docker", "build", "-q", "-t", tag, "-f", str(base / ".aftermath.Dockerfile"), str(base)],
        capture_output=True,
        text=True,
        timeout=1200,
        check=False,
    )
    (base / ".aftermath.Dockerfile").unlink(missing_ok=True)
    (base / ".aftermath-ca.crt").unlink(missing_ok=True)
    if proc.returncode != 0:
        logs.append(proc.stderr[-4000:])
        raise SandboxError("Installing the project's dependencies failed; see the log.")
    return tag


def _run_side(
    settings: Settings, image: str, workdir: Path, test_path: str, name: str
) -> dict[str, Any]:
    out = Path(tempfile.mkdtemp(prefix="aftermath-out-"))
    out.chmod(0o777)
    cmd = [
        "docker", "run", "--rm", "--name", name,
        "--network", "none",
        "--read-only",
        "--tmpfs", "/tmp:rw,exec,size=256m",
        "--user", "1000:1000",
        "--cpus", settings.sandbox_cpus,
        "--memory", settings.sandbox_memory,
        "--pids-limit", "256",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "-e", "PYTHONDONTWRITEBYTECODE=1",
        "-e", "PYTHONPATH=/work/src:/work",
        "-e", "HOME=/tmp",
        "-v", f"{workdir}:/work:ro",
        "-v", f"{out}:/out:rw",
        "-w", "/work",
        image,
        "python", "-m", "pytest", "-q", "-p", "no:cacheprovider",
        "-o", "addopts=", "--rootdir=/work", "--junitxml=/out/report.xml",
        test_path,
    ]  # fmt: skip
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=settings.sandbox_timeout_seconds,
            check=False,
        )
        output, code, timed_out = proc.stdout + proc.stderr, proc.returncode, False
    except subprocess.TimeoutExpired as exc:
        subprocess.run(["docker", "kill", name], capture_output=True, check=False)
        output = (
            (exc.stdout or b"").decode(errors="replace")
            if isinstance(exc.stdout, bytes)
            else (exc.stdout or "")
        )
        code, timed_out = -1, True
    result = {
        "exit_code": code,
        "timed_out": timed_out,
        "duration_ms": int((time.monotonic() - t0) * 1000),
        "tests": 0,
        "failures": 0,
        "errors": 0,
        "skipped": 0,
        "output": output[-8000:],
    }
    report = out / "report.xml"
    if report.is_file():
        try:
            root = ET.parse(report).getroot()
            suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
            for suite in suites:
                for k in ("tests", "failures", "errors", "skipped"):
                    result[k] += int(suite.get(k, 0))
        except ET.ParseError:
            pass
    shutil.rmtree(out, ignore_errors=True)
    # pytest exit codes: 0 passed, 1 tests failed, 2+ interrupted, usage or collection errors.
    result["outcome"] = (
        "timeout" if timed_out else "passed" if code == 0 else "failed" if code == 1 else "error"
    )
    return result


VERDICTS = {
    ("passed", "failed"): ("catches", "Catches the change: passes before it, fails after it."),
    ("passed", "passed"): ("guards", "Guards behaviour: passes before and after the change."),
    ("failed", "passed"): ("new", "Passes only after the change: it tests the new behaviour."),
    ("failed", "failed"): ("broken", "Fails on both sides: the test itself is probably wrong."),
}


def run_test(test_id: int, settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    with session_scope() as s:
        t = s.get(TestRecommendation, test_id)
        if t is None or t.kind != "generated" or t.status != "approved" or not t.code:
            log.warning("refusing to run test %s: not an approved generated test", test_id)
            return
        t.status, t.started_at, t.results, t.log = "running", _now(), {}, None
        a = s.get(ChangeAnalysis, t.analysis_id)
        rev = s.get(Revision, a.revision_id) if a.revision_id else None
        base_sha = a.base_sha or (rev.commit_sha if rev else None)
        view = ChangeView(
            ensure_clone(settings, a.repository_id), base_sha or "", a.head_sha, a.diff_text
        )
        code, test_path, repo_id = t.code, clean_path(t.test_path), a.repository_id

    logs: list[str] = []
    results: dict[str, Any] = {}
    status = "errored"
    scratch = Path(tempfile.mkdtemp(prefix="aftermath-sandbox-"))
    try:
        if settings.sandbox != "docker":
            raise SandboxError("The sandbox is disabled on this server (AFTERMATH_SANDBOX).")
        if not base_sha:
            raise SandboxError("The analysis has no base revision to run against.")
        if not docker_available():
            raise SandboxError("Docker is not available to the Aftermath worker.")
        dirs = {side: scratch / side for side in ("base", "head")}
        for side, d in dirs.items():
            materialize(view, side, d)
        image = _deps_image(settings, repo_id, dirs["base"], base_sha, logs)
        for side, d in dirs.items():
            target = d / test_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(code)
            for p in (scratch, *d.rglob("*")):
                if p.is_dir():
                    os.chmod(p, 0o755)
            logs.append(f"$ pytest {test_path}  # {side} side")
            with span("sandbox.run", test_id=test_id, side=side):
                res = _run_side(settings, image, d, test_path, f"aftermath-test-{test_id}-{side}")
            results[side] = res
            logs.append(res["output"])
        outcome = (results["base"]["outcome"], results["head"]["outcome"])
        verdict = VERDICTS.get(outcome)
        if verdict:
            results["verdict"], results["verdict_text"] = verdict
            status = "passed" if outcome[1] == "passed" else "failed"
        else:
            results["verdict"] = "error"
            results["verdict_text"] = (
                "The test could not run on one side (collection error or timeout); see the log."
            )
    except (SandboxError, OSError, subprocess.SubprocessError) as exc:
        logs.append(f"Sandbox error: {exc}")
        results["verdict"], results["verdict_text"] = "error", str(exc)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    with session_scope() as s:
        t = s.get(TestRecommendation, test_id)
        if t is None:
            return
        t.status, t.results, t.finished_at = status, results, _now()
        t.log = "\n".join(logs)[-MAX_LOG:]
        audit.record(
            s,
            "test.run.completed",
            t.test_path,
            test_id=test_id,
            status=status,
            verdict=results.get("verdict"),
        )
