# 0058: Producers consume inputs; critics review completed proposals

## Failure observed

Core designed a daily planner as a context reader followed by a calendar/task
writer whose `reviews` field pointed to the reader. `reviews` invokes the runtime's
review protocol: the writer was told to critique the briefing rather than build
the plan. It repeatedly asked for a missing revised artifact. After the bounded
review failed, the run was misleadingly recorded as completed and its reader's
briefing appeared as the result.

A separate context-size bug truncated the entire assignment at 3900 characters.
Long upstream briefings could remove correction notes appended after them.

## Changes

- A review-only agent may use supported read tools but cannot carry modifying
  operations or write/send/modify grants. Structured validation rejects the
  producer-as-reviewer design, using Core's existing bounded plan-repair path.
  Resumed review assignments also validate their current agent definition before
  inference or tools.
- Core's design instructions distinguish `depends_on` from `reviews`, show the
  reader -> planner/executor -> critic pattern, and cover realistic remaining-day
  planning with the user's health priorities. Safe flexible defaults are stated;
  material uncertainties are clarified, not invented.
- The design critic receives stable keys, dependencies, instructions, capabilities
  and completion criteria, not only display names. Its JSON is no longer sliced
  into a potentially incomplete graph.
- The runtime critic is explicitly told it reviews held proposals before release,
  not already executed account changes. Existing `with_actions` handoffs include
  human-readable action details. A separate application-record packet includes all
  active proposed operations and exact arguments even if the prose handoff is
  clipped; oversized packets block release instead of approving unseen changes.
- Bounded input artifacts are appended separately from the bounded assignment
  brief, retaining correction notes after long source summaries.
- Exhausted review corrections are failed runs with preserved work and a specific
  error, not successful objective completions. Failed reviews do not acknowledge
  source items or replace the last successful Crew checkpoint. Existing capped
  failure backoff and action idempotency remain in force.
- A passing critic is not an execution receipt. If any released action remains
  uncompleted (for example after revocation or an action-level approval gate), the
  task is blocked with its receipts retained, not reported as completed.

## Compatibility and existing data

No database migration, grant expansion or historical-result rewrite is needed.
Existing valid designs retain their identities and execution paths. Malformed
legacy roles must be corrected before execution, not silently reinterpreted.
`scripts/repair-review-design.py --apply --crew-id <id>` explicitly repairs that
specific error through the versioned configuration API, retaining existing agent
keys, routes, schedules, permissions and cycle budget. It adds only a restricted
read-only critic and does not run the Crew. An active assignment is not interrupted.

## Verification and limits

`test_daily_planner_critics.py` covers bounded Core plan repair, legacy correction,
and production-runtime reader/writer/critic flows: pass, one correction followed
by pass, and exhausted corrections. Calendar/Tasks HTTP and model output are
fixtures. Tests check held writes, corrected arguments, no writes on rejection,
honest failure status, retained schedule, and correction context after a long
briefing. Existing permission-revocation and restart tests remain applicable.

This is not a guarantee of arbitrary model reasoning. A genuinely unsupported,
ambiguous or invalid plan can still stop safely. No live account changes are
performed simply to validate a design.
