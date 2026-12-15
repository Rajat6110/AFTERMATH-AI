"""The agent loop: a model with read-only tools, ending in a structured answer.

The loop speaks one neutral request shape; ``providers.py`` translates it for Anthropic (official
SDK) or any OpenAI-compatible provider. It is written out rather than using an SDK tool runner
because every tool call is logged as an event for the live timeline and checked against a
per-investigation token budget.

History is append-only: assistant turns go back exactly as received (Claude's thinking blocks
included), which keeps prompt caches warm and thinking blocks valid.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from aftermath.agents.schemas import strict_schema
from aftermath.agents.tools import Toolbox, tool_params
from aftermath.config import Settings
from aftermath.telemetry import span

log = logging.getLogger(__name__)

# USD per million tokens: input, output, cache write (5 min), cache read.
PRICES: dict[str, tuple[float, float, float, float]] = {
    "claude-opus-5-5": (4.0, 20.0, 5.0, 0.20),
    "claude-opus-5": (5.0, 25.0, 6.25, 0.50),
    "claude-opus-4-8": (5.0, 25.0, 6.25, 0.50),
    "claude-sonnet-5-5": (2.0, 10.0, 2.5, 0.10),
}
MAX_SCHEMA_RETRIES = 2


class AgentError(Exception):
    pass


class BudgetExceeded(AgentError):
    pass


class Backend(Protocol):
    """Sends one neutral request; returns a message with content blocks, stop_reason, usage."""

    def complete(self, request: dict[str, Any]) -> Any: ...


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    requests: int = 0
    cost_known: bool = True

    @property
    def total(self) -> int:
        """Tokens that count against the budget (cache reads are cheap and excluded)."""
        return self.input_tokens + self.cache_write_tokens + self.output_tokens

    def add(self, usage: Any, model: str, reported: float | None = None, prices=None) -> Usage:
        delta = Usage(
            input_tokens=getattr(usage, "input_tokens", 0) or 0,
            output_tokens=getattr(usage, "output_tokens", 0) or 0,
            cache_read_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
            cache_write_tokens=getattr(usage, "cache_creation_input_tokens", 0) or 0,
            requests=1,
        )
        if reported is not None:  # the provider said what the request cost
            delta.cost_usd = float(reported)
        else:
            table = PRICES.get(model) or prices
            if table:
                p_in, p_out, p_w, p_r = table
                delta.cost_usd = (
                    delta.input_tokens * p_in
                    + delta.output_tokens * p_out
                    + delta.cache_write_tokens * p_w
                    + delta.cache_read_tokens * p_r
                ) / 1_000_000
            else:
                delta.cost_known = False
        for f in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens"):
            setattr(self, f, getattr(self, f) + getattr(delta, f))
        self.cost_usd += delta.cost_usd
        self.cost_known = self.cost_known and delta.cost_known
        self.requests += 1
        return delta


Emit = Callable[[str, str | None, dict[str, Any]], None]


@dataclass
class AgentSpec:
    name: str  # repository_analysis | dependency_mapping | impact_assessment | ...
    system: str
    tools: list[str]
    output: type[BaseModel]
    effort: str = "medium"


@dataclass
class AgentResult:
    output: BaseModel
    usage: Usage
    tool_calls: int
    duration_ms: int
    model: str


@dataclass
class Runner:
    backend: Backend
    settings: Settings
    toolbox: Toolbox
    emit: Emit
    model: str
    provider: str = "anthropic"
    usage: Usage = field(default_factory=Usage)

    @property
    def prices(self) -> tuple[float, float, float, float] | None:
        s = self.settings
        if s.ai_price_input is None or s.ai_price_output is None:
            return None
        return (s.ai_price_input, s.ai_price_output, s.ai_price_input, s.ai_price_input)

    @property
    def budget_left(self) -> int:
        return self.settings.investigation_token_budget - self.usage.total

    def run(self, spec: AgentSpec, prompt: str) -> AgentResult:
        if self.budget_left <= 0:
            raise BudgetExceeded(f"The token budget was spent before {spec.name} could start.")
        started = time.monotonic()
        mine = Usage()
        calls = 0
        served = self.model
        tools = tool_params(spec.tools)
        schema = strict_schema(spec.output)
        messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
        warned = False
        schema_retries = 0
        for turn in range(self.settings.agent_max_turns):
            if turn and self.budget_left <= 0:
                raise BudgetExceeded(f"The token budget ran out during {spec.name}.")
            request: dict[str, Any] = {
                "model": self.model,
                "system": spec.system,
                "messages": messages,
                "tools": tools,
                "output_schema": schema,
                "output_name": spec.name,
                "effort": spec.effort,
            }
            try:
                with span(
                    "llm.request",
                    agent=spec.name,
                    provider=self.provider,
                    model=self.model,
                    turn=turn + 1,
                ):
                    resp = self.backend.complete(request)
            except AgentError:
                raise
            except Exception as exc:  # SDK errors: auth, rate limit after retries, network
                raise AgentError(_api_error(exc)) from exc
            served = getattr(resp, "model", None) or served
            reported = getattr(resp, "cost_usd", None)
            delta = self.usage.add(resp.usage, served, reported, self.prices)
            mine.add(resp.usage, served, reported, self.prices)
            self.emit(
                "usage",
                spec.name,
                {
                    "turn": turn + 1,
                    "input_tokens": delta.input_tokens,
                    "output_tokens": delta.output_tokens,
                    "cache_read_tokens": delta.cache_read_tokens,
                    "cost_usd": round(delta.cost_usd, 5),
                    "cost_known": delta.cost_known,
                    "model": served,
                },
            )
            for block in resp.content:
                note = _block_text(block, "thinking")
                if note.strip():
                    self.emit("progress", spec.name, {"text": note.strip()[:600]})

            if resp.stop_reason == "refusal":
                details = getattr(resp, "stop_details", None)
                why = getattr(details, "category", None) or "unspecified"
                raise AgentError(f"The model declined this request (category: {why}).")
            messages.append({"role": "assistant", "content": resp.content})

            uses = [b for b in resp.content if _type(b) == "tool_use"]
            if resp.stop_reason == "tool_use" and uses:
                results: list[dict[str, Any]] = []
                for b in uses:
                    name, args, use_id = _get(b, "name"), _get(b, "input") or {}, _get(b, "id")
                    t0 = time.monotonic()
                    if self.budget_left <= 0:
                        text, is_error = "Budget spent: answer with what you have.", True
                    else:
                        with span("agent.tool", agent=spec.name, tool=name):
                            text, is_error = self.toolbox.run(name, args)
                    calls += 1
                    self.emit(
                        "tool_call",
                        spec.name,
                        {
                            "tool": name,
                            "input": args,
                            "ok": not is_error,
                            "ms": int((time.monotonic() - t0) * 1000),
                            "preview": text.replace("<repository_data>", "").strip()[:300],
                        },
                    )
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": use_id,
                            "content": text,
                            **({"is_error": True} if is_error else {}),
                        }
                    )
                # Appended after the results (never edited later): steer toward a final answer.
                low = self.budget_left < self.settings.investigation_token_budget * 0.15
                last = turn >= self.settings.agent_max_turns - 3
                if (low or last) and not warned:
                    warned = True
                    results.append(
                        {
                            "type": "text",
                            "text": "You are close to your limit. Stop calling tools and give "
                            "your final answer in the required JSON format now.",
                        }
                    )
                messages.append({"role": "user", "content": results})
                continue

            if resp.stop_reason == "max_tokens":
                raise AgentError(f"{spec.name} ran out of output tokens before answering.")
            text = "".join(_block_text(b, "text") for b in resp.content)
            try:
                output = spec.output.model_validate(extract_json(text))
            except (ValueError, ValidationError) as exc:
                # Models without enforced structured output sometimes miss the schema: say
                # what was wrong and ask again (appended, never edited).
                if schema_retries >= MAX_SCHEMA_RETRIES:
                    raise AgentError(
                        f"{spec.name} returned an answer that does not fit its schema."
                    ) from exc
                schema_retries += 1
                self.emit(
                    "progress", spec.name, {"text": "Answer did not fit the schema; asking again."}
                )
                messages.append(
                    {
                        "role": "user",
                        "content": "Your answer could not be used: "
                        f"{str(exc)[:600]}\nReply with only the JSON object the schema describes.",
                    }
                )
                continue
            return AgentResult(
                output=output,
                usage=mine,
                tool_calls=calls,
                duration_ms=int((time.monotonic() - started) * 1000),
                model=served,
            )
        raise AgentError(
            f"{spec.name} did not finish within {self.settings.agent_max_turns} turns."
        )


def _type(block: Any) -> str | None:
    return block.get("type") if isinstance(block, dict) else getattr(block, "type", None)


def _get(block: Any, key: str) -> Any:
    return block.get(key) if isinstance(block, dict) else getattr(block, key, None)


def _block_text(block: Any, kind: str) -> str:
    if _type(block) != kind:
        return ""
    return _get(block, "thinking" if kind == "thinking" else "text") or ""


def extract_json(text: str) -> Any:
    """The JSON object in a model's answer, tolerating code fences and surrounding prose."""
    t = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if fenced:
        t = fenced.group(1).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        start, end = t.find("{"), t.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("the answer contains no JSON object") from None
        return json.loads(t[start : end + 1])


def _api_error(exc: Exception) -> str:
    name = type(exc).__name__
    status = getattr(exc, "status_code", None)
    msg = getattr(exc, "message", None) or str(exc)
    hints = {
        401: "The provider rejected the API key. Check the key configured for it.",
        403: "The API key does not have access to this model.",
        404: "The provider does not know this model. Check the model id.",
        429: "The provider is rate limiting this key; try again shortly.",
    }
    if status in hints:
        return f"{hints[status]} ({msg[:200]})"
    return f"Model API error ({name}{f' {status}' if status else ''}): {msg[:300]}"
