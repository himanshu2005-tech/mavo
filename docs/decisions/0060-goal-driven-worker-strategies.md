# 0060 — Goal-driven strategies within the existing Crew executor

Status: accepted

## Context

Fixed recurring recipes can fit stable deterministic routines, but cannot anticipate
every email, schedule conflict or provider error. Mavo already has bounded worker
checkpoints, TaskRunner dependencies, critic-held actions and an adaptive Desk loop.
A competing agent scheduler would fragment recovery and permissions.

## Decision

Reuse AdaptiveState as a validated run-local strategy journal for persistent role
assignments. TaskRunner remains authoritative; CrewWorkerRuntime and the action
engine continue executing all work. Strategies accompany ordinary checkpoint calls,
not a separate planning-model process. Exact member tools and existing policies
bound every revision. Whole-batch preflight precedes effects, and receipts—not model
claims—determine action state. Completed writes cannot be replayed by renaming plan
steps. Unknown writes pause for reconciliation. Critic proposals and preview actions
remain distinct from executed changes, including across correction rounds.

New Core AI proposals use adaptive members. Composed AI drafts opt in through the
existing Test/Add setup action, which records a configuration version. Existing
active Crew and API callers without the optional field retain their behavior.
Deterministic reminders/device jobs are unchanged. No tables, migrations, destructive
data changes, additional processes or credentials are required.

## Consequences

Agents can revise remaining intentions from actual results without editing saved
permissions or schedules. Existing route/spending ceilings still apply. More complex
runs may use additional bounded model calls. Strategies are not proof of semantic
correctness: observable tool outcomes, source checks and critics remain necessary.
Failed or uncertain external operations may still require user intervention; there
is no guarantee of perfect models or universally exactly-once remote side effects.
