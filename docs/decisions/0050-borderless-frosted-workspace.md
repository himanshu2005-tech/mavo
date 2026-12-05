# Borderless frosted workspace

Status: accepted

The shared border tokens are transparent in the normal Mavo material. Permission
fieldsets, chat sidebars, history menus, native select pickers and notices follow
the same treatment as the existing borderless chrome. Tonal fills, spacing and
soft outer shadows establish hierarchy. Preserve focus outlines, native check
states, status indicators and meaningful graph relationships. High-contrast and
forced-color modes retain essential control boundaries.

The main room, map backing and settings sheet now have actual CSS backdrop blur
and a light sheen, not element opacity. A pointer-inert backing pseudo-element
owns the main frost: filtering the scroll container itself would change the
containing block of fixed dialogs and menus. Do not add backdrop filters to each
message, repeated list entry or graph node. The existing static ribbon supplies
the local background; no image downloads, refraction runtime or new dependency
is introduced. Glass remains an in-app WebView effect, not native desktop blur.

Solid, reduced-transparency, high-contrast, forced-color and unsupported-filter
environments receive an opaque backing. Existing material and motion settings
remain authoritative. Destructive primary buttons use an explicit readable
foreground on their muted destructive fill, including hover and forced colors.

Run `npm run check` and, against isolated Vite on loopback port 1432,
`backend\.venv\Scripts\python.exe scripts/check-borderless.py`.
The browser test fences API/external calls and never confirms deletion. It checks
both themes at five sizes, real backdrop styles, borderless setup/menu controls,
normal/hover destructive-label contrast, full-window dialog bounds, keyboard
focus and accessibility fallbacks. Existing glass, dropdown, map and chat-setup
checks cover the surrounding UI. No migration or user-data changes are required.
