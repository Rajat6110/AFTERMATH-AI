# 4. Generated tests run only after approval, in a locked-down container

**Status:** accepted (Phase 4)

## Context
Generated tests are code written by a model against someone's repository.

## Decision
Nothing runs until a person clicks *Approve & run*, and the runner itself refuses unapproved
tests. Runs use Docker with no network, read-only filesystems, CPU, memory and process limits,
a non-root user, a timeout, and secret files removed. Only the dependency image build has
network access.

## Consequences
- Running tests needs a host with Docker, so free hosting tiers can't run them.
- Each test runs before and after the change, so its verdict (catches, guards, new, broken) is
  measured rather than claimed.
