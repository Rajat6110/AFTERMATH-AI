"""Model providers for the agents.

Anthropic is called through its official SDK. Every other provider here speaks the OpenAI chat
completions API, so one adapter covers them: OpenAI, Google Gemini (its OpenAI-compatible
endpoint), OpenRouter, Groq, Together, DeepSeek, Mistral, Fireworks, a local Ollama, and any
other OpenAI-compatible server or router (vLLM, LM Studio, LiteLLM, ...).

Keys come from the environment (``AFTERMATH_<PROVIDER>_API_KEY``, or the provider's usual
variable such as ``OPENAI_API_KEY``). They are never stored in the database or returned by the
API.

The agent loop speaks one neutral request shape (system text, messages with text / tool_use /
tool_result blocks, tools, an output JSON schema, an effort level); each backend translates it
and returns a response in the same block shape.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import httpx

from aftermath.config import Settings


class ProviderError(Exception):
    """A provider is not configured or rejected a request."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status_code = status
        self.message = message


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    kind: str  # anthropic | openai
    base_url: str | None
    key_setting: str | None  # Settings attribute holding the key
    key_env: tuple[str, ...] = ()  # conventional variables also accepted
    needs_key: bool = True
    base_setting: str | None = None  # Settings attribute overriding base_url
    default_model: str | None = None
    # How the final JSON answer is requested: json_schema (enforced by the provider) or none
    # (the schema is described in the system prompt and the answer parsed leniently).
    structured: str = "none"
    strict_tools: bool = False
    max_output: int = 8_000
    note: str = ""


PROVIDERS: list[Provider] = [
    Provider(
        "anthropic", "Anthropic (Claude)", "anthropic", "https://api.anthropic.com",
        "anthropic_api_key", ("ANTHROPIC_API_KEY",), base_setting="anthropic_base_url",
        default_model="claude-opus-5-5", structured="json_schema", strict_tools=True,
        max_output=32_000, note="Official SDK, adaptive thinking, refusal fallbacks, prompt caching.",
    ),
    Provider(
        "openai", "OpenAI (ChatGPT models)", "openai", "https://api.openai.com/v1",
        "openai_api_key", ("OPENAI_API_KEY",), structured="json_schema", strict_tools=True,
        max_output=16_000,
    ),
    Provider(
        "gemini", "Google Gemini", "openai",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "gemini_api_key", ("GEMINI_API_KEY", "GOOGLE_API_KEY"), structured="json_schema",
        max_output=16_000, note="Through Gemini's OpenAI-compatible endpoint.",
    ),
    Provider(
        "openrouter", "OpenRouter", "openai", "https://openrouter.ai/api/v1",
        "openrouter_api_key", ("OPENROUTER_API_KEY",), max_output=16_000,
        note="Hundreds of models behind one key; reports the cost of every request.",
    ),
    Provider("groq", "Groq", "openai", "https://api.groq.com/openai/v1", "groq_api_key", ("GROQ_API_KEY",)),
    Provider("together", "Together AI", "openai", "https://api.together.xyz/v1", "together_api_key", ("TOGETHER_API_KEY",)),
    Provider("deepseek", "DeepSeek", "openai", "https://api.deepseek.com/v1", "deepseek_api_key", ("DEEPSEEK_API_KEY",)),
    Provider("mistral", "Mistral", "openai", "https://api.mistral.ai/v1", "mistral_api_key", ("MISTRAL_API_KEY",)),
    Provider("fireworks", "Fireworks AI", "openai", "https://api.fireworks.ai/inference/v1", "fireworks_api_key", ("FIREWORKS_API_KEY",)),
    Provider(
        "ollama", "Ollama (local open-source models)", "openai", "http://localhost:11434/v1",
        None, needs_key=False, base_setting="ollama_base_url",
        note="Set AFTERMATH_OLLAMA_BASE_URL (for example http://localhost:11434/v1) to enable.",
    ),
    Provider(
        "custom", "OpenAI-compatible endpoint", "openai", None, "custom_api_key",
        needs_key=False, base_setting="custom_base_url",
        note="vLLM, LM Studio, LiteLLM or any router with an OpenAI-compatible API.",
    ),
]  # fmt: skip

