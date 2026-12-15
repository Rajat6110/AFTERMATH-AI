"""What each agent must return. Turned into strict JSON schemas for structured outputs."""

from __future__ import annotations

import copy
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceRef(Strict):
    """A line of code that backs a claim."""

    path: str = Field(description="Repository-relative file path.")
    line: int = Field(description="1-based line number on the given side.")
    side: Literal["base", "head"] = Field(
        description="'base' = before the change, 'head' = after the change."
    )
    quote: str = Field(
        description="The code on that line, copied exactly (at least a few characters)."
    )


# ── Repository analysis ─────────────────────────────────────────────────────────────────


class ModuleRole(Strict):
    path: str
    role: str = Field(description="One sentence: what this module is responsible for.")


class ArchitectureBriefOut(Strict):
    summary: str = Field(description="3-6 sentences: what the project is and how it is organised.")
    key_modules: list[ModuleRole] = Field(description="Up to 12 modules a reviewer should know.")
    conventions: list[str] = Field(
        description="Test and code conventions in the repository (framework, fixtures, layout)."
    )


# ── Dependency mapping ──────────────────────────────────────────────────────────────────


class PathVerdict(Strict):
    path: str = Field(description="The affected file being judged.")
    verdict: Literal["confirmed", "rejected", "uncertain"]
    reason: str = Field(description="One or two sentences, citing what the code shows.")
    evidence: list[EvidenceRef]


class DependencyMapOut(Strict):
    verdicts: list[PathVerdict]


# ── Impact assessment ───────────────────────────────────────────────────────────────────


class FindingOut(Strict):
    path: str = Field(description="The file where the impact shows up.")
    line: int | None = Field(description="The most relevant line on the head side, if any.")
    severity: Literal["high", "medium", "low"]
    title: str = Field(description="One line, under 100 characters.")
    explanation: str = Field(
        description="2-4 sentences: what changes in behaviour, for whom, and why the code shows it."
    )
    evidence: list[EvidenceRef] = Field(description="At least one line that backs the claim.")


class AssessmentOut(Strict):
    summary_points: list[str] = Field(description="2-5 plain-language bullet points.")
    findings: list[FindingOut]
    open_questions: list[str] = Field(
        description="What the code alone cannot settle; questions for the author."
    )


# ── Test generation ─────────────────────────────────────────────────────────────────────


class GeneratedTestOut(Strict):
    file_name: str = Field(description="A new file name such as test_aftermath_pricing.py.")
    code: str = Field(description="A complete pytest module. Imports only the project and pytest.")
    rationale: str = Field(description="What behaviour it pins down and which finding it covers.")
    evidence: list[EvidenceRef]


class TestGenerationOut(Strict):
    __test__ = False
    tests: list[GeneratedTestOut] = Field(description="At most 3 focused tests.")


# ── Review ──────────────────────────────────────────────────────────────────────────────


class ReviewOut(Strict):
    headline: str = Field(description="One sentence a reviewer reads first.")
    summary_points: list[str] = Field(description="2-5 bullet points, only claims kept below.")
    findings: list[FindingOut] = Field(
        description="The final findings: duplicates merged, unsupported claims removed."
    )
    open_questions: list[str]
    confidence: Literal["high", "medium", "low"]
    confidence_reason: str


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """A JSON schema structured outputs accept: refs inlined, every field required, no extras."""
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, list):
            return [walk(v) for v in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            target = copy.deepcopy(defs[node["$ref"].split("/")[-1]])
            rest = {k: v for k, v in node.items() if k != "$ref"}
            return walk({**target, **rest})
        # Drop pydantic's "title"/"default" annotations, but not fields that happen to be
        # named "title": those live under "properties", which maps names to schemas.
        out = {}
        for k, v in node.items():
            if k in ("title", "default"):
                continue
            out[k] = {name: walk(sub) for name, sub in v.items()} if k == "properties" else walk(v)
        if out.get("type") == "object":
            out["additionalProperties"] = False
            out["required"] = list(out.get("properties", {}))
        return out

    return walk(raw)
