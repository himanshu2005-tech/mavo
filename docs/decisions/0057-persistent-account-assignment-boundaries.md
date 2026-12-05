# 0057: Preserve authorized account actions in persistent assignments

## Context

A recurring calendar-planning Crew had approved Calendar/Tasks write grants and
enabled action policies. Its writer nevertheless returned copy-ready entries,
claiming the task could not change accounts. `TaskStep.tidy` applied the
temporary-agent account restriction to every step containing a remote action,
including `kind: crew`. Reloading a persisted plan stripped those actions and
appended a contradictory read-only instruction to the writer's job.

The review then rejected the copy-ready plan after its bounded correction round.
That review rejection was not evidence of missing Google consent. A later manual
instruction followed a different execution path and could write the events.

## Decision

Apply the temporary-agent account restriction only when the step is not a Crew
assignment with a Crew ID. Preserve persistent assignments' registered operations
and instructions across serialization and reloads. This is not authorization:
existing membership, account consent, effective Crew/member grants, action policy,
run generation, review and execution checks remain authoritative.

Do not rewrite historical runs, automatically retry completed writes, or grant
new access to repair a malformed plan. New cycles compile from canonical Crew
configuration; old reports retain their audit history. A checker may still reject
a genuinely invalid plan, and rejection must never be bypassed to force a write.

## Verification

`backend/tests/test_crew_account_assignments.py` covers repeat plan reloads for
Calendar, Tasks and Gmail operations; temporary/unassigned workers retaining
their restrictions; and a production-runtime calendar assignment with passing
review, exhausted correction, or access revoked before release. Model responses
and Google HTTP are fixtures: no user accounts are changed and no credits spent.

