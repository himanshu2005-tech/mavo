# 0047 — Chat-first run updates, cancellation and expiring conversation text

Status: accepted, 17 November 2026.

## Decision

Keep TaskRunner and CrewWorkerRuntime as the execution authority. Following the
user's layout revision, restore the room's Activity/workflow sidebar and recent-run
controls alongside its conversation; the settings gear opens full agent settings.
Automatic reports and deterministic reminders appear as timestamped update cards;
direct answers remain conversational. Correlate direct answers with durable run IDs
to avoid duplicating their reports within chat. Tools, saved notes and preferences
remain available in the Activity sidebar. Live chat work has an elapsed-time/progress card; diagnostics
and action receipts are collapsed, with native keyboard controls and reduced motion.

“Stop this run” uses the existing authenticated TaskRunner stop endpoint. It fences
further work, cancels pending questions, releases the lease and returns its parent
Crew to its saved schedule. It removes only that explicit queued request so it cannot
immediately replay. Completed external effects cannot be undone by stopping. The
header Stop button continues to pause the entire Crew, including future runs.

Account-local `chat-retention` settings in WorkspaceSetting select 24-hour expiry
(default) or keeping history. No schema migration is required. Clean up on chat
reads, before coordinator turns, and once per minute in the running scheduler.
Expired Message rows and settled room questions are removed. Rebuild the duplicated
coordinator context, update expired titles, and scrub old response/request caches,
leaving idempotency tombstones rather than allowing replay. Do not erase busy chats,
draft setups, pending questions or active tasks. Those expire after settling.

Execution records, reports, action receipts, audit events, saved notes/preferences,
model-provider copies and backups are separate. Expiry is not secure erase or a
promise of deleting data already sent to services. The chat displays recent reports
under the same visibility window without destroying their work-history records.

## Calendar compatibility

Separate flexible work slots from exact fixed events such as departures. The existing
find_free_times helper accepts `kind: fixed_event`, checks the exact offered interval,
and never shifts it to a working-hours alternative. Conflicts, past times, invalid
durations, current calendar reads, account consent and action policies still apply.
An internal exact-interval receipt, not a model argument or plan flag, permits the
guarded executor to distinguish this check from flexible working-hours preferences.
Receipts are run-local; restarts must recheck availability.

For flexible requests with an offered future date but no explicit `from`, alternatives
start on the offered date, not today. A clock colon is never a report-stat delimiter.

## Verification and limitations

Temporary-database tests cover expiry/context/cache consistency, leases and pending
requests, authenticated settings, fixed-time acceptance, conflicts, invalid dates,
forged bypass flags and cancellation. Scripted model tests are not live model-quality
guarantees. Isolated Chromium fixtures cover chat cards, stop controls, retention,
responsive layouts and the existing large graph without real account/API calls.

The room fetches the latest bounded history exposed by existing APIs, not an unbounded
archive. Older activity remains in Activity. Unknown legacy room timestamps are
preserved rather than guessed. Cleanup pauses while Mavo is closed and catches up
on restart/read. Malformed model decisions still fail after bounded repair; field
paths are now retained for diagnosis, without storing raw malformed credentials.
