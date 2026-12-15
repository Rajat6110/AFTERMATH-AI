# 3. Grounding is checked in code, not trusted to the model

**Status:** accepted (Phase 4)

## Context
Model output can cite lines that don't exist or quote code that isn't there.

## Decision
Every finding must carry evidence references: path, line, side of the change and exact text.
Code checks each one against the repository before and after the Review agent. A finding with
no matching reference is removed and listed with the reason.

## Consequences
- Reports never contain uncited claims, whichever model wrote them.
- Correct findings with sloppy quotes are lost; the removed list makes that visible.
