# 0059: Review repairs replace setup previews as well as pending proposals

## Failure

The first-run planner proposed a daily schedule. Its critic requested a correction,
so the planner proposed a corrected schedule. `TaskRunner.discard` retired only
`pending` actions; safe setup tests store validated actions as `previewed` instead.
The authoritative action packet therefore contained both versions. The critic
correctly refused to pass what looked like duplicate Calendar/Tasks changes.

## Decision

Use the existing bounded review loop and transactional proposal retirement for both
`pending` and `previewed` effectful actions. Scope retirement to the producing
worker and the current assignment's start time. Keep rejected rows and their
validation results for audit. Never retire completed, executing or uncertain
actions, earlier assignments, other workers' actions or read/helper receipts.

The corrected set is validated and reviewed again under the same saved access and
execution ceilings. Unchanged items in a replacement set remain valid; the normal
worker-generation/idempotency fences still apply. The critic's application-record
packet explicitly distinguishes active proposals from superseded history.

Do not solve a proposal bookkeeping defect by raising model-call limits, skipping
the critic, enabling the draft or granting extra permissions. Automatic correction
is bounded; genuine ambiguity, revoked access or uncertain irreversible effects
still require an honest stop rather than speculative retries.

## Verification

`backend/tests/test_preview_revision.py` runs the actual first-run API and worker
runtime with fake Google HTTP and scripted models. The initial six Calendar plus
six Tasks previews are corrected, including retimed blocks and unchanged tasks.
The second critic sees twelve active actions, not twenty-four. The setup succeeds
after one correction, records only the corrected twelve previews, remains inactive
pending user confirmation and performs no real writes. A separate test checks
idempotent, assignment-scoped retirement and preservation of real/uncertain effects.

No migration or user draft/configuration rewrite is required. A previously failed
test must be rerun with the updated runtime; its failure is not relabeled as a pass.
