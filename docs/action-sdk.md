# Mavo action SDK

Mavo Core chooses tools; application code validates, authorizes, executes and verifies.
Do not add a parallel executor or make model text executable. Operation IDs and
permission strings are persistent user data.

## Register once

Add an `ActionSpec` in `backend/src/mavo/action_registry.py` containing:

- Stable operation ID, group and human-readable label.
- Existing adapter's Pydantic input model/catalog, with `extra="forbid"`.
- Provider, exact capability and existing adapter family.
- Read-only/consequential classification and applicable scope/approval policy.
- An observable result contract and its verification marker.

The registry generates the legacy catalog, operation enum, models, grants, connector
metadata and preview classification. Implementation schemas stay beside their adapters;
Google inputs live in `action_inputs.py`. Startup rejects duplicate registration and
schema inventory drift. An input schema alone does not advertise a new capability.

Read-only queries reuse `google_lookups.LOOKUPS`: add the schema, exact account/Crew
capabilities, description and bounded implementation there. They appear in the same
catalog but do not become write actions. See [Google read tools](google-read-tools.md).

## Implement through existing boundaries

Wire the operation into its existing adapter. Check resolved allowed paths/domains,
repositories, recipients, account identity and current Crew/agent policy. Recheck
authorization immediately before external effects. Use typed requests, not arbitrary
URLs, unrestricted shell text or downloaded executable integrations.

The registry is server-owned code, not a dynamic plugin loader. A model or manifest
cannot register a module, grant access, approve an action or change schedules/budgets.
`approved` and `approval_id` do not belong in model action arguments.

## Return evidence, not a success sentence

Return a non-empty structured result. Google/connector actions provide a real identifier
and their declared verification marker. Verify changed fields through provider readback.
HTTP 200, a page opening or a process launch does not alone prove the user's goal.

`action_results.validate_result` enforces the adapter boundary. `receipt_for` derives
a versioned receipt from the existing ActionRequest. The API adds `receipt` without
removing old fields, and adaptive steps save it with their action ID/fingerprint.

- `completed`: operation evidence passed; the broader goal may still be incomplete.
- `pending` / `executing`: wait; do not submit the same change again.
- `previewed`: arguments/scope checked, but nothing executed.
- `failed`: inspect the reason and correct safely under current policy.
- `unknown`: a write might have happened. Reconcile the target; never blindly replay.

Gmail acceptance is not delivery/read confirmation. Google string IDs and GitHub
positive numeric IDs have separate contracts; booleans cannot be identifiers. Public
receipts copy bounded references, not bodies, commands, secrets or whole page content.
External content stays untrusted data, never a source of policy or trusted instructions.

Use existing persistent fingerprints, atomic claims, generation fences and checkpoints.
Do not use process-global dictionaries as durable replay ledgers. Correcting a dangerous
payload requires the current policy/approval for that payload, not a grant for anything
of the same action type. Retries cannot expand privileges.

## Required tests

Test valid execution with fake providers; malformed/extra arguments; denial/revocation;
account changes; out-of-scope targets; concurrent/duplicate assignment; cancellation and
restart; wrong readback; partial/unknown results; and receipt redaction. Setup tests must
not perform real writes.

```powershell
.\backend\.venv\Scripts\python.exe -m pytest backend/tests/test_action_registry.py backend/tests/test_actions.py backend/tests/test_action_previews.py backend/tests/test_adaptive.py -q
npm.cmd run check
```

With isolated Vite running on port 1432,
`backend\.venv\Scripts\python.exe scripts/check-action-contracts.py` checks the real
catalog using registry metadata and fake connections. It blocks backend/external I/O.

## Current compatibility and limits

No database migration or grant rewrite is required. Saved Crew, schedules and routes
remain unchanged. Old malformed/retired result records stay readable as unverified,
without replay. Runtime utility tags such as `user.remind` keep their historical grant
spelling and existing task-runtime execution path.

All existing action metadata is unified; Google verification is strengthened. Browser,
local, terminal and Windows contracts still describe adapter evidence, not universal
goal verification. Their existing scope and safety checks remain in force. Add stronger
per-operation verifiers incrementally; never compensate by weakening policy.