BY_ID = {p.id: p for p in PROVIDERS}


def provider_key(p: Provider, settings: Settings) -> str | None:
    key = getattr(settings, p.key_setting, None) if p.key_setting else None
    if key:
        return key
    if not settings.ai_env_fallback:
        return None
    for name in p.key_env:
        if os.environ.get(name):
            return os.environ[name]
    return None


def provider_base(p: Provider, settings: Settings) -> str | None:
    if p.base_setting and getattr(settings, p.base_setting, None):
        return getattr(settings, p.base_setting)
    return p.base_url


def is_configured(p: Provider, settings: Settings) -> bool:
    if p.id in ("ollama", "custom"):
        return bool(p.base_setting and getattr(settings, p.base_setting, None))
    return bool(provider_key(p, settings))


def default_provider(settings: Settings) -> Provider | None:
    """The configured default, else the first configured provider."""
    p = BY_ID.get(settings.ai_provider)
    if p and is_configured(p, settings):
        return p
    return next((q for q in PROVIDERS if is_configured(q, settings)), None)


def resolve(settings: Settings, provider: str | None, model: str | None) -> tuple[Provider, str]:
    """The provider and model an investigation will use; raises ProviderError if unusable."""
    if provider:
        p = BY_ID.get(provider)
        if p is None:
            raise ProviderError(f"Unknown provider '{provider}'.")
    else:
        p = default_provider(settings)
        if p is None:
            raise ProviderError(
                "No AI provider is configured. Set an API key such as AFTERMATH_ANTHROPIC_API_KEY, "
                "AFTERMATH_OPENAI_API_KEY, AFTERMATH_GEMINI_API_KEY or AFTERMATH_OPENROUTER_API_KEY, "
                "or point AFTERMATH_OLLAMA_BASE_URL at a local Ollama."
            )
    if not is_configured(p, settings):
        hint = (
            f"AFTERMATH_{p.base_setting.upper()}"
            if p.id in ("ollama", "custom")
            else f"AFTERMATH_{(p.key_setting or '').upper()}"
        )
        raise ProviderError(f"{p.label} is not configured. Set {hint} on the API and the worker.")
    chosen = (
        model or (settings.ai_model if settings.ai_provider == p.id else None) or p.default_model
    )
    if not chosen:
        raise ProviderError(f"Choose a model for {p.label} (or set AFTERMATH_AI_MODEL).")
    return p, chosen.strip()


def make_backend(p: Provider, settings: Settings):
    return (
        AnthropicBackend(p, settings) if p.kind == "anthropic" else OpenAICompatBackend(p, settings)
    )


def list_models(p: Provider, settings: Settings) -> list[str]:
    """Model ids the provider offers to this key (empty when it does not say)."""
    if p.kind == "anthropic":
        return [m.id for m in AnthropicBackend(p, settings).client.models.list(limit=100)]
    backend = OpenAICompatBackend(p, settings)
    r = backend.http.get(f"{backend.base}/models", headers=backend.headers, timeout=20)
    if r.status_code != 200:
        raise ProviderError(_error_text(r), r.status_code)
    data = r.json()
    items = data.get("data", data) if isinstance(data, dict) else data
    ids = [m.get("id") for m in items if isinstance(m, dict) and m.get("id")]
    return sorted(ids)[:1000]


# ── Anthropic ──────────────────────────────────────────────────────────────────────────────

ANTHROPIC_BETAS = [
    "server-side-fallback-2026-07-01",  # retry a classifier refusal on a recommended model
    "thinking-display-updates-2026-08-18",  # short progress notes between tool calls
]


