# ADR 0043: Compositional living Crew identities

Date: 2026-11-16
Status: Accepted

## Decision

Replace glass-orb avatars with lightweight SVG folded glyphs. An agent's stable
Crew ID and member key determine its geometry, muted hue, and resting rhythm.
Names, array ordering and database member IDs do not change its visual identity.
Drafts use the validated proposed composition; active Crew use actual active
members, excluding retired workers. A legacy single-worker Crew has one fallback
glyph until explicit membership exists. No records are created to render avatars.

A Crew is an assembly of those same member glyphs, joined with quiet seams. One
member is exactly one glyph, without a fictitious manager or enclosing circle.
Two through eight members have bounded layouts matching the current backend
composition limit. Unexpected larger payloads show eight pieces and an overflow
count, rather than rendering unbounded artwork. Seams express membership, not a
claim that messages are being exchanged. Existing actual-event graph edges remain
the communication surface.

Use the shared CrewAvatar across rooms, setup and celebration, graph nodes, panels,
inbox and native quick list. AgentBot remains the single-glyph compatibility API
for individual members, library entries and Mavo Core's neutral monogram.

Idle breathing conveys identity/liveness, not model execution. Only authoritative
worker/run state (or the existing observed-execution hint) enables the quicker
working pulse. Busy parent state does not animate every member of a team as busy.
A single worker may inherit the parent's current execution state. Stopped/paused
parents fence stale member activity; blocked and done retain distinct static
marks. Quiet sidebar rows and dense maps suppress idle motion. Settings Motion Off
and Windows reduced motion always win. No animation delays user input or creates
timers, inference calls, SVG filters, image downloads, or per-avatar subscriptions.

Geometry/hue are deterministic, not a guarantee of collision-free colors or a
universal frame-rate guarantee. Textual role names/status remain authoritative
and accessible; color and animation are supplementary. Avatars are decorative
unless a caller supplies an accessible label. This is a presentation change: no
database migration, provider, scheduler, permission, or user configuration change.

## Verification

Unit tests cover actual/proposed/legacy membership, one through eight agents,
stable identity through draft activation/rename/reorder, retired members, stopped
parent fencing, member-specific work states, bounded malformed oversized payloads,
accessible labels and deterministic geometry over 500 fixture identities.

`scripts/check-crew-identities.py` mounts isolated real React components in installed
Chromium, blocks backend and external requests, checks both themes, 28/40/72px
artwork, matching parent/member seeds, real sidebar/map integration at three window
sizes, Off and reduced motion. Existing workspace and native-input/motion QA also
remain required. These tests do not run live Crew, contact providers, or claim
external task execution was verified.
