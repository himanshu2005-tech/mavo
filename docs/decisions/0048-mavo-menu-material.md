# 0048 — Mavo menu material

Status: accepted, 17 November 2026.

## Decision

Use one Mavo-specific menu treatment: neutral smoke glass, nearly square corners
(4px outer, 2px rows), text-only selection and short entrance/exit motion.
Updated after visual feedback: remove the folded corner, rotating caret and
diamond selection ornaments. Selected rows use tonal fill and text weight;
native selected state and keyboard behavior remain intact. The editable model
field has a small text "Models" control rather than a chevron. The chat-expiry
control has no decorative clock and omits its loading option once loaded.
`src/dropdowns.css` covers single-choice selects throughout the desktop, plus
history, mention and model suggestion menus. Light mode uses a darker selection
accent. Solid material, OS reduced transparency/motion and forced colors remain
supported. Menus scroll within viewport bounds instead of expanding the page.

Preserve actual `<select>` elements and their handlers. Current Chromium/WebView2
can style their real top-layer pickers using `appearance: base-select`; this keeps
labels, form validation, keyboard/type-ahead selection and permission decisions in
their existing paths. No hidden event adapters, selector replacements or permission
logic are introduced. Multiple-select/listbox controls are not dropdowns and are
not opted in. Older engines retain a functional native picker as a fallback.

The editable model field uses ModelInput rather than the browser's unstyleable
datalist. Suggestions are existing provider-discovered IDs, not new network calls.
They are filtered and bounded to 100 visible entries, while any custom model ID
can still be entered. Its real input retains form validation and serialization.
The floating list is viewport-positioned, supports arrows/Enter/Escape/Tab, and
does not submit a form when Enter selects a suggestion. External names remain
React text, never executable HTML. The general Mavo Core routing policy is unchanged.

Member-card keyboard activation is limited to the card itself: using a nested model
selector must not activate that agent's card. Upstream Crew selection is also tested.

## Chat/Updates control

The map chat uses flat text tabs with a single subtle selected fill. Do not layer
a rounded segmented wrapper and an inset underline: the legacy Calm underline
rule applies only to library categories, not these tabs. Click targets remain at
least 34px high, with a keyboard-only focus outline and roving tab stops.
Left/Right and Home/End switch the view and restore focus after its header remounts.
`scripts/check-map-style.py` checks both tab states, focus, clean styles and bounds
in both themes at five window sizes, alongside map interactions.

## Verification

`npm run check` covers TypeScript/build and component/unit tests. With an isolated
Vite server on loopback port 1432, run
`backend\.venv\Scripts\python.exe scripts/check-dropdowns.py`.
The browser fixture exercises themed/responsive menus, action selection, long route
lists, disabled controls, free-form model entry, required validation, edge placement,
keyboard isolation, and accessibility modes. It blocks real account/API requests.
Existing chat history and room UI checks remain relevant. No database migration or
credentials are needed for these tests.

Implementation references: Chromium's official
[branded select guide](https://developer.chrome.com/docs/modern-web-guidance/guides/forms/branded-select-styling)
and [animated picker guide](https://developer.chrome.com/docs/modern-web-guidance/guides/forms/animated-select-picker).
