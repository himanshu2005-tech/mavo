# ADR 0042: Interruptible interface motion and user controls

Date: 2026-11-16
Status: Accepted

## Decision

Use one local preference and MotionProvider for the main UI, onboarding, dialogs and
native overlay windows. Default to subtle, quick feedback; always respect Windows
reduced motion. Settings exposes Subtle/Off, Quick/Calm timing, typing feedback and
assistant-reply reveal. Preferences are schema-normalized, bounded, stored under
`mavo-motion-v1`, and synchronized across windows. Storage failure is reported while
the in-memory choice remains usable. No account, provider or backend is involved.

The chat composer's existing visual mirror can softly form directly inserted letters.
It animates only a small insertion range, expanded to whole graphemes and positioned
using the native caret (including repeated characters). Existing text remains still.
Completed spans return to plain text to preserve kerning. Paste, history operations,
IME composition and contextual scripts use ordinary rendering. The textarea itself
is never replaced or delayed; Typing feedback Off and reduced motion disable this
presentation effect. No draft text is added to persisted motion preferences.

Animate feedback, not authorization or execution. Focus, presses, selections, native
disclosures, messages and panels share short timings. Remove delayed/staggered page
entrances. Room navigation mounts the new pane immediately instead of waiting for an
exit animation; exiting panes are inert and hidden to assistive technology. Motion
Off skips Motion-library animation, finishes in-flight browser animation, stops CSS
motion, disables animated scroll and removes SVG motion markers. Static task states
remain visible; graph traffic is never fabricated.

Typing feedback is a delegated passive input listener. It marks only an input/container
with a transient boolean, cleared after 280ms of inactivity or blur. It never reads,
stores, sends or logs a field value, cancels an event, changes a selection, or delays
the controlled input update. Credential and non-text inputs are excluded. The main
workspace subscribes only to the state it uses, so chat keystrokes no longer rerender
the graph and every rail orb. Assistant reveal can be disabled instantly; hidden
windows do not wait for a throttled animation frame to expose the full reply.

Use a single accessible composer focus boundary rather than the browser's additional
inner textarea rectangle. Independent CSS scale for presses does not replace the
position transforms used by graph nodes.

## Verification and boundaries

`npm run check` covers the frontend tests and production build. With isolated Vite on
1432, `backend\.venv\Scripts\python.exe scripts/check-interface-motion.py` uses the
real UI against fake API functions, aborting backend/external requests. It checks native
typing, selection, undo/redo, IME, focus, feedback, next-frame room navigation, inert
exits, controls, immediate replies, Off, persistence, cross-window synchronization and
live Windows preference changes. The existing workspace QA also covers ten
theme/window combinations, long inputs, keyboard mentions and 100 agents.

These are UI fixture tests, not live provider/agent verification or a universal frame
rate guarantee. Existing bundle-size warnings remain. No scheduler, permission,
execution budget, model route, account data, database schema or download-site behavior
changes. Cloud inference and real actions still follow their existing policies.
