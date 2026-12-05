# 0054: Unified action contracts over the existing executor

Status: accepted

## Decision

Adopt Winter's explicit registration and result-contract ideas, not its executor,
XML protocol, global replay ledger or payload approval flags. Keep Mavo's durable
ActionRequest/TaskRun state, Crew/agent restrictions, policy, leases and checkpoints.

`action_registry.py` owns all 58 existing operations and metadata. Frozen specifications
resolve existing typed adapter inputs lazily, avoiding import cycles and catalog import
side effects. Legacy `CATALOG`, `MODELS`, operation enum, connector metadata, grants and
read-only preview lists are generated views. Duplicate registrations and schema inventory
drift fail closed. Google input models move to `action_inputs.py`, re-exported from their
old module. No operation IDs, saved permissions or database columns change.

## Execution and results

- ActionDraft and proposal/execution boundaries validate registry inputs. Model approval
  flags are rejected as extra fields. Existing policies remain authoritative.
- Unique database fingerprints resolve concurrent duplicate proposal races. Existing
  atomic claims and uncertain-outcome handling prevent automatic replay of writes.
- `validate_result` checks results before completion. Google/connector results require
  action-specific verification and real identifiers. GitHub positive numeric IDs and
  Google string IDs are handled separately; booleans cannot become identifiers.
- Calendar/Tasks readback verifies identity, requested fields and times. Description,
  notes and task due dates are checked only when requested, preserving partial updates.
- API views and adaptive step receipts add a versioned receipt derived from persisted
  action state. Only bounded references are copied, never bodies, commands or credentials.
  Provider acknowledgement is not delivery/read confirmation, tool success is not goal
  success, and previews are never execution evidence.
- Unsupported retired operations and incomplete legacy results remain readable as
  unverified audit history. No old action or Crew is reactivated or rewritten.

## Planning and UI

Recipe and guarded-worker tool descriptions use the same result contracts. The existing
tool catalog shows input fields, exact grants, success contracts and recovery behavior.
It is not a grant switch. Existing bounded adaptive replanning, corrections, questions
and permission requests remain the runtime; this does not introduce another orchestrator.

## Verification and limits

Temporary database and mocked provider tests cover inventory, forged approvals, bad
schemas, duplicate assignments, provider-specific IDs, malformed receipts, readback
mismatch and uncertain-write replay. Existing adapter, preview, policy and recovery
tests remain regression gates. Browser UI checks block external/backend requests.

Local/browser/Windows/terminal evidence remains adapter-reported, not universal goal
verification. Their operation-specific safeguards are unchanged. Gmail acceptance is
not proof the recipient read a message. Runtime utility tags such as `user.remind`
retain their historical grant spelling and task-runtime path; they are not Google
HTTP operations. Live provider/account verification is not implied by simulated tests.
More local verifiers can be added incrementally without relaxing policy or replacing
persistence. Restart the backend after deployment; no schema migration is required.
