"""Model providers: resolution, OpenAI-compatible translation, and a full investigation through it.

No network: providers are served by an httpx MockTransport answering like the scripted agents.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from aftermath.agents import llm, pipeline, providers
from aftermath.agents.llm import AgentError, AgentSpec, Runner
from aftermath.agents.providers import (
    BY_ID,
    OpenAICompatBackend,
    ProviderError,
    parse_openai_response,
    resolve,
    to_openai_messages,
)
from aftermath.agents.schemas import ArchitectureBriefOut
from aftermath.config import get_settings
from tests.test_agents import GOOD, Scripted, _fmt_analysis
from tests.test_impact import shop  # noqa: F401 (fixture)

KEY_ENVS = [
    "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENROUTER_API_KEY",
    "GROQ_API_KEY", "TOGETHER_API_KEY", "DEEPSEEK_API_KEY", "MISTRAL_API_KEY", "FIREWORKS_API_KEY",
]  # fmt: skip


@pytest.fixture()
def no_keys(monkeypatch):
    for k in KEY_ENVS:
        monkeypatch.delenv(k, raising=False)
    return get_settings().model_copy()


def settings_with(**kw):
    return get_settings().model_copy(update=kw)


# ── resolution ──────────────────────────────────────────────────────────────────────────────


def test_resolve_picks_a_configured_provider(no_keys, monkeypatch):
    with pytest.raises(ProviderError, match="No AI provider is configured"):
        resolve(no_keys, None, None)

    s = settings_with(openai_api_key="sk-test")
    with pytest.raises(ProviderError, match="Choose a model for OpenAI"):
        resolve(s, None, None)  # anthropic is the default provider but has no key
    p, model = resolve(s, "openai", "gpt-test")
    assert (p.id, model) == ("openai", "gpt-test")
    p, model = resolve(
        settings_with(openai_api_key="k", ai_provider="openai", ai_model="m1"), None, None
    )
    assert (p.id, model) == ("openai", "m1")

    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert resolve(no_keys, None, None) == (BY_ID["anthropic"], "claude-opus-5-5")
    with pytest.raises(ProviderError, match="Google Gemini is not configured"):
        resolve(no_keys, "gemini", "gemini-x")
    with pytest.raises(ProviderError, match="Unknown provider"):
        resolve(no_keys, "nope", "m")

    local = settings_with(ollama_base_url="http://localhost:11434/v1")
    assert resolve(local, "ollama", "llama-local")[0].id == "ollama"
    monkeypatch.setenv("GEMINI_API_KEY", "g")  # the provider's usual variable also works
    assert resolve(no_keys, "gemini", "gemini-x")[0].id == "gemini"


# ── translation ─────────────────────────────────────────────────────────────────────────────

NEUTRAL = {
    "model": "m",
    "system": "You are an agent.",
    "messages": [
        {"role": "user", "content": "Start."},
        {
            "role": "assistant",
            "content": [
                {"type": "thinking", "thinking": "hmm", "signature": "s"},
                {"type": "text", "text": "Reading."},
                {"type": "tool_use", "id": "c1", "name": "read_lines", "input": {"path": "a.py"}},
            ],
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "c1",
                    "content": "<repository_data>x</repository_data>",
                },
                {"type": "text", "text": "Answer now."},
            ],
        },
    ],
    "tools": [{"name": "read_lines", "description": "Read.", "input_schema": {"type": "object"}}],
    "output_schema": {"type": "object", "properties": {}},
    "output_name": "review",
    "effort": "medium",
}


def test_openai_request_translation():
    openai = OpenAICompatBackend(BY_ID["openai"], settings_with(openai_api_key="k"))
    body = openai.body(NEUTRAL)
    msgs = body["messages"]
    assert msgs[0]["role"] == "system" and "matches this JSON schema" in msgs[0]["content"]
    assert msgs[2] == {
        "role": "assistant",
        "content": "Reading.",
        "tool_calls": [
            {
                "id": "c1",
                "type": "function",
                "function": {"name": "read_lines", "arguments": '{"path": "a.py"}'},
            }
        ],
    }  # thinking blocks are Claude's own and are not sent elsewhere
    assert msgs[3] == {
        "role": "tool",
        "tool_call_id": "c1",
        "content": "<repository_data>x</repository_data>",
    }
    assert msgs[4] == {"role": "user", "content": "Answer now."}
    assert body["tools"][0]["function"]["strict"] is True
    assert body["response_format"]["json_schema"]["name"] == "review"
    assert "max_completion_tokens" in body and "max_tokens" not in body
    assert openai.headers["Authorization"] == "Bearer k"

    router = OpenAICompatBackend(BY_ID["openrouter"], settings_with(openrouter_api_key="k"))
    rb = router.body(NEUTRAL)
    assert "response_format" not in rb and rb["usage"] == {"include": True} and "max_tokens" in rb
    assert "strict" not in rb["tools"][0]["function"]
    ollama = OpenAICompatBackend(BY_ID["ollama"], settings_with(ollama_base_url="http://h:1/v1/"))
    assert ollama.base == "http://h:1/v1" and "Authorization" not in ollama.headers


def test_openai_response_parsing():
    r = parse_openai_response(
        {
            "model": "served-model",
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "content": None,
                        "reasoning_content": "Need the file.",
                        "tool_calls": [
                            {
                                "id": "t1",
                                "function": {"name": "read_lines", "arguments": '{"path": "a.py"}'},
                            },
                            {"function": {"name": "get_symbol", "arguments": "not json"}},
                        ],
                    },
                }
            ],
            "usage": {
                "prompt_tokens": 1200,
                "completion_tokens": 80,
                "prompt_tokens_details": {"cached_tokens": 200},
                "cost": 0.0042,
            },
        },
        "m",
    )
    assert r.stop_reason == "tool_use" and r.model == "served-model" and r.cost_usd == 0.0042
    assert [b["type"] for b in r.content] == ["thinking", "tool_use", "tool_use"]
    assert r.content[1]["input"] == {"path": "a.py"} and r.content[2]["input"] == {}
    assert r.content[2]["id"]  # generated when the server sends none
    assert (r.usage.input_tokens, r.usage.cache_read_input_tokens, r.usage.output_tokens) == (
        1000,
        200,
        80,
    )

    cut = parse_openai_response(
        {"choices": [{"finish_reason": "length", "message": {"content": [{"text": "par"}]}}]}, "m"
    )
    assert cut.stop_reason == "max_tokens" and cut.content == [{"type": "text", "text": "par"}]
    filtered = parse_openai_response(
        {"choices": [{"finish_reason": "content_filter", "message": {}}]}, "m"
    )
    assert filtered.stop_reason == "refusal"
    with pytest.raises(ProviderError):
        parse_openai_response({"error": {"message": "bad"}}, "m")
    # Round trip: what we parse goes back out as the same tool call.
    again = to_openai_messages([{"role": "assistant", "content": r.content}])
    assert again[0]["tool_calls"][0]["id"] == "t1"


def test_retries_and_errors(monkeypatch):
    monkeypatch.setattr(providers.time, "sleep", lambda s: None)
    calls = []

    def flaky(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) < 3:
            return httpx.Response(429, json={"error": {"message": "slow down"}})
        return httpx.Response(
            200, json={"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]}
        )

    b = OpenAICompatBackend(
        BY_ID["groq"],
        settings_with(groq_api_key="k"),
        httpx.Client(transport=httpx.MockTransport(flaky)),
    )
    assert b.complete(NEUTRAL).stop_reason == "end_turn" and len(calls) == 3

    deny = OpenAICompatBackend(
        BY_ID["mistral"],
        settings_with(mistral_api_key="k"),
        httpx.Client(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(401, json={"message": "Unauthorized"})
            )
        ),
    )
    with pytest.raises(ProviderError) as e:
        deny.complete(NEUTRAL)
    assert e.value.status_code == 401 and "Unauthorized" in e.value.message
    assert "rejected the API key" in llm._api_error(e.value)


def test_lenient_json_and_schema_retry():
    assert llm.extract_json('Here you go:\n```json\n{"a": 1}\n```') == {"a": 1}
    assert llm.extract_json('Sure. {"a": {"b": 2}} Done.') == {"a": {"b": 2}}
    with pytest.raises(ValueError):
        llm.extract_json("no json here")

    answers = iter(
        ["I think the brief is…", '{"summary": "s", "key_modules": [], "conventions": []}']
    )

    class Backend:
        def __init__(self):
            self.requests = []

        def complete(self, req):
            self.requests.append({**req, "messages": list(req["messages"])})
            return SimpleNamespace(
                content=[{"type": "text", "text": next(answers)}],
                stop_reason="end_turn",
                usage=SimpleNamespace(input_tokens=10, output_tokens=5),
                model="m",
                cost_usd=None,
            )

    events = []
    backend = Backend()
    runner = Runner(
        backend, get_settings(), toolbox=None, emit=lambda *a: events.append(a), model="local-model"
    )
    spec = AgentSpec("repository_analysis", "sys", [], ArchitectureBriefOut)
    out = runner.run(spec, "go")
    assert out.output.summary == "s"
    assert "could not be used" in backend.requests[1]["messages"][-1]["content"]
    assert (
        runner.usage.cost_known is False and runner.usage.cost_usd == 0
    )  # unknown model, no prices
    priced = Runner(
        backend,
        settings_with(ai_price_input=1.0, ai_price_output=2.0),
        None,
        lambda *a: None,
        model="x",
    )
    answers = iter(['{"summary": "s", "key_modules": [], "conventions": []}'])
    priced.run(spec, "go")
    assert priced.usage.cost_known and priced.usage.cost_usd == pytest.approx(
        (10 * 1 + 5 * 2) / 1e6
    )

    answers = iter(["nope"] * 5)
    with pytest.raises(AgentError, match="does not fit its schema"):
        Runner(backend, get_settings(), None, lambda *a: None, model="m").run(spec, "go")


# ── a full investigation through an OpenAI-compatible provider ──────────────────────────────


def openai_server(script: Scripted, bodies: list[dict]):
    """A fake chat-completions endpoint that answers like the scripted agents."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        pseudo = {"system": body["messages"][0]["content"], "messages": body["messages"][1:]}
        resp = script.complete(pseudo)
        message: dict[str, Any] = {"content": None}
        calls = []
        for b in resp.content:
            if b["type"] == "text":
                message["content"] = f"```json\n{b['text']}\n```"  # fenced, as many models do
            elif b["type"] == "tool_use":
                calls.append(
                    {
                        "id": b["id"],
                        "type": "function",
                        "function": {"name": b["name"], "arguments": json.dumps(b["input"])},
                    }
                )
        if calls:
            message["tool_calls"] = calls
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "choices": [
                    {"finish_reason": "tool_calls" if calls else "stop", "message": message}
                ],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 200, "cost": 0.001},
            },
        )

    return handler


