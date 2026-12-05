# Window-level modal layer

Status: accepted

## Cause and compatibility

The room settings drawer uses backdrop blur and motion. An ordinary fixed
backdrop rendered inside it becomes positioned/clipped relative to that drawer,
so Delete Crew was cut off at the right edge. The earlier main-pane backing fix
did not cover dialogs inside every filtered child. Important width utilities on
chat dialogs also defeated viewport clamping on very narrow windows.

## Decision

Use `ModalPortal` for custom app-wide overlays: Crew delete/discard, Crew edit,
chat rename/delete, natural-language builder and workspace pages. It portals to
document.body, beyond scrolling/filtered/transformed ancestors, without changing
the original content, permission checks or action handlers. Keep nonmodal Crew
inspectors/drawers local to their rooms. Native workflow/privacy readers already
portal to body and use the browser top layer; do not replace them.

The shared layer traps focus in the topmost modal, restores the connected trigger
on close and scopes Escape to the current modal. Busy dialogs block dismissal.
Native top-layer readers and legitimate portaled model/action pickers retain their
own focus behavior. Modal events do not bubble into an underlying drawer/page's
close handler. Action pickers stay above page dialogs. No global body-filter or
ancestor-transform workaround is used.

Backdrop grids have explicit minmax(0,1fr) tracks to avoid intrinsic-width overflow.
Dialog widths/heights clamp to the viewport with responsive gutters and internal
scrolling. Avoid important max-width utilities that defeat this shared bound.
Maintain existing borderless glass, focus indicators, material/accessibility
preferences and small-window controls. No migrations or user-data changes.

## Verification

`npm run check` covers rendering and production compilation. Against isolated
Vite on loopback port 1432, run
`backend\.venv\Scripts\python.exe scripts/check-window-overlays.py`.
It reproduces the real room settings path, not just a standalone dialog, in both
themes at five desktop sizes; also tests a deliberately transformed/blurred host
down to 360x320, nested discard/builder, rename/delete, edit, workflow/privacy
readers, focus/keyboard restoration, busy state and a synthetic action failure.
It never confirms a live deletion and fences API/provider requests. QA host
stacking matches the app instead of placing fixtures above window-level modals.
Existing glass, chat/history, dropdown, map, desktop-alert and motion checks remain
part of regression verification. Native OS dialogs (file chooser and OAuth browser)
are not claimed as automated real-account coverage.
