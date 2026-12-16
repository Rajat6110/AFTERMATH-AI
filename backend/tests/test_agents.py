"""Phase 4: the investigation pipeline, grounding, budget, API and sandbox gate.

Claude is replaced by a scripted backend that answers like the real API (tool_use turns, then a
JSON answer), so these tests are deterministic and free. The real API is exercised separately.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from aftermath.agents import pipeline
from aftermath.agents.providers import ANTHROPIC_BETAS, BY_ID, AnthropicBackend
from aftermath.agents.schemas import AssessmentOut, FindingOut, strict_schema
from aftermath.agents.tools import check_ref
from aftermath.agents.view import ChangeView, ViewError
from aftermath.config import get_settings
from aftermath.db.models import Investigation, TestRecommendation
from aftermath.db.session import session_scope
from aftermath.jobs.queue import wait_for_inline_jobs
from aftermath.sandbox import runner
from tests.test_impact import _analyse, _apply, _working_diff, shop  # noqa: F401 (fixture)

MONEY = "src/shop/utils/money.py"
BILLING = "src/shop/services/billing.py"
FMT_TEST = (
    "from shop.utils.money import fmt\n\n\n"
    'def test_fmt_two_decimals():\n    assert fmt(3) == "3.00"\n'
)


def ref(path: str, line: int, quote: str, side: str = "head") -> dict[str, Any]:
    return {"path": path, "line": line, "side": side, "quote": quote}


GOOD = {
    "path": BILLING,
    "line": 8,
    "severity": "medium",
    "title": "charge() now formats amounts with three decimals",
    "explanation": "charge() returns m.fmt(...), and fmt now uses three decimals.",
    "evidence": [
        ref(MONEY, 2, 'return f"{value:.3f}"'),
        ref(BILLING, 8, "amount = m.fmt(order.total())"),
    ],
}
INVENTED = {
    "path": "src/shop/api.py",
    "line": 3,
    "severity": "high",
    "title": "Handler.render crashes",
    "explanation": "A made-up claim.",
    "evidence": [ref("src/shop/api.py", 3, "def render(self):")],
}


def usage(i=1000, o=200, r=0, w=0):
    return SimpleNamespace(
        input_tokens=i, output_tokens=o, cache_read_input_tokens=r, cache_creation_input_tokens=w
    )


def final(obj: dict) -> Any:
    return SimpleNamespace(
        content=[
            {"type": "thinking", "thinking": "Wrapping up.", "signature": "s"},
            {"type": "text", "text": json.dumps(obj)},
        ],
        stop_reason="end_turn",
        usage=usage(),
        model="claude-opus-5-5",
    )


def tool(name: str, args: dict, n: int = 1) -> Any:
    return SimpleNamespace(
        content=[{"type": "tool_use", "id": f"tu_{name}_{n}", "name": name, "input": args}],
        stop_reason="tool_use",
        usage=usage(),
        model="claude-opus-5-5",
    )


class Scripted:
    """Answers per agent, recognised from its system prompt. Records every request."""

    def __init__(self, **overrides: Any):
        self.requests: list[dict[str, Any]] = []
        self.overrides = overrides

    @staticmethod
    def agent(req: dict) -> str:
        text = req["system"]
        for key, name in (
            ("architecture brief", "repository_analysis"),
            ("check the links", "dependency_mapping"),
            ("explain what this change does", "impact_assessment"),
            ("pytest tests that pin down", "test_generation"),
            ("review the draft findings", "review"),
        ):
            if key in text:
                return name
        raise AssertionError("unknown agent")

    def complete(self, req: dict) -> Any:
        # Snapshot the history: the runner keeps appending to the same list, while the real
        # SDK serialises each request when it is sent.
        req = {**req, "messages": list(req["messages"])}
        self.requests.append(req)
        name = self.agent(req)
        turns = sum(1 for m in req["messages"] if m["role"] == "assistant")
        if name in self.overrides:
            return self.overrides[name](req, turns)
        if name == "repository_analysis":
            if turns == 0:
                return tool("get_module", {"path": MONEY})
            return final({"summary": "A small shop.", "key_modules": [], "conventions": ["pytest"]})
        if name == "dependency_mapping":
            return final(
                {
                    "verdicts": [
                        {
                            "path": BILLING,
                            "verdict": "confirmed",
                            "reason": "calls fmt",
                            "evidence": [ref(BILLING, 8, "amount = m.fmt(order.total())", "base")],
                        }
                    ]
                }
            )
        if name == "impact_assessment":
            if turns == 0:
                return tool(
                    "read_lines", {"path": BILLING, "start_line": 1, "end_line": 20, "side": "head"}
                )
            return final(
                {
                    "summary_points": ["fmt changed"],
                    "findings": [GOOD, INVENTED],
                    "open_questions": [],
                }
            )
        if name == "test_generation":
            return final(
                {
                    "tests": [
                        {
                            "file_name": "test_fmt.py",
                            "code": FMT_TEST,
                            "rationale": "Pins two decimals.",
                            "evidence": [ref(MONEY, 2, 'return f"{value:.3f}"')],
                        }
                    ]
                }
            )
        if name == "review":
            return final(
                {
                    "headline": "Amounts now show three decimals.",
                    "summary_points": ["charge() output changes."],
                    "findings": [GOOD, {**INVENTED, "title": "Still invented"}],
                    "open_questions": ["Is three decimals intended?"],
                    "confidence": "high",
                    "confidence_reason": "One direct caller, verified.",
                }
            )
        raise AssertionError(name)


@pytest.fixture()
def fake(monkeypatch):
    backend = Scripted()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(pipeline, "make_backend", lambda provider, settings: backend)
    return backend


def _fmt_analysis(client, shop):  # noqa: F811
    rid, repo = shop
    _apply(repo, [{"path": MONEY, "find": ".2f", "replace": ".3f"}])
    return rid, _analyse(client, rid, {"kind": "diff", "diff": _working_diff(repo), "title": "fmt"})


def _investigate(client, analysis_id: int) -> dict:
    r = client.post(f"/api/analyses/{analysis_id}/investigations")
    assert r.status_code == 202, r.text
    wait_for_inline_jobs()
    return client.get(f"/api/investigations/{r.json()['id']}").json()


# ── units ─────────────────────────────────────────────────────────────────────────────────


def test_strict_schema_is_closed_and_required():
    schema = strict_schema(AssessmentOut)
    finding = schema["properties"]["findings"]["items"]
    assert schema["additionalProperties"] is False and "$defs" not in json.dumps(schema)
    assert set(finding["required"]) == set(FindingOut.model_fields)
    assert finding["properties"]["evidence"]["items"]["additionalProperties"] is False


def test_view_and_evidence_checks(shop):  # noqa: F811
    rid, repo = shop
    _apply(repo, [{"path": MONEY, "find": ".2f", "replace": ".3f"}])
    from aftermath.ingest import git

    base = git.rev_parse(repo, "HEAD")
    view = ChangeView(repo, base, None, _working_diff(repo))  # the clone is the working repo here
    assert view.read(MONEY, "base").endswith('{value:.2f}"\n')
    assert view.read(MONEY, "head").endswith('{value:.3f}"\n')
    assert check_ref(view, MONEY, 2, "head", 'return f"{value:.3f}"')[0]
    assert not check_ref(view, MONEY, 2, "base", 'return f"{value:.3f}"')[0]
    ok, why = check_ref(view, MONEY, 99, "head", "anything here")
    assert not ok and "has 2 lines" in why
    assert not check_ref(view, MONEY, 2, "head", "x")[0]  # too short to mean anything
    with pytest.raises(ViewError):
        view.read("../../etc/passwd")
    with pytest.raises(ViewError, match="secret"):
        view.read(".env")
    assert not check_ref(view, ".env", 1, "head", "SECRET_KEY=abc")[0]


def test_ground_keeps_only_verified_references(shop):  # noqa: F811
    rid, repo = shop
    from aftermath.ingest import git

    view = ChangeView(repo, git.rev_parse(repo, "HEAD"), None, None)
    good = FindingOut.model_validate(
        {
            **GOOD,
            "evidence": [
                ref(BILLING, 8, "amount = m.fmt(order.total())", "base"),
                ref(BILLING, 1, "import nothing", "base"),
            ],
        }
    )
    kept, rejected = pipeline.ground(view, [good, FindingOut.model_validate(INVENTED)])
    assert [k["title"] for k in kept] == [GOOD["title"]]
    assert len(kept[0]["evidence"]) == 1  # the wrong reference was removed
    assert rejected[0]["title"] == INVENTED["title"]
    assert "reads: from shop import User, charge" in rejected[0]["reason"]


# ── the pipeline through the API ──────────────────────────────────────────────────────────


def test_investigation_end_to_end(client, shop, fake):  # noqa: F811
    rid, a = _fmt_analysis(client, shop)
    inv = _investigate(client, a["id"])
    assert inv["status"] == "done", inv["error"]
    report = inv["report"]

    # Only the grounded finding survives; both invented claims are listed with reasons.
    assert [f["title"] for f in inv["findings"]] == [GOOD["title"]]
    assert all(e["path"] and e["quote"] for f in inv["findings"] for e in f["evidence"])
    titles = {r["title"] for r in report["rejected_claims"]}
    assert titles == {INVENTED["title"], "Still invented"}
    assert report["headline"] == "Amounts now show three decimals."
    assert set(report["agents"]) == set(pipeline.AGENTS)
    assert all(a["status"] == "done" for a in report["agents"].values())

    # Generated test stored as a proposal next to existing tests, never run yet.
    (t,) = inv["tests"]
    assert (
        t["status"] == "proposed"
        and t["test_path"] == "tests/test_fmt.py"
        and t["code"] == FMT_TEST
    )
    detail = client.get(f"/api/analyses/{a['id']}").json()
    assert all(x["kind"] == "existing" for x in detail["tests"])

    # Usage and cost are tracked: 7 requests of 1,000 in / 200 out at $4 / $20 per million.
    assert inv["input_tokens"] == 7000 and inv["output_tokens"] == 1400
    assert inv["cost_usd"] == pytest.approx(7 * (1000 * 4 + 200 * 20) / 1e6)

    # Requests follow the API contract for this model.
    req = fake.requests[0]
    assert req["model"] == "claude-opus-5-5" and inv["provider"] == "anthropic"
    assert req["output_schema"]["type"] == "object" and req["tools"]
    # The Anthropic translation of the same request follows the API contract for this model.
    params = AnthropicBackend(BY_ID["anthropic"], get_settings()).params(req)
    assert params["thinking"]["type"] == "adaptive" and params["fallbacks"] == "default"
    assert params["betas"] == ANTHROPIC_BETAS
    assert params["output_config"]["format"]["type"] == "json_schema"
    assert params["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert all(t["strict"] for t in params["tools"]) and "tool_choice" not in params
    efforts = {Scripted.agent(r): r["effort"] for r in fake.requests}
    assert efforts["impact_assessment"] == "high" and efforts["repository_analysis"] == "low"
    # The tool loop is append-only and tool output is fenced as repository data.
    second = next(
        r
        for r in fake.requests
        if Scripted.agent(r) == "impact_assessment" and len(r["messages"]) == 3
    )
    assert second["messages"][1]["content"][0]["type"] == "tool_use"
    result = second["messages"][2]["content"][0]
    assert result["type"] == "tool_result" and result["content"].startswith("<repository_data>")
    assert "def charge(order: Order) -> str:" in result["content"]

    # Events tell the whole story, in order.
    events = client.get(f"/api/investigations/{inv['id']}/events").json()
    kinds = [e["type"] for e in events]
    assert kinds[0] == "agent_started" and kinds[-1] == "done"
    assert [e["seq"] for e in events] == sorted(e["seq"] for e in events)
    assert {"tool_call", "agent_done", "finding", "claim_rejected", "usage", "progress"} <= set(
        kinds
    )
    calls = [e for e in events if e["type"] == "tool_call"]
    assert calls[0]["data"]["tool"] == "get_module" and calls[0]["data"]["ok"]
    stream = client.get(f"/api/investigations/{inv['id']}/stream").text
    assert stream.count("event: step") == len(events) and "event: end" in stream

    # Both sides of the change can be opened from an evidence link; secrets cannot.
    src = f"/api/analyses/{a['id']}/source?path={MONEY}"
    assert ".3f" in client.get(src + "&side=head").json()["content"]
    assert ".2f" in client.get(src + "&side=base").json()["content"]
    assert client.get(f"/api/analyses/{a['id']}/source?path=.env").status_code == 403

    # Export, verdicts and agent stats.
    md = client.get(f"/api/investigations/{inv['id']}/export?format=md").text
    assert GOOD["title"] in md and "2 claim(s) were removed" in md
    exported = client.get(f"/api/investigations/{inv['id']}/export?format=json").json()
    assert exported["findings"][0]["title"] == GOOD["title"]
    fid = inv["findings"][0]["id"]
    v = client.post(
        f"/api/investigation-findings/{fid}/verdict", json={"verdict": "rejected"}
    ).json()
    assert v["human_verdict"] == "rejected"
    stats = client.get("/api/agents").json()
    assert stats["human_review"] == {
        "reviewed": 1,
        "confirmed": 0,
        "rejected": 1,
        "rejected_rate": 1.0,
    }
    assert {a["name"]: a["runs"] for a in stats["agents"]}["review"] == 1

    # The metrics page counts the same work.
    m = client.get("/api/metrics").json()
    assert m["scans"]["by_status"] == {"done": 1} and m["scans"]["failure_rate"] == 0
    assert m["analyses"]["total"] == 1 and m["analyses"]["median_ms"] is not None
    assert m["investigations"]["by_status"] == {"done": 1}
    assert m["investigations"]["median_ms"] is not None and m["investigations"]["tokens"] > 0
    assert m["human_review"] == {"reviewed": 1, "confirmed": 0, "rejected": 1, "mistake_rate": 1.0}
    assert m["benchmarks"]["measured"]["python_impact"]["recall"] >= 0.85
    assert {b["id"] for b in m["benchmarks"]["recorded"]} >= {"mutation_recall", "ai_tests"}
    listed = client.get("/api/investigations").json()
    assert listed[0]["headline"] and listed[0]["findings_count"] == 1

    # A second investigation reuses the architecture brief for this revision.
    again = _investigate(client, a["id"])
    assert again["report"]["agents"]["repository_analysis"]["status"] == "cached"
    assert (
        sum(Scripted.agent(r) == "repository_analysis" for r in fake.requests) == 2
    )  # first run only


def test_cosmetic_change_skips_the_agents(client, shop, fake):  # noqa: F811
    rid, repo = shop
    _apply(repo, [{"path": MONEY, "find": "def fmt", "replace": "# Format money.\ndef fmt"}])
    a = _analyse(client, rid, {"kind": "diff", "diff": _working_diff(repo)})
    inv = _investigate(client, a["id"])
    assert inv["status"] == "done" and inv["report"]["early_exit"]
    assert fake.requests == [] and inv["cost_usd"] == 0


def test_refusal_and_budget_fail_cleanly(client, shop, fake, monkeypatch):  # noqa: F811
    rid, a = _fmt_analysis(client, shop)
    fake.overrides["repository_analysis"] = lambda req, turns: SimpleNamespace(
        content=[],
        stop_reason="refusal",
        usage=usage(),
        model="claude-opus-5-5",
        stop_details=SimpleNamespace(category="cyber"),
    )
    inv = _investigate(client, a["id"])
    assert inv["status"] == "failed" and "declined" in inv["error"] and "cyber" in inv["error"]

    # A budget smaller than one turn stops the next agent before it calls the API.
    del fake.overrides["repository_analysis"]
    with session_scope() as s:
        new = Investigation(analysis_id=a["id"], repository_id=rid, model="claude-opus-5-5")
        s.add(new)
        s.flush()
        new_id = new.id
    tight = get_settings().model_copy(update={"investigation_token_budget": 1500})
    pipeline.run_investigation(new_id, tight, fake)
    out = client.get(f"/api/investigations/{new_id}").json()
    assert out["status"] == "failed" and "budget" in out["error"]
    assert out["report"] == {} and out["input_tokens"] >= 1000


def test_api_guards(client, shop, monkeypatch):  # noqa: F811
    rid, a = _fmt_analysis(client, shop)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = client.post(f"/api/analyses/{a['id']}/investigations")
    assert r.status_code == 503 and "AFTERMATH_ANTHROPIC_API_KEY" in r.json()["detail"]
    assert client.post("/api/analyses/9999/investigations").status_code == 404
    assert client.get("/api/investigations/9999").status_code == 404
    status = client.get("/api/ai/status").json()
    assert (
        status["configured"] is False and status["provider"] is None and status["providers"] == []
    )


# ── the approval gate and the sandbox ─────────────────────────────────────────────────────


def _proposed_test(client, shop, fake) -> tuple[int, int]:  # noqa: F811
    rid, a = _fmt_analysis(client, shop)
    inv = _investigate(client, a["id"])
    return inv["tests"][0]["id"], inv["id"]


def test_nothing_runs_without_approval(client, shop, fake, monkeypatch):  # noqa: F811
    tid, _ = _proposed_test(client, shop, fake)
    started: list[Any] = []
    monkeypatch.setattr(runner, "materialize", lambda *a, **k: started.append(a))
    runner.run_test(tid)  # called directly, bypassing the API: still refused
    assert started == []
    assert client.get(f"/api/tests/{tid}").json()["status"] == "proposed"

    # Without Docker the API refuses the approval up front and says what to do instead.
    monkeypatch.setattr(runner, "docker_available", lambda: False)
    refused = client.post(f"/api/tests/{tid}/approve")
    assert refused.status_code == 409 and "no Docker sandbox" in refused.json()["detail"]
    assert client.get(f"/api/tests/{tid}").json()["status"] == "proposed"

    # Docker going away between the approval and the run is reported on the test.
    answers = iter([True])
    monkeypatch.setattr(runner, "docker_available", lambda: next(answers, False))
    t = client.post(f"/api/tests/{tid}/approve").json()
    assert t["status"] == "approved" and t["approved_at"]
    wait_for_inline_jobs()
    t = client.get(f"/api/tests/{tid}").json()
    assert t["status"] == "errored" and "Docker is not available" in t["results"]["verdict_text"]
    assert client.post(f"/api/tests/{tid}/reject").json()["status"] == "rejected"
    assert [x["id"] for x in client.get("/api/tests?status=rejected").json()] == [tid]
    audit = client.get("/api/audit").json()
    assert {"test.approved", "test.rejected", "test.run.completed"} <= {e["action"] for e in audit}


@pytest.mark.skipif(not runner.docker_available(), reason="needs a Docker daemon")
def test_sandbox_runs_both_sides(client, shop, fake):  # noqa: F811
    tid, inv_id = _proposed_test(client, shop, fake)
    client.post(f"/api/tests/{tid}/approve")
    wait_for_inline_jobs(timeout=900)
    t = client.get(f"/api/tests/{tid}").json()
    res = t["results"]
    assert "base" in res, (res, t["log"])
    assert res["base"]["outcome"] == "passed", t["log"]
    assert res["head"]["outcome"] == "failed", t["log"]
    assert res["verdict"] == "catches" and t["status"] == "failed"
    assert res["base"]["tests"] == 1 and res["head"]["failures"] == 1


@pytest.mark.skipif(not runner.docker_available(), reason="needs a Docker daemon")
def test_sandbox_is_isolated(client, shop, fake):  # noqa: F811
    tid, _ = _proposed_test(client, shop, fake)
    probe = (
        "import os, urllib.request\n\n\n"
        "def test_probe():\n"
        "    assert os.getuid() != 0\n"
        "    try:\n        open('/work/x', 'w')\n"
        "        raise AssertionError('workspace writable')\n"
        "    except OSError:\n        pass\n"
        "    try:\n        urllib.request.urlopen('http://example.com', timeout=3)\n"
        "        raise AssertionError('network reachable')\n"
        "    except OSError:\n        pass\n"
    )
    with session_scope() as s:
        s.get(TestRecommendation, tid).code = probe
    client.post(f"/api/tests/{tid}/approve")
    wait_for_inline_jobs(timeout=900)
    t = client.get(f"/api/tests/{tid}").json()
    assert t["results"]["verdict"] == "guards", t["log"]
