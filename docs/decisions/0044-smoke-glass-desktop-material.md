# ADR 0044: Smoke-glass desktop material

Date: 2026-11-16
Status: Accepted

## Decision

Integrate Glassy UI's MIT-licensed CSS material, pinned at
`c9972b87226ec45c3ae43885b5dda023635dbd8b`, while retaining Mavo's React/native
controls and behavior. The complete upstream stylesheet is vendored unchanged
under `src/vendor/glassyui`, with its license and provenance. It is imported by
`src/glass.css` after the existing application styles in both desktop and preview
entry points. No external CDN, new runtime dependency, Pro template, shader,
pointer-following effect, or dynamically downloaded component is required.

Use upstream `lg-glass-surface` on the header. The adaptation defines Mavo's
neutral black/white palettes with the existing violet accent, subdued top sheen, hairline edges, restrained depth,
rounded controls and coherent surface hierarchy across chat/rooms, setup,
settings, actions, resources, onboarding, dialogs and native widgets. Weather and
location use compact icon controls rather than large decorative illustrations.
The Crew/member glyphs, status semantics and graph interactions remain intact.

The application mark is a shared folded-M vector with a violet core. Header,
onboarding, startup and desktop-button views use the same geometry as
`src-tauri/icons/mavo.svg`. Generate native assets with
`node node_modules/@tauri-apps/cli/tauri.js icon src-tauri/icons/mavo.svg`.
The native tray reuses the compiled application icon rather than a separate old
bitmap. Native icons require rebuilding/restarting the desktop; Windows can cache
installed shortcut/taskbar icons. UI color changes do not reset theme preferences.

Use blur only on a bounded number of navigation, floating panels and top-level
preference cards. Repeated library entries and map nodes have inexpensive backgrounds.
Never apply backdrop filters to hundreds of graph nodes. Material rendering is
CSS frost inside the WebView, not a claim of native Windows desktop refraction.
The existing bundle-size warnings remain; the pinned upstream CSS adds about
20KB gzip to the stylesheet, without adding JavaScript optics or dependencies.

## Preferences and accessibility

### Borderless ribbon treatment

Decorative panel/control outlines are transparent; hierarchy comes from tonal
fills, spacing and soft outer shadows. Keyboard focus outlines, warning cues,
selected graph-node outlines and real relationship edges remain meaningful.
Increased contrast and forced colors restore essential control boundaries.

GlassBackdrop draws a fixed, authored violet ribbon and a thin curved thread
behind the workspace, sheets, onboarding and startup. Its center mask attenuates
artwork beneath the reading area; light mode uses a lower opacity. The layer is
decorative, aria-hidden, non-interactive and uses unique gradient/mask IDs. It
never randomizes on keystrokes, claims model activity, animates indefinitely,
loads a remote image or runs a canvas/filter. Solid, reduced transparency,
increased contrast and forced colors hide it. Native overlay backgrounds remain
transparent and do not receive a viewport-sized wallpaper.

GlassBackdrop tests cover fixed geometry, accessible decoration and unique IDs
when a sheet is open. Browser QA also checks non-interference with pointer events,
borderless workspace/composer chrome and wallpaper suppression in Solid mode.

### One-time ribbon entrance

Updated by [ADR 0051](0051-shared-startup-entrance.md): startup, onboarding and
Home share one left-to-right reveal, rather than restarting per mounted scene.
The line draws over 2.2 seconds (Quick) or 3 seconds (Calm), then glass surfaces
follow in bounded, non-overlapping slots. These are decorative animation timings,
never execution or navigation delays. The mask/geometry remains fixed; ordinary
React updates, keystrokes and model events do not replay the scene.

`useSceneEntrance` owns a short-lived host flag, removes it after the last panel's
animation-end event, and has a bounded fallback for missing CSS/suspended rendering.
It does not set React state per frame. Pointer intent, keyboard input or focus
settles the whole scene before normal controls handle the interaction. It reads
no key or input value, prevents no event, and never makes a surface inert.
Only opacity animates on panels: no ancestor transform/filter can change the
containing block of fixed dialogs. All listeners/subscriptions/timers are cleaned
up on unmount. Quick/Calm is captured at the start, not changed mid-entrance.

Off, Solid, OS reduced motion, hidden windows, accessibility preferences and
already-focused scenes skip the entrance. Switching Off/Solid mid-entrance or
hiding the document completes it immediately. Re-enabling motion does not replay
an existing scene. Panel tint is reduced to 68% dark/72% light; floating permission
and notification surfaces retain their denser backing.

`scripts/check-ribbon-entrance.py` verifies actual computed clipping/opacity at
several timeline positions, completion, non-replay, native typing, focus/pointer
interruption and live preference changes in isolated Chromium. Pure timing/policy
tests and existing input, layout, material and accessibility QA remain required.

One Mavo preference owns Glass/Solid (`mavo-material-v1`) in Settings. It is
independent of theme, motion, provider, account and permission policy. Persisted
selection restores at startup and synchronizes between desktop windows. Missing
or invalid values select Glass; storage failures are shown without preventing a
change in the current window. The browser's reduced-transparency preference wins
over Glass and does not overwrite the saved choice. The same decision sets the
upstream `data-lg-reduce-transparency` guard. Theme updates also synchronize
`data-lg-theme`, without introducing a second theme provider.

Solid mode, reduced transparency, increased contrast, forced colors, unsupported
backdrop filters and reduced motion retain readable usable surfaces. Existing
motion preferences still own animations and native input remains immediate. No
new animation, backdrop, or containment may clip menus, focus, dialogs, notices or
the compact desktop widget's scroll area. Overlay root backgrounds stay
transparent; reports and controls remain inside their native-window bounds.

## Verification and boundaries

Unit tests cover preference validation, restore, persistence failures, listener
cleanup, cross-window updates and OS precedence. `npm run check` verifies all
frontend tests and production type-check/build. `scripts/check-glass-ui.py` mounts
real React pages against isolated read-only fixtures and aborts backend/external
requests. It exercises both themes at five desktop sizes, all workspace pages,
the three onboarding steps, setup/permission controls, dialog cancel, actual
material controls, reload/cross-window persistence, emulated reduced transparency
and scrolling reports in two compact overlay sizes. It also checks palette
contrast, increased contrast and forced-color controls. Screenshots go to `.build`.
Existing workspace, input/motion, Crew-identity and privacy/widget QA also apply.

These are Chromium fixture tests, not live OAuth, provider, Crew execution or
native Windows compositor verification. No account, credential, Crew, scheduler,
permission or database migration is changed. The separate download website and
release/deployment workflow are out of scope.
