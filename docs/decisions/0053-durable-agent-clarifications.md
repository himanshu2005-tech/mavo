# 0053: Durable agent clarification and honest reply state

Status: accepted

## Context

Mavo already has durable task/step questions and guarded-worker questions in
`CrewInstance.observation.desk_asks`, backed by reminder alerts. Keep these existing
lifecycles rather than adding another question service. Calendar/task-only scheduled
work must be able to ask a question even without an email item or direct chat request.

## Decision

- Guarded workers ask concise questions for essential user-only facts and decisions,
  after using authorized sources where appropriate. Model validation and budget
  failures are not questions the user must solve.
- Persist the question and alert transactionally, including its Crew generation,
  originating run, item/request and stable work key. Resume with that work key and
  the exact saved answer, including after the UI closes or database sessions reopen.
- Serialize updates to each Crew's bounded question map and guarded-worker memory
  using a no-op owner-row update. Concurrent questions, replies and worker checkpoints
  cannot overwrite one another through this path.
- Deduplicate repeated pending questions. Retire replaced unanswered alerts, retain
  answered-but-unconsumed entries, and refuse excess questions explicitly instead of
  silently dropping pending input. Cancelled/stale source runs cannot publish questions.
- Reject blank, oversized, duplicate, cancelled and stale-generation replies. Paused
  Crew may store a valid answer, but answering does not start them. Legacy entries
  without a generation remain compatible.
- UI reply controls correlate responses to the exact question or run/step. They
  guard double submissions, preserve drafts on transient failures, allow reload,
  and support `needs_you` tasks. A 404/409 is a stale/closed question, not proof that
  the submitted answer was accepted. Late responses cannot acknowledge a new card.
- Questions remain distinct from capability grants and action approvals. A free-text
  answer never changes resource permissions or authorizes an arbitrary operation.

## Verification and limits

Use temporary database/fake-model tests in `test_question_reliability.py`, alongside
the existing desk/task/Telegram suites. `scripts/check-question-reliability.py` tests
the real reply components with isolated API fixtures in both themes and three sizes.
It blocks backend/external I/O and uses no provider credits or saved user accounts.

No migration is required; the generation/work-key metadata is additive JSON. This
does not guarantee model judgment or change existing action policies. General tasks
retain their existing task-event recovery; guarded-worker answers retain the existing
Crew scheduler wake-up path. Desktop delivery still requires notification access and
an awake, running local runtime. Restart the backend after deploying these changes.