class AnthropicBackend:
    def __init__(self, p: Provider, settings: Settings):
        import anthropic

        key = provider_key(p, settings)
        if not key:
            raise ProviderError("No Anthropic API key is configured (AFTERMATH_ANTHROPIC_API_KEY).")
        # base_url is explicit so an unrelated ANTHROPIC_BASE_URL never redirects requests.
        self.client = anthropic.Anthropic(
            api_key=key, base_url=provider_base(p, settings), max_retries=3, timeout=600
        )
        self.max_output = p.max_output

    def params(self, req: dict[str, Any]) -> dict[str, Any]:
        params: dict[str, Any] = {
            "model": req["model"],
            "max_tokens": self.max_output,
            "betas": ANTHROPIC_BETAS,
            "fallbacks": "default",
            "system": [
                {"type": "text", "text": req["system"], "cache_control": {"type": "ephemeral"}}
            ],
            "messages": req["messages"],
            "thinking": {"type": "adaptive", "display": "updates"},
            "output_config": {
                "effort": req["effort"],
                "format": {"type": "json_schema", "schema": req["output_schema"]},
            },
            "cache_control": {"type": "ephemeral"},
        }
        if req["tools"]:
            params["tools"] = [{**t, "strict": True} for t in req["tools"]]
        return params

    def complete(self, req: dict[str, Any]) -> Any:
        with self.client.beta.messages.stream(**self.params(req)) as stream:
            return stream.get_final_message()


# ── OpenAI-compatible ──────────────────────────────────────────────────────────────────────

SCHEMA_NOTE = (
    "\n\nWhen you have your final answer, reply with only a JSON object (no prose, no code "
    "fences) that matches this JSON schema:\n{schema}"
)
RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}


class OpenAICompatBackend:
    def __init__(self, p: Provider, settings: Settings, client: httpx.Client | None = None):
        self.p = p
        base = provider_base(p, settings)
        if not base:
            raise ProviderError(
                f"{p.label} has no base URL (AFTERMATH_{(p.base_setting or '').upper()})."
            )
        self.base = base.rstrip("/")
        key = provider_key(p, settings)
        if p.needs_key and not key:
            raise ProviderError(f"No API key is configured for {p.label}.")
        self.headers = {"Content-Type": "application/json"}
        if key:
            self.headers["Authorization"] = f"Bearer {key}"
        if p.id == "openrouter":
            self.headers["X-Title"] = "Aftermath"
        self.http = client or httpx.Client(timeout=httpx.Timeout(600, connect=20))
        self.max_output = settings.ai_max_output_tokens or p.max_output

    def body(self, req: dict[str, Any]) -> dict[str, Any]:
        schema = req["output_schema"]
        system = req["system"] + SCHEMA_NOTE.format(schema=json.dumps(schema))
        body: dict[str, Any] = {
            "model": req["model"],
            "messages": [
                {"role": "system", "content": system},
                *to_openai_messages(req["messages"]),
            ],
        }
        body["max_completion_tokens" if self.p.id == "openai" else "max_tokens"] = self.max_output
        if req["tools"]:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t["description"],
                        "parameters": t["input_schema"],
                        **({"strict": True} if self.p.strict_tools else {}),
                    },
                }
                for t in req["tools"]
            ]
        if self.p.structured == "json_schema":
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": req.get("output_name", "answer"),
                    "schema": schema,
                    "strict": True,
                },
            }
        if self.p.id == "openrouter":
            body["usage"] = {"include": True}  # OpenRouter then reports the request's cost
        return body

    def complete(self, req: dict[str, Any]) -> Any:
        body = self.body(req)
        url = f"{self.base}/chat/completions"
        for attempt in range(4):
            try:
                r = self.http.post(url, json=body, headers=self.headers)
            except httpx.HTTPError as exc:
                if attempt == 3:
                    raise ProviderError(f"Cannot reach {self.p.label}: {exc}") from exc
                time.sleep(2 * 2**attempt)
                continue
            if r.status_code in RETRY_STATUS and attempt < 3:
                wait = r.headers.get("retry-after")
                time.sleep(
                    min(30.0, float(wait))
                    if wait and wait.replace(".", "").isdigit()
                    else 2 * 2**attempt
                )
                continue
            break
        if r.status_code >= 400:
            raise ProviderError(_error_text(r), r.status_code)
        return parse_openai_response(r.json(), req["model"])


