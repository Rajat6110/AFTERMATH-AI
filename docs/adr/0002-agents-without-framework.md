# 2. A fixed agent sequence without an agent framework

**Status:** accepted (Phase 4)

## Context
An investigation runs five agents in a known order, with early exits (cosmetic changes skip
them all). Each tool call must be streamed to the browser and counted against a token budget.

## Decision
A plain Python sequence and a written-out tool loop. Providers sit behind one neutral request
shape: Anthropic goes through its SDK, and every other provider through one OpenAI-compatible
adapter.

## Consequences
- Every model call and tool call is visible, budgeted and testable with a scripted backend.
- Switching provider or model is a per-investigation choice; grounding is identical for all.
- Parallel or branching agent graphs would need more code than a framework would.
