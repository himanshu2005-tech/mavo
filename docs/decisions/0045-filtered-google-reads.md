# 0045 — Typed Google lookups and explicit run context

Status: implemented in the developer preview.

## Context

Recurring “new items only” snapshots could answer an explicit ticket lookup with
“Nothing new” without model work. Calendar snapshots covered only the default
forward window. Presentation tags did not expose query arguments, and an explicit
run's original words were not reliably attached to its saved recipe execution.

## Decision

Use `google_lookups.py` as a read-only registry of validated operations. The guarded
tool loop and filtered workflow read steps call the same implementation and existing
GoogleResourcePool transport. Do not put reads into the write-action permission
registry or add a second executor. Include parameter/capability metadata in the
existing tool-tag UI.

Represent explicit requests as bounded, stable-ID entries in Crew observation and
copy one into TaskPlan trigger context. Prefer the existing recipe/task runtime,
not another scheduler. Success consumes only the correlated entry. Explicit reads
do not mutate recurring seen cursors. Use per-request private checkpoints and
retain the request when the guarded agent asks a follow-up question.

Enforce grants at every HTTP call and before evidence is returned, fence account
changes, persist read budgets, expose pagination, and use packaged IANA timezone
data. No migration is needed: existing JSON fields carry additive context. Crew IDs,
permissions, saved workflows and write-action rules remain compatible.

## Boundaries

No live provider or credit-spending verification is implied by fixture tests. The
registry is deliberately finite. It does not enable unsupported Google products,
expand account scopes, remove existing action reviews, or execute live reads inside
simulated setup scenarios. See `docs/google-read-tools.md` for supported fields,
defaults, limitations and test entry points.
