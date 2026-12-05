# ADR 0041: Refine the existing desktop chat workspace

Date: 2026-11-16
Status: Accepted

## Context

The desktop screenshot showed an oversized reading area, a bottom-pinned input far
from the welcome, an underused agent rail and a decorative roaming orb. The user
requested refinement using Impeccable, keeping Mavo's dark product aesthetic.

## Decision

Use the existing Home, Rooms, ChatPage, history, mention and graph components. Scope
the refinement to `.refined-workspace` so native overlays and account/action/resource
permission controls keep their existing behavior. Keep the current system typeface,
black/gray palette, semantic state colors and agent orb identities.

Use a 720px maximum reading/input measure. The genuine empty state places its welcome,
input and non-submitting suggestions together; a conversation returns to a bottom
input and independently scrolling history. Remove decorative roaming from ChatPage;
thinking still corresponds to a pending request. The agent rail has fixed top/bottom
controls, one scrolling middle, saved conversations, genuine empty states and an
explicit keyboard-accessible collapse action. Recent conversation selection uses IDs,
not titles. Connection settings have a named top-bar entry.

Preserve attachments, bounded growing input, stable-ID mentions, saved chat history,
draft setup cards, failures and Chat/Map navigation. Mention menus are bounded to the
viewport; the selected keyboard option scrolls into view. Chat/Map uses roving focus
with arrows and Home/End. No scheduler, model, API, credential or permission behavior
changes are needed; no migration is required.

## Verification

Use `npm run check` for the frontend suite/build. With isolated Vite on port 1432,
`backend\.venv\Scripts\python.exe scripts/check-workspace-refinement.py` renders the
real Home and chat with fixture-only API functions. It checks dark/light at five
desktop window sizes, sidebar/history navigation, suggestions, keyboard mentions,
long input, attachments, loading/offline/pending/error states, a 100-agent rail and
Chat/Map navigation. Network API and external requests are aborted. These fixtures
are never imported into the app entry point and make no model/account requests.

Impeccable 4.9.2's context and polish/Operate/craft guidance were loaded through an
ignored D-drive tooling checkout. No design hook, live-mode server, model integration
or runtime dependency was added. See [the upstream guidance](https://github.com/pbakaus/impeccable).
The download website and its `npm start` launcher are separate and unchanged.
