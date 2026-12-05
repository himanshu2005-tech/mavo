# 0046 — Run-local adaptive strategies over the guarded tool loop

Status: accepted for developer preview

## Context

A new-mail recipe can skip explicit requests about older mail. Fixed read ordering
can prevent a different one-time workflow. Unrestricted generated programs would
bypass Mavo's established policies; another executor would compete for task ownership.

## Decision

Reuse TaskPlan/TaskRunner and `agent.desk`. Add a schema-validated, bounded intention
journal, optionally inline with a tool decision, without an extra manager-model call.
Supported explicit single-agent requests use an ephemeral desk starting plan.
Recurring recipes, deterministic workers and multi-agent dependencies keep their
existing lifecycle authority.

Persist the journal in existing JSON checkpoints. Policies and actual action receipts,
not model prose, govern execution and completion. Stable request/item scopes and
canonical arguments provide retry idempotency. Recheck permissions, account identity,
generation, budgets and unresolved receipts before continuing. Render actual strategy
events through the existing workflow reader.

## Consequences

No migration, data rewrite, permission expansion or schedule edit is required.
Tool-only models remain compatible. Task-local adaptation does not flatten teams or
rewrite permanent configuration; existing runtimes remain responsible for parallelism.

Strict completion deliberately rejects unsupported success and unresolved changes.
Model-reported results remain distinct from operation receipts, not a guarantee of
semantic correctness. Unknown remote outcomes require reconciliation.

Typed task-only action corrections link a rejected attempt to a same-operation
replacement. Only a successful replacement resolves that failure; no blanket reset
of failure history or grants is allowed. Actual receipt state fences correction,
chains are bounded at three, and strategy revisions fence reused step IDs. Argument
diffs use an allowlist that excludes credentials, commands and mail bodies.

See [adaptive workflows](../adaptive-workflows.md) for bounds, contracts and tests.