def to_openai_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The loop's block-shaped history as OpenAI chat messages."""
    out: list[dict[str, Any]] = []
    for m in messages:
        content = m["content"]
        if m["role"] == "user":
            if isinstance(content, str):
                out.append({"role": "user", "content": content})
                continue
            texts = []
            for b in content:
                if b.get("type") == "tool_result":
                    text = (
                        b["content"] if isinstance(b["content"], str) else json.dumps(b["content"])
                    )
                    out.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": text})
                elif b.get("type") == "text":
                    texts.append(b["text"])
            if texts:
                out.append({"role": "user", "content": "\n\n".join(texts)})
        else:
            blocks = content if isinstance(content, list) else [{"type": "text", "text": content}]
            text = "".join(_attr(b, "text") or "" for b in blocks if _attr(b, "type") == "text")
            calls = [
                {
                    "id": _attr(b, "id"),
                    "type": "function",
                    "function": {
                        "name": _attr(b, "name"),
                        "arguments": json.dumps(_attr(b, "input") or {}),
                    },
                }
                for b in blocks
                if _attr(b, "type") == "tool_use"
            ]
            msg: dict[str, Any] = {"role": "assistant", "content": text or None}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
    return out


def parse_openai_response(data: dict[str, Any], model: str) -> Any:
    if not data.get("choices"):
        raise ProviderError(f"The provider returned no answer: {json.dumps(data)[:300]}")
    choice = data["choices"][0]
    msg = choice.get("message") or {}
    content: list[dict[str, Any]] = []
    reasoning = msg.get("reasoning_content") or msg.get("reasoning")
    if isinstance(reasoning, str) and reasoning.strip():
        content.append({"type": "thinking", "thinking": reasoning.strip()[-600:]})
    text = msg.get("content")
    if isinstance(text, list):  # some servers return content parts
        text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
    if text:
        content.append({"type": "text", "text": text})
    calls = msg.get("tool_calls") or []
    for i, tc in enumerate(calls):
        fn = tc.get("function") or {}
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {}
        content.append(
            {
                "type": "tool_use",
                "id": tc.get("id") or f"call_{len(content)}_{i}",
                "name": fn.get("name", ""),
                "input": args if isinstance(args, dict) else {},
            }
        )
    finish = choice.get("finish_reason")
    stop = (
        "tool_use"
        if calls
        else {"length": "max_tokens", "content_filter": "refusal"}.get(finish, "end_turn")
    )
    u = data.get("usage") or {}
    cached = ((u.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0
    return SimpleNamespace(
        content=content,
        stop_reason=stop,
        stop_details=SimpleNamespace(category="content_filter") if stop == "refusal" else None,
        usage=SimpleNamespace(
            input_tokens=max(0, (u.get("prompt_tokens") or 0) - cached),
            output_tokens=u.get("completion_tokens") or 0,
            cache_read_input_tokens=cached,
            cache_creation_input_tokens=0,
        ),
        model=data.get("model") or model,
        cost_usd=u.get("cost") if isinstance(u.get("cost"), int | float) else None,
    )


def _attr(block: Any, key: str) -> Any:
    return block.get(key) if isinstance(block, dict) else getattr(block, key, None)


def _error_text(r: httpx.Response) -> str:
    try:
        data = r.json()
        err = data.get("error", data) if isinstance(data, dict) else data
        if isinstance(err, list) and err:
            err = err[0]
        msg = err.get("message") if isinstance(err, dict) else str(err)
    except (ValueError, AttributeError):
        msg = r.text[:300]
    return f"HTTP {r.status_code}: {str(msg)[:400]}"
