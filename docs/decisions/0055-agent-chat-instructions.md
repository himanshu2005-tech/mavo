# 0055 — Versioned instructions in the agent's own chat

Status: accepted, 2026-11-17.

## Problem

Changing Crew responsibilities left an old compiled recipe and single-worker role
instructions in place. Recipe dispatch could also skip pending run overrides.
Short chat replies such as “all future runs” lost the preceding request, and a
manual run of an event-triggered Crew could still wait for a new resource event.

## Decision

- Reuse ConfigurationEdit, config_version, existing apply/defer/claim logic, Crew
  identities, durable TaskRun execution, grants, and existing model routes.
- Add authenticated GET/PUT `/crew/{id}/instructions`. Explicit edits contain the
  reviewed prompt, scope, expected version, and stable request ID. No model call is
  needed to save. Extra fields, including permissions, are rejected.
- Persistent edits invalidate derived recipes and their old verification flags.
  A sole member receives the new job without changing identity, route, restrictions
  or memory. Multi-member roles remain intact beneath the new Crew goal.
- Running or waiting-for-input tasks keep their existing setup. Persistent edits
  are deferred until a safe boundary. The newest instruction-only deferred save
  replaces an older unconsumed one; stale versions never overwrite newer settings.
- “Next run only” binds to one subsequent execution, not an in-flight run. It
  expires after 24 hours. It bypasses old recipe replay without changing permanent
  instructions. Existing task policy and capability checks remain authoritative.
- Fence compilation by configuration version and runtime generation so a planner
  finishing after an edit cannot restore a stale recipe.
- Show scoped editing, canonical saved text, deferred status, and Run now inside
  AgentRoom. The editor animates only with motion enabled, respects reduced motion,
  and remains unfocusable while closed. Poll only while an edit is deferred.
- Retain a bounded history of this room in the existing chat classifier. This is
  context, never permission authority. No other Crew's chat is included.
- Run now persists a one-shot manual request consumed with task creation. Event
  triggers are bypassed for that explicit invocation; permissions are not bypassed.

## Compatibility and limitations

No migration, account changes, new provider, or parallel executor. Existing IDs,
configuration history, grants, checkpoints and completed actions are preserved.
Saving instructions does not connect an account or authorize calendar/mail writes.
Fixed reminders and device thresholds still use their deterministic settings.
Prompt edits do not silently change schedules or recompose a multi-agent team.
Starting a stopped agent with Run now also resumes its existing schedule; the UI
states this explicitly. No paid/live external calls are needed for these tests.

## Verification

`backend/tests/test_agent_instructions.py` covers save/retry, scope, deferred updates,
latest-save behavior, stale compilation, one-time claim, manual event-triggered
runs, validation and unchanged grants. Crew-chat tests cover correlated follow-ups.
`scripts/check-agent-instructions.py` exercises the real editor with fake APIs
at 1440, 768 and 360 pixels in dark/light themes, including deferred refresh and
Run now. Network fences reject any live API/provider request.