def test_investigation_through_openrouter(client, shop, monkeypatch):  # noqa: F811
    for k in KEY_ENVS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    script, bodies = Scripted(), []
    transport = httpx.MockTransport(openai_server(script, bodies))
    real = providers.make_backend

    def backend(p, settings):
        assert p.id == "openrouter"
        return OpenAICompatBackend(p, settings, httpx.Client(transport=transport))

    monkeypatch.setattr(pipeline, "make_backend", backend)
    status = client.get("/api/ai/status").json()
    assert (
        status["configured"] and status["providers"] == ["openrouter"] and status["model"] is None
    )

    rid, a = _fmt_analysis(client, shop)
    missing = client.post(f"/api/analyses/{a['id']}/investigations")
    assert (
        missing.status_code == 503 and "Choose a model for OpenRouter" in missing.json()["detail"]
    )
    bad = client.post(
        f"/api/analyses/{a['id']}/investigations", json={"provider": "gemini", "model": "x"}
    )
    assert bad.status_code == 422 and "not configured" in bad.json()["detail"]

    r = client.post(
        f"/api/analyses/{a['id']}/investigations",
        json={"provider": "openrouter", "model": "vendor/model-x"},
    )
    assert r.status_code == 202, r.text
    from aftermath.jobs.queue import wait_for_inline_jobs

    wait_for_inline_jobs()
    inv = client.get(f"/api/investigations/{r.json()['id']}").json()
    assert inv["status"] == "done", inv["error"]
    assert (inv["provider"], inv["model"]) == ("openrouter", "vendor/model-x")
    assert [f["title"] for f in inv["findings"]] == [
        GOOD["title"]
    ]  # grounding is provider-independent
    assert inv["cost_usd"] == pytest.approx(0.001 * len(bodies))  # the cost OpenRouter reported
    assert inv["report"]["cost_known"] is True
    assert all(b["model"] == "vendor/model-x" and b["usage"] == {"include": True} for b in bodies)
    tool_turn = next(b for b in bodies if any(m["role"] == "tool" for m in b["messages"]))
    tool_msg = next(m for m in tool_turn["messages"] if m["role"] == "tool")
    assert tool_msg["content"].startswith("<repository_data>")
    assert providers.make_backend is real


def test_provider_listing_never_exposes_keys(client, monkeypatch):
    for k in KEY_ENVS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-very-secret")
    out = client.get("/api/ai/providers").json()
    ids = [p["id"] for p in out["providers"]]
    assert (
        ids[:4] == ["anthropic", "openai", "gemini", "openrouter"]
        and "ollama" in ids
        and "custom" in ids
    )
    assert {p["id"]: p["configured"] for p in out["providers"]}["openai"] is True
    assert "sk-very-secret" not in json.dumps(out)

    models = httpx.MockTransport(
        lambda r: httpx.Response(200, json={"data": [{"id": "b-model"}, {"id": "a-model"}]})
    )
    real_client = httpx.Client
    monkeypatch.setattr(providers.httpx, "Client", lambda **kw: real_client(transport=models))
    listed = client.get("/api/ai/providers/openai/models").json()
    assert listed["models"] == ["a-model", "b-model"], listed
    assert client.get("/api/ai/providers/gemini/models").status_code == 409
    assert client.get("/api/ai/providers/nope/models").status_code == 404
