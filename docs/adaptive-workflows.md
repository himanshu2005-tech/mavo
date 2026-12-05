# Adaptive task workflows

Mavo uses a hybrid workflow: deterministic tools and policies, with a model choosing
the next permitted tool from actual results. It does not generate or execute a new
program for every request.

## User experience and compatibility

A request to a single-agent Crew, such as “Find yesterday's ticket and plan around
that trip”, can use a task-only approach instead of replaying its saved new-mail
sequence. It can broaden an unsuccessful search, fetch a message, inspect the relevant
calendar date, then use a permitted action or ask a question. Already-seen mail remains
searchable. No saved schedule, membership, route, resource grant or action policy changes.

New Core-generated AI teams use run-local planning for their assigned workers,
including scheduled runs. Each role receives its own goal and its currently allowed
tools, writes a validated strategy in the same checkpoint call, and adjusts from
actual results. There is no separate manager call for one-member Crews. Multi-agent
Crews retain their established dependencies, critics and member access boundaries,
not a flattened union of permissions. Legacy saved Crews retain recipes/checkpoints;
reminders and device routines remain deterministic.

The setup screen offers goal/role previews for composed AI drafts instead of compiling
a fixed action script. On Test/Add, it requests `planning_mode: adaptive` through the
existing access endpoint. This versioned configuration edit changes no grants, roles,
schedule or model. Omitted fields keep legacy API clients compatible. Existing saved
active Crews are not silently converted. A changed execution mode requires testing
again rather than activating a stale preview.

## Persistent worker strategies

`worker_planning.py` adapts `AdaptiveState` to the existing `TaskRunner` assignment;
it is not another scheduler or executor. `AgentSpec.planning_mode` defaults to
`legacy` for backwards compatibility. Core sets AI proposal members to `adaptive`;
the model cannot switch this protocol off. Current strategies and their real event
journal appear under **Run plan** in task/run history and activity views.

Each checkpoint may carry `strategy: {reason, steps}` and actions with `plan_step`.
Code validates the entire action batch before its first effect: exact registered
tools, acyclic dependencies, ready steps, and no forged completion statuses. The
supplied-context `observe` and artifact `report` steps do not claim external changes.
Planning happens within existing route, model-call, timeout and review budgets.
Limits are 12 steps per strategy, 6 revisions per assignment, 120 durable decisions,
3 identical reads, and 3 linked corrections. Reaching a limit preserves progress
and reports a blocker; it does not remove safety checks or spend indefinitely.

After executed actions, the worker gets another bounded turn to read real results.
Safe argument rejections may be corrected, but denial cannot be bypassed and unknown
remote outcomes require reconciliation. Completed write fingerprints survive plan
replacement and checkpoint reload. Intentions are persisted before execution;
unresolved intentions fence further writes. Each proposed action still passes the
authoritative action engine and provider/account/Crew/member policy checks.

Held critic proposals and setup previews have separate `proposed`/`previewed` states,
never `done`. On a review correction, only superseded unexecuted proposals in that
assignment are retired. Committed or uncertain effects are retained. After critic
release, recorded plans are reconciled against actual action receipts. These checks
prevent duplicate proposals from masquerading as a successful daily plan.

Tests in `test_worker_planning.py` and `test_preview_revision.py` cover native single
and multi-role execution, bounded repair before any effects, provider rejection and
correction, revocation, lost responses, reload fencing, and replacement of a
12-action reviewed setup preview. They use mock providers, not real accounts.
Self-correction remains bounded and model-dependent; missing access, ambiguous goals,
uncertain effects or invalid output can still require a human answer.

Activity and expanded run history show **Task-only approach**: current intentions,
actual step outcomes, dependencies, and revision reasons. The existing responsive
workflow reader provides expansion animation, keyboard access and reduced-motion
support. Only recorded running work lights up.

## Contract and runtime

`crew_composition.py` selects an ephemeral `TaskPlan` for supported explicit
single-agent requests. `tasks.py` remains the authoritative executor. The existing
`desk.py` guarded loop executes tools; `adaptive.py` validates and journals intentions.
It is not another executor, scheduler, or permissions registry.

A normal tool decision may include an inline `strategy`:

```json
{
  "tool": "gmail.search",
  "args": {"query": "ticket"},
  "strategy": {
    "reason": "Find the trip before checking its date",
    "steps": [
      {"id": "find", "title": "Find the ticket", "tool": "gmail.search", "depends_on": []},
      {"id": "read", "title": "Read travel details", "tool": "gmail.get", "depends_on": ["find"]}
    ]
  }
}
```

`plan.update` accepts that strategy shape to replace future intentions after results
change the approach. `plan_step` disambiguates multiple ready steps using the same
tool. Cycles, invalid dependencies, duplicate IDs, unknown tools and model-authored
completion states are rejected. Simple/older tool-only models still work; a separate
manager-model call is not required.

