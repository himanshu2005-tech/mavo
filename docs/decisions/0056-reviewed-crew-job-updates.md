# 0056 — Scope, capability and schedule review inside Crew chat

Status: accepted, 2026-11-17.

## Problem

The Crew chat classifier could save a daily time while rejecting the other half
of a request (such as writing the generated plan to Calendar). Users had no single
place to approve the new job, member restrictions and action policy together.

## Implementation

The existing classifier/model route can return a typed UpdateSuggestion. It contains
complete instructions, exact capability/operation IDs and optional daily time or
interval. AgentSpec and the authoritative action registry reject unsupported names.
Suggestions never grant access, execute tools or claim that a setting was saved.

The existing room message references an account-local WorkspaceSetting proposal.
No new database migration or separate executor is introduced. The chat card first
asks **Once** or **Every time**, then shows the actual required account scopes,
specialists and existing Actions controls. Google consent, Crew access and enabled
operation policies are separate prerequisites. Workspace-wide denials still win.
Missing account consent links to Resources; no model-written error text becomes a
permission control.

**Update Crew** rechecks provider consent, workspace policy, configuration version,
active executions, requested grants, action ownership and input schemas in one
database transaction. It reuses ConfigurationEdit and set_composition. It cannot
grant unrelated capabilities or enable an unrelated action. The worker runtime
continues checking current permissions before executing; dangerous operations retain
their specific confirmation requirements. Saving itself performs no external writes.

Every time saves the new instructions and actual scheduler values. A daily time uses
the computer's local timezone. Switching to an interval clears the old clock and
weekday restrictions. Derived recipes and old verification flags are invalidated.
Run now remains an explicit, separate user action.

Once uses a next-run ConfigurationEdit (24-hour expiry), preserving the recurring
prompt and schedule. The card explicitly states that approved capability/action
access remains saved for this Crew until revoked. It does not misrepresent this as
task-expiring access. Existing multi-member roles are preserved for Once. A legacy
single-member Crew must first save its proposed specialist upgrade with Every time;
the card explains this instead of silently persisting temporary membership.

AI Crew proposals with a composition use at least two useful specialists, adding an
outcome/evidence reviewer when only one was proposed. Planning and writing updates
separate planning from execution. Existing multi-member identities and dependencies
are retained. Multi-member Crew execute their assigned DAG rather than being silently
collapsed into a single-owner recipe. Plain deterministic reminders and device
monitors retain their single zero-model worker. No extra OS/model process is created.

Pending update cards survive chat expiry. Deleting their Crew removes the proposals.
The saved Crew, instructions, schedule and access are independent of its original
Core conversation. Deleting that conversation does not disable the agent chat or
its ability to refine configuration. Legacy preference classifier responses are
adapted into reviewed proposals, not silently persisted or run immediately.
Concurrent duplicate saves cannot apply a configuration twice. Busy or stale Crew
updates fail clearly and must be reviewed again rather than interrupting live work.

## Verification and limits

Backend tests cover typed compound requests, durable cards, consent denial, exact
grants, separate action policies, cross-Crew rejection, stale versions, once versus
persistent scope, real scheduling, interval conversion, deletion and chat expiry.
A two-specialist task runs through the real worker runtime with fake model responses;
it does not call a live provider or change Google data. Existing Calendar/Gmail
first-run preview tests now include the additional outcome review and still assert
that no live write occurs.

Frontend unit tests and the network-fenced `scripts/check-crew-updates.py` cover
scope-first rendering, explicit permission controls, provider blockers, save results,
and dark/light layouts at 1440, 768 and 360 pixels. These do not constitute real-account
Google integration verification. Models may still produce invalid or incomplete
suggestions; those are rejected without activating a change. Fixed routine settings
and arbitrary membership redesign remain in their existing dedicated editors.
