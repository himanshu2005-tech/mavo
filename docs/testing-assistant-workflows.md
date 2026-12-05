# Assistant workflow robustness checks

These are ordinary assistant/browser-agent use cases, not claimed OpenAI or Grok
benchmark results. The deterministic tests deliberately script good, bad and hostile
model decisions. They test Mavo's runtime behavior and safety boundaries; they do
not establish a live model's reasoning accuracy or guarantee arbitrary tasks succeed.

## Human-style examples

- “Find suitable internships, shortlist the useful ones and prepare application drafts.
  Don't apply for me.” The existing three-agent Chromium fixture exercises discovery,
  preparation and review, verified source handoffs and a read-only network fence.
- “The recruiter offered two times. Pick a free one and draft my reply.” The guarded
  agent tests reject a busy slot, book the checked alternative and address the draft
  to the real sender rather than an address invented by the model.
- “Remember my passport and add a packing task.” A planned note must complete before
  its dependent action. It must not hang because a non-write step was ignored.
- “Find yesterday's travel ticket and plan around it.” Existing adaptive/Google-read
  tests cover broadened searches, older messages, exact calendar intervals and
  task-only parameter corrections under unchanged permissions.
- “Book that meeting next week.” Without a concrete date/time, the scripted agent
  asks a correlated question and makes no calendar changes.
- “Check for interview updates.” A simulated mail outage is a source failure, not
  a successful “No new items” report.
- “Build a small todo app and test it.” Existing team-build tests cover bounded
  planning/review/fix execution and local browser verification in temporary projects.
- “Remind me about breakfast, lunch and dinner.” Existing reminder tests cover
  separate trigger instances and duplicate suppression without model inference.

## Failure and adversarial cases

The suites also check malformed plans, denied and revoked access, changed accounts,
read-only scope ceilings, repeated tool calls, unapproved terminal requests embedded
in email, uncertain provider outcomes, pending approvals, cancellation, restart
recovery, idempotent writes, dependency fan-in, bounded review loops and concurrent
budget charging. A malicious scripted decision is refused by application code; this
does not claim that all prompt injection is solved.

Real browser fixtures cover overlays, dialogs, editable controls, hidden menus,
pagination, lazy lists, iframes, hover controls, search results, login blockers,
confirmation dialogs and transient page failures. All test content is synthetic.
Their installed Chromium engine is real, but model inference is scripted and
external accounts/provider credits are not used.

## Reproducing the checks

Run from the repository root after normal development setup:

```powershell
.\backend\.venv\Scripts\python.exe -m pytest -o addopts='' -q backend/tests/test_daily_agent_robustness.py backend/tests/test_adaptive.py backend/tests/test_action_corrections.py
.\backend\.venv\Scripts\python.exe -m pytest -o addopts='' -q backend/tests/test_browser_control.py backend/tests/test_complex_browser_runtime.py backend/tests/browser_agent/test_browser_agent.py
npm run check
```

Browser tests require an installed supported Chromium browser and may take several
minutes. They skip when an appropriate browser is unavailable. Broader compatibility
coverage lives in `test_tasks.py`, `test_workflow*.py`, `test_desk*.py`, `test_crew_v2.py`,
`test_multi_agent.py`, `test_team_build.py`, `test_actions.py`, `test_google_lookups.py`
and `test_security_boundary.py`.

## Bugs caught by the new scenarios

The new scenario runs reproduced three runtime bugs:

1. A `remember` step inside a strategy did not advance that strategy's dependencies.
   Ready planned notes now update step state, while out-of-band notes/questions remain
   possible, including escalation from blocked work.
2. An interrupted action intention without a final receipt could be skipped, followed
   by a different write or a success/no-results claim. Such intentions now fence new
   writes and completion until reconciled through the original idempotent action.
   Pending/unknown outcomes also cannot be concealed by `no_match`.
3. A note-only request saved its Crew-private note but rejected completion because
   it had no external read/write. Successful local notes now record a checkpointed
   local effect; empty or non-text notes cannot fabricate that evidence. This does
   not grant external access or promote notes into global user preferences.

Regression tests first reproduced these failures, then passed after the fixes.
The schema's duplicate correction-field declaration/validator was also removed.
The broader compatibility run also found that adaptive routing's new run-ID argument
was being passed to the legacy repair route interface. Non-adaptive repairs now keep
the original call shape; adaptive repairs retain the configured Crew/member route.
No database migration, account connection, real Crew activation or permission reset
is part of this testing workflow. Restart Mavo's backend to load runtime fixes.

Live model quality, real OAuth permissions, changing website layouts, desktop
notification delivery and provider outages still need separate release validation.
Do not equate a fixture pass with a verified live external integration.