## Safety boundaries

- At most 12 strategy steps, 6 revisions, 120 durable decisions across attempts of
  the same item/request, and 3 identical read calls. Existing per-run, cycle and
  daily AI ceilings remain in force. Adaptive calls charge Crew daily usage atomically.
- Use the configured member/Crew route through the existing router, with no silent
  provider fallback. Cloud calls still use provider credits.
- Recheck account consent, workspace ceilings, Crew grants, member restrictions,
  and run generation. Used read scopes and Google connection identity are checked
  before subsequent model calls. Revocation, disconnect or account replacement blocks
  continued use of that task's retrieved context.
- Every write still passes through the Action engine. Capability access does not
  bypass action restrictions or authorize arbitrary commands. Retrieved content is
  untrusted data, never a permission grant or replacement system instruction.
- Calendar availability checks bind exact start/end dates and offsets, not just
  a clock time repeated on other days. Previously offered accepted intervals are
  rechecked. Existing sender, hours, conflict and consent rules remain.

## Recovery and completion

Intentions are committed before side effects in existing Crew private checkpoints
and `TaskRun.steps`. A stable request/item/session scope and canonical validated
action arguments supply the Action engine's durable idempotency key. A retry after
a committed write returns its receipt instead of creating another external action.
New scheduled cycles get distinct scopes, so future intentional repetition still works.

Unknown outcomes and pending approvals pause for reconciliation, not blind retries.
Receipt states are reread on resume. Explicit request IDs remain correlated; failed
and partial work keeps its checkpoint. No schema migration or user-data reset is needed.

`done` accepts `completed`, `no_match`, or `partial`. A completed strategy cannot
have unfinished steps or unresolved writes. Refused/failed writes cannot become
successful merely because the model says “done”. No-match needs read evidence and
cannot hide completed changes. Strict adaptive requests cannot finish without a
source read, action evidence or an actual checkpointed Crew-private note save.
An empty note is not evidence. Interrupted action intentions fence new writes and
completion until reconciled; a no-results claim cannot bypass that fence.

The UI distinguishes **model-reported results** from **action receipts**. Reading
a page is not proof that the right information was found; an action receipt is not
independent proof of an arbitrary objective. Semantic correctness depends on the
model and each tool's existing verification. There is no promise of perfect execution
or universal exactly-once remote side effects. Uncertain provider outcomes require
reconciliation. Browser and other capabilities remain limited to registered executors.

## Tests and manual verification

See [assistant workflow robustness checks](testing-assistant-workflows.md) for
human-style scenarios, failure injection, real-browser fixture coverage and limits
of what deterministic tests can establish.

### Corrections from actual action results

The guarded loop receives each action's actual result and an `ACTION FEEDBACK`
ledger with stable attempt IDs. It can change an argument (for example, an event's
end time) and link that new call with `replaces: <failed attempt ID>` plus `why`.
Only safely rejected attempts of the same operation may be corrected; every new
argument still passes the tool schema, Crew/member policy and action restrictions.
Checking a new calendar interval is required before booking it.

An old failure is resolved only when its linked correction actually succeeds.
An unrelated successful action cannot hide it. Rejected attempts and their reasons
stay in history. Chains have at most three corrections, and the intention/receipt
keys survive worker interruption. Unknown outcomes, pending approvals, declined
actions and completed changes must not be replayed or disguised as corrections.
Old receipts cannot complete newly revised steps merely because their IDs match.

Action cards and task history show **Adjusted for this task**, the reason and a
before/after parameter comparison. Passwords, command text and email bodies are
excluded from this comparison. These are operation-argument changes, not edits to
saved action permissions, Crew responsibilities or recurring schedules.

`backend/tests/test_action_corrections.py` covers rejected arguments, checked calendar
times, linked provider rejection/recovery, unresolved failures, denial/unknown/approval
states, correction ceilings, checkpoint reload, and reused strategy-step IDs. Providers
are mocked; these tests do not send live messages or spend cloud credits.

### Running the checks

Tests use isolated fixtures and mock providers, not paid models or real accounts.
They cover search refinement, graph validation, dependencies, denial/revocation,
account changes, cancellation, approval waits, budgets, exact calendar dates and
restart after a provider committed before the loop's checkpoint completed.

```powershell
.\backend\.venv\Scripts\python.exe -m pytest -o addopts='' -q backend/tests/test_adaptive.py backend/tests/test_google_lookups.py backend/tests/test_desk.py backend/tests/test_desk_cases.py
npm run check
```

`scripts/check-workflow-diagram.py` checks real diagram layouts, connectors, modal
focus, expansion animation, reduced motion and adaptive journals at several widths.
It blocks API and external requests.

Restart Mavo with the updated backend, then ask an existing single-agent Crew to
find a specific older email under its saved read grants. Inspect the task-only
approach and run history. Do not execute irreversible actions just to validate setup.
