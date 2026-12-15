# 5. Every GitHub write is opt-in per repository

**Status:** accepted (Phase 5)

## Context
A tool that comments on pull requests uninvited loses trust quickly.

## Decision
Check runs, review comments and failing on high risk are each off until someone turns them on
for a repository. Review comments are drafted, editable, and posted one per click. Every write
and every webhook delivery is audited.

## Consequences
- Installing the App changes nothing on GitHub until a person opts in.
- The webhook still analyses pull requests, so reports are ready in Aftermath either way.
