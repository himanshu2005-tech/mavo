# Conversation-bound Crew setup

Status: accepted

## Problem

Rooms uses ChatPage's compact (`docked`) header. That flag also suppressed the
right-hand Crew setup pane. Above 1100px the stylesheet hid the inline fallback,
so a saved draft appeared in the left rail but neither setup view was visible.
A single-element `planning_crew_ids` binding without `planning_crew_id` was also
discarded by the previous selection expression.

## Decision

Separate header density from setup placement. General chat uses adaptive setup:
the existing right-hand pane at 1100px and above, and the existing inline card
below. The map's narrow chat dock explicitly chooses inline setup at any window
size. A media-query listener handles window resizing and is removed on unmount.
Only one setup card tree mounts, preventing hidden duplicate components from
issuing the same automatic workflow-generation request.

Resolve Crew by the active conversation's stable legacy and array bindings,
deduplicating IDs and omitting removed Crew. Explicit refinement selects only
its target. Do not fall back to an unrelated recently created Crew. Existing
store updates provide the current configuration; retain CrewSetupCard's
configuration-key remount so its controls follow saved refinements.

Draft controls remain open even when the proposal phase is `ready`; that phase
does not activate a Crew. Setup questions still precede permissions. Existing
authorization, testing and activation handlers are unchanged. No database
migration, account change or real Crew activation is involved.

## Verification

`npm run check` exercises binding and component regressions and builds TypeScript.
With an isolated Vite server on port 1432, run
`backend\.venv\Scripts\python.exe scripts/check-chat-setup.py`.
It covers both themes, five window sizes, array-only binding, live draft changes,
permission visibility, conversation isolation, removed drafts and live resizing.
It fences all backend and external requests and verifies no unexpected mocked
API operations or Crew activation. Existing map and chat-history browser checks
guard the compact dock and popover layouts.
