# Development

Action registry and result contracts: see [the action SDK](docs/action-sdk.md). Run
`backend\.venv\Scripts\python.exe -m pytest backend/tests/test_action_registry.py -q`
for inventory, forged-approval rejection, duplicate assignment, readback and receipt tests.
With isolated Vite on port 1432, `backend\.venv\Scripts\python.exe scripts/check-action-contracts.py`
checks the real catalog at three sizes in both themes, with all backend/external I/O blocked.
On PowerShell installations that block `npm.ps1`, use `npm.cmd run check`; no execution-policy
change is required. These tests use no saved accounts or model credits.

Chat-first rooms and retention are described in
`docs/decisions/0047-chat-first-runs-and-retention.md`. With the isolated Vite preview
running on `127.0.0.1:1432`, run
`backend\.venv\Scripts\python.exe scripts/check-chat-room.py` for stop-run,
retention controls, scheduled updates and responsive room QA. The fixture blocks
account/API calls. Backend regressions are `test_chat_retention.py`,
`test_fixed_calendar.py` and `test_room_stop.py`; they use temporary workspaces.

## Core service lifecycle

Use `.\scripts\start-mavo.ps1` (or `-Restart` to reload code and interrupt active work).
Debug Tauri hosts set `MAVO_DEV_MANAGE_CORE=true` for their Python sidecar. For the
explicit development URL `http://127.0.0.1:8741` only, the sidecar starts Core, checks
readiness, and recovers exits with backoff and a four-attempt ceiling. Check connection
allows another bounded recovery attempt. It never sends model requests while probing
health. `dev.ps1` and direct Tauri development launches receive the same behavior.

Healthy existing Core processes are reused, not stopped. Unknown port owners are
never killed. App shutdown closes only a test/runtime-owned process tree; Windows
job ownership also covers hard host exits. Logs are under ignored
`.build/logs/core-managed-*.log`. Release hosts explicitly disable this convenience
and still require a hosted HTTPS publisher; no shared provider key is bundled.

Chat health refreshes automatically (every two seconds while disconnected, ten
while connected). Explicit Check connection bypasses the health cache. Failed
checks are not negatively cached; health recovery does not replay user messages.
The green header badge describes the **local workspace**, not model availability.

`scripts/check-core-runtime.py` probes the actual local service without inference.
Adding `--live-model` makes exactly one small request with the configured publisher
model/key and spends provider credits. It does not activate Crew or use account
tools; test-owned processes are cleaned up and existing services are left alone.
On 10 November 2026, the real health check and one AIRouter request passed (229
reported tokens). This is connectivity verification, not a guarantee of plan quality.

Deterministic coverage is in `backend/tests/test_dev_core.py`; browser startup,
automatic recovery and forced refresh are checked by `scripts/check-startup.py`.
Set `MAVO_UI_TEST_URL` to use an isolated fixture Vite port instead of 1420.

## Test before adding a Crew

Chat/builder drafts now run a bounded first-run check before activation, calibrating each
specialist's future model-call limit to measured calls + 3 within approved ceilings. Failed
tests remain drafts. See [coverage, budgets and safety limitations](docs/first-run-verification.md).
Read-only tests use actual authorized data/models; automatic tests never send mail or perform
other consequential writes merely to prove setup. Restart with `.\scripts\start-mavo.ps1 -Restart`.

For event-bound inbox triage, confirmed Calendar/Tasks update delivery, supported resource
windows and safe troubleshooting, see [Mail and resource reliability](docs/mail-and-resource-reliability.md).

The same setup preview now covers all registered actions, including Gmail modifications,
terminal/browser/Windows control, file/project changes and GitHub writes. Preview is never
approval to run a script or evidence of a real write. [Coverage and limits](docs/first-run-verification.md).

```powershell
.\backend\.venv\Scripts\python.exe -m pytest backend/tests/test_action_previews.py backend/tests/test_mail_setup_preview.py backend/tests/test_calendar_setup_preview.py backend/tests/test_first_run.py --basetemp=.build/test-action-previews
```

With an isolated Vite server on 1432, run
`.\backend\.venv\Scripts\python.exe scripts/check-crew-setup-ui.py --mixed` for the actual
mixed-action setup/review/enable UI with intercepted fixture APIs. No mail, commands or
paid inference is used by these tests. Omit `--mixed` for the calendar fixture.

## Crew V2

Migration 0020 runs at backend startup. Existing Crew receive one stable logical member without
new jobs or changed running leases. Do not reset the database. Restart with
`.\scripts\dev.ps1 -Restart` when ready to interrupt active work and load the backend changes.
The publisher gateway must also load the updated coordinator protocol when deployed separately.

```powershell
.\backend\.venv\Scripts\python.exe -m pytest backend/tests/test_crew_v2.py backend/tests/test_orchestration.py backend/tests/test_migrations.py
npm run check
```

For the isolated browser check, run Vite on 1432, then set `$env:PYTHONPATH='backend/src'` and run
`.\backend\.venv\Scripts\python.exe scripts/check-orchestration.py`. It uses HTTP fixtures,
never real model credits or accounts. [V2 behavior and release gaps](docs/crew-architecture-v2.md).

## Unified orchestration checks

Restart the desktop with ` .\scripts\dev.ps1 -Restart` after backend/schema changes; it retains
saved data but interrupts active work. Migrations 0018/0019 run at backend startup. Update the
publisher gateway too when deploying the extended coordinator protocol.

Run the isolated regressions with:

```powershell
.\backend\.venv\Scripts\python.exe -m pytest backend/tests/test_orchestration.py backend/tests/test_tasks.py backend/tests/test_lines.py backend/tests/test_crew_workers.py backend/tests/test_migrations.py
npm run check
```

For browser interaction checks, start `node .\node_modules\vite\bin\vite.js --host 127.0.0.1 --port 1432`
in another terminal, then run:

```powershell
$env:PYTHONPATH = 'backend/src'
.\backend\.venv\Scripts\python.exe scripts/check-orchestration.py
.\backend\.venv\Scripts\python.exe scripts/check-connections.py
```

This uses fixture accounts/API responses only and writes its screenshot beneath ignored
`.build/orchestration-check`. It tests keyboard multi-mentions, canonical routing IDs,
concurrent correlated replies, a capability switch and a configuration diff. See
[the implementation and limits](docs/orchestration.md) before testing real providers.

The connection check verifies the zero-Crew case: saved routes and authorized resource
inventory stay visible and inspectable without fabricating agent grants or graph edges.

## Model map regression checks

Home uses radial agent nodes and one grouped Connections box; there is no workflow-board
switch. `scripts/check-model-map.py` checks both themes, resizing, selection, request signals,
and line alignment while the box scrolls or the map zooms. Identity-color unit tests cover
500 Crews plus resources, routes and actions without repeated RGB values in either theme.
Camera tests cover framing 2 through 500 agents. These are not a promise that every color
is perceptually distinguishable or that every label is readable in a dense overview.

Connections use thick solid model-route lines, thin solid resource lines, dashed action
lines, dotted missing-access lines and grey dashed stopped-Crew lines. Selecting a Crew or
connection isolates its links, including routes assigned to active specialist members.
Connection rows show linked-Crew counts; a saved but unassigned connection has no edge.
These are configuration relationships, not claims that a tool or model is executing.

With the isolated Vite server on 1432, run
`backend\.venv\Scripts\python.exe scripts\check-map-links.py` to check actual browser stroke
contrast/widths, keyboard tracing, clickable paths, compact layout, reduced motion and
2/14/100/500-Crew fixtures. Screenshots go to `.build/map-links-check`. This never changes
real accounts, calls models or creates persistent Crew.

Startup regression: with Vite on 1420, run
`backend\.venv\Scripts\python.exe scripts\check-startup.py`. It loads the real application
entry with isolated signed-out and signed-in API fixtures, then blocks the main module to
verify the startup recovery screen. It never signs out the real account. With temporary native
WebView debugging, `node scripts/check-startup-native.mjs` checks that the actual app shows
either login or the workspace, without printing account details. Disable debugging afterward.

Run `npm run check` for frontend tests/type checking/production build, and
`backend\.venv\Scripts\python.exe -m pytest backend` from the repository root for backend
tests. Shared test fixtures use the `tests` package so the same commands also work from backend.

For an isolated browser check, start `npx vite --host 127.0.0.1 --port 1432 --strictPort` in one
terminal, then run `backend\.venv\Scripts\python.exe scripts\check-model-map.py` in another.
It uses synthetic accounts and responses, checks both themes, ordered traces, cloud fallback
controls and reduced motion, and saves screenshots in `.build/model-map-check`. It does not
create real Crew, edit user permissions or spend provider credits. Stop that preview server
after testing. Real route tests from the model panel perform one inference on the selected route.

The browser check also injects run snapshots into an isolated store: no provider lights up
merely because a Crew is enabled, actual requests show progress, and fast completions stay
visible. Startup, palette persistence and reduced motion have separate regression coverage.
Execution feedback stays on the relevant agent node and model route, without a floating
notification stack. Up to three recent execution labels remain readable when zoomed out;
active work has priority, and the camera never follows work automatically.
Dense maps retain faint connection paths and screen-readable countdown dots. Network and
timer controls toggle the layers without changing permissions or schedules. Pending planner
resources and practical-example suggestions use dashed links, not implicit grants; shared
connections retain per-agent pending counts. Browser fixtures cover 100 scheduled agents,
mixed granted/pending access, both toggles, and removing a clock when an agent needs input.

With temporary native WebView debugging enabled, `node scripts/check-native-map.mjs` checks
the real desktop map, loopback health and rejection of anonymous requests without changing
data. `node scripts/check-model-routes.mjs` reports configuration only; add `--live` explicitly
to send one short test on the first saved Ollama and AIRouter routes (billable on cloud).
Disable WebView debugging before leaving the application running.

## Prerequisites

Use Windows PowerShell with Python 3.12+, Node.js 22+, Rust stable-MSVC, WebView2, and Visual Studio Build Tools with the **Desktop development with C++** workload and a Windows 10 or 11 SDK. Ollama is optional when using a cloud provider. Confirm the command-line prerequisites with:

```powershell
py -3.12 --version
node --version
rustc --version
cargo --version
```

## Setup and launch

After Google sign-in, a new local workspace opens Welcome → Providers → Resources. Providers
can be added through the real route form or explicitly skipped; resources remain optional and
denied by default. Progress is saved against the verified account binding, not a browser flag.
Existing completed setup resumes the workspace directly. This is still one owner per local
workspace; it does not allow another account to inherit the previous owner's data.

With Vite on 1432, `backend\.venv\Scripts\python.exe scripts\check-onboarding.py` checks
welcome, real route-form submission with isolated API fixtures, explicit skip, optional resources,
restart/resume, account-specific progress, compact layout, and failure recovery. No actual
accounts, provider credits, location permissions, or connector grants are used in the test.

```powershell
.\scripts\setup.ps1
.\scripts\dev.ps1
```

`setup.ps1` creates `backend/.venv`, installs the backend in editable mode with development tools, and installs locked npm dependencies. `dev.ps1` starts `tauri dev`; Tauri starts and stops FastAPI itself.

If Windows reports `failed to remove ... mavo.exe: Access is denied`, an earlier development instance may still be running. Closing the window hides Mavo; use **Quit** from its tray/desktop button. Alternatively run `.\scripts\dev.ps1 -Restart` to stop only development instances whose executable belongs to this exact project, then rebuild. This interrupts active work but does not delete saved data. Without `-Restart`, the launcher detects the running instance and explains the conflict before starting Vite or Cargo. It never stops unrelated Mavo installations.

Mavo has no account or sign-in: the local API token held by the desktop host is the only gate. First-use setup asks for a Mavo Core model, an optional separate agents model, and a few questions. With Vite on 1432, `scripts/check-setup-flow.py` runs that setup end to end against the real backend and UI with a temporary workspace and a fake local model server (no keys or credits).

For browser-only UI work, run `npm run dev`. Without Tauri, the interface honestly reports the backend as unavailable. A manually started backend can be connected for development by setting `VITE_MAVO_API_URL` and `VITE_MAVO_API_TOKEN` before starting Vite.

## Checks

`node scripts/check-contrast-ui.mjs` verifies visible text contrast and normal/compact layouts across all eight pages, expanded Google access, Crew creation, route forms, and action settings using temporary WebView debugging. Its action-save check intercepts the request before changing real policy and checks that server-owned `revision` metadata is omitted. `scripts/check-resources-ui.mjs` likewise intercepts consent/logout and checks separate Gmail/Calendar/Tasks capability controls without opening Google or changing the account.

```powershell
.\scripts\check.ps1
```

Or individually:

```powershell
backend\.venv\Scripts\python.exe -m ruff check backend
backend\.venv\Scripts\python.exe -m pytest backend
npm run test
npm run build
cargo check --manifest-path src-tauri\Cargo.toml
npm audit --audit-level=moderate
```

Backend tests use temporary SQLite databases and an HTTP-level Ollama mock. They do not fake production runtime behavior; the mock verifies the provider contract without requiring a developer's local model.

`backend/tests/test_automation_matrix.py` creates disposable Crew through real API endpoints and exercises all three device-report modes with notifications on/off; enabling and revoke/regrant transitions; stop/delete/pause/revocation during a blocked OS read; repeated counters; restart baselines; network/timeout/malformed model output; and fair, bounded scheduler concurrency. It uses controlled fault fixtures rather than touching personal accounts, filling drives, or disabling real networking. Delivery baselines are distinct from physical alert hysteresis: an unauthorized read must not count as a delivered warning. Revocation immediately cancels queued Crew updates, even if no delivery poll occurs before reauthorization.

## Live AIRouter verification

For a smaller everyday-Crew evaluation, see [Daily-agent behavior checks](docs/daily-agent-testing.md).
`backend\.venv\Scripts\python.exe scripts\check-daily-agents.py --simulate` exercises news,
agenda and inbox workflows without credentials or network. `--live-airouter --max-calls 6`
opts into billed inference with one shared hard request ceiling and synthetic account data.
The live and simulated reports are separate; passing fixture tests is not live-provider verification.

For real Chromium controls, verified browser-to-agent handoffs, an eight-agent review/fix
stress test and a shared live-call ceiling, see [Complex browser and Crew checks](docs/complex-agent-testing.md).
The zero-cost entry point is `backend\.venv\Scripts\python.exe scripts\check-complex-crew.py --simulate`.

Account providers are not model providers. See [docs/providers/README.md](docs/providers/README.md) and [one-time GitHub App registration](docs/github-app-setup.md). `backend/tests/test_github_auth.py` covers native device authorization, repository selection, token refresh, provider failures, cancellation, account mismatch and Crew use after connection. `backend/tests/test_connectors.py` covers connected-only filtering, exact grants, cached reads, repository limits and verified writes. With temporary WebView debugging enabled, `node scripts/check-github-ui.mjs` mounts the actual connection component in an isolated test root with intercepted HTTP and an injected browser opener: no account authorization or access change is submitted. `node scripts/check-connectors-ui.mjs` checks the actual Resources card/default browser path and optional masked-token fallback without pressing real Connect. Disable debugging afterwards. HTTP fixtures are not evidence of a live connection; real checks require publisher configuration and user consent. No Microsoft registration is needed or supported.

After saving an AIRouter route in the desktop app:

```powershell
backend\.venv\Scripts\python.exe scripts\verify_airouter.py
```

This reads your DPAPI-protected agent key in memory, tests the saved route, and runs all 15 templates with one short prompt each in a temporary workspace database. It checks pause and deletion too. Results go to `.build/airouter-verification.json`. These are real billed provider calls. Existing Crew and conversations are not modified. Use `--list-models` to inspect the catalog or `--model <id>` to test a different model without changing the saved route. Windows DPAPI requires running as your Windows user, rather than a restricted automation account.

Run `backend\.venv\Scripts\python.exe scripts\verify-workers.py` to exercise persistent Run/Stop for all 15 types with the saved AIRouter route. It uses an isolated temporary database, one short call per text type, deterministic Schedule reminders, and explicitly authorized Computer measurements. Results go to `.build/worker-verification.json`. Set `MAVO_WORKERS_ENABLED=false` for deterministic API tests that drive scheduler ticks directly.

Run `backend\.venv\Scripts\python.exe -X utf8 scripts\verify-coordinator.py` with the local publisher gateway running and an existing Firebase login. It exercises live Minimax creation/refinement, idempotency, exact one-time access, and agent-funded important/promotional mail triage in a temporary workspace. Mail snapshots are synthetic; no real inbox is read or email sent. This makes real billed model requests. Run `scripts\verify-core.py` for the same check plus Hyderabad weather.

## Desktop UI verification

`backend\.venv\Scripts\python.exe scripts\verify-automation-examples.py` exercises real C-drive and system counters, recurring delivery/dismissal, daily reminder deduplication, and denied device access in a temporary workspace with zero model calls and no external writes. `node scripts/check-desktop-updates.mjs` requires temporary WebView debugging and the user's already-running C-drive Crew: it explicitly requests a read-only Check now, verifies the actual attached report, tests collapse/unread/reopen, and leaves the message visible. It does not change Crew instructions, permissions, or files.

`scripts/check-status-position.py` now handles unread status-orb labels and tests the larger attached update panel at all four screen edges. Closing a panel preserves an unread event; Dismiss persists acknowledgement first. Automated device regressions cover each-check delivery, warning hysteresis/recovery, revocation, unavailable drives, manual monitor editing, and path rejection. The desktop card has a server-rendering regression test for its safe controls. Runtime timestamps from SQLite without an explicit offset are interpreted as UTC before local display.

`backend\.venv\Scripts\python.exe scripts\check-browser-worker.py --live-model` checks the actual saved AIRouter agent route against a real installed Edge session on example.com. It uses an isolated temporary workspace/profile, allows only open/read/close for that public host, and spends at most three model calls. It verifies actual page data returned by the browser and interpreted by the model, not the user's portal authentication. It never reads Chrome profiles or changes saved Crew. This is opt-in billed provider work.

Regression coverage includes copied action defaults preserving exact limits and explicit Crew denials, named Crew action assignments, isolated browser access, bounded manual sign-in, browser ownership waits without model charges, correction of false missing-tool responses, and repeated-listing notification deduplication. `browser.open` returns metadata; page text requires separate `browser.read` access. No password/CSV/cookie import is implemented.

`backend\.venv\Scripts\python.exe scripts\verify-desktop.py` exercises actual installed Node, a public page in a dedicated Edge session, fixture fill/click controls, an owned Windows test window with verified text input, and one billed AIRouter Core tool-selection call. It uses a temporary database/profile and closes its own windows. It never sends mail or changes your saved action policies. Windows includes Edge; no Chromium download is needed. Browser automation uses Playwright installed in the D-drive virtual environment. `MAVO_AUTOMATION_DIR` selects the profile directory; this workspace configures it on D.

For a temporary development session only, set `$env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS='--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1'`, launch `scripts/dev.ps1`, and run `node scripts/check-ui.mjs` in a second terminal. The broader legacy script checks screens, builders and real model sessions; it removes its own temporary Crew and preserves user conversations. Screenshots/report go under `.build/ui-check`. It requires a working first route and makes paid model calls. For current multi-chat checks, use `node scripts/check-chats-ui.mjs`: it creates only its own two empty chats, verifies rename/switch/input isolation/confirmed delete, and removes those chats without sending any model requests or modifying existing history. Close that app and remove the environment variable afterward; never ship with debugging enabled.

The UI test checks that Save leaves a Crew stopped, Run uses its saved instructions, Stop persists, editing preserves permission scope, and preview/dismissal work. Overlay tests create and remove their own temporary Schedule Crew and do not depend on the user's reminders. Use `--compact --screens-only` to check the minimum desktop size without model calls. After packaging, `backend\.venv\Scripts\python.exe scripts\check-packaged.py` checks the actual executable with a temporary database.

With temporary WebView debugging enabled, `node scripts/check-desktop-ui.mjs` checks action modes and explanations without saving permissions, and expands/collapses the real desktop button. Close Mavo with the tray or desktop **Quit** command when ending the test; the main window's close button now hides it. Normal launches must have browser debugging disabled.

Run the packaged check again with `--require-login` to verify that the production login gate blocks workspace APIs before Firebase sign-in. The ordinary CRUD smoke uses an explicit test-only login override in its isolated workspace. Google action tests use HTTP fixtures; they never send real email or change your calendar/tasks.

## Isolated agent activity layout check

Run `node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 1432 --strictPort`
in a separate terminal, then `backend\.venv\Scripts\python.exe scripts\check-agent-activity.py`.
The check uses the real sidebar with synthetic fixtures for all 15 Crew templates at
three window widths. It checks overflow, stopped states, keyboard expansion and reduced
motion. API and external requests are blocked; no user data, credentials or model credits
are used. Screenshots are saved under `.build/agent-activity-*.png`. Close that isolated
Vite process afterward. This verifies presentation, not live provider integrations.

With the same isolated Vite server, `backend\.venv\Scripts\python.exe scripts\check-privacy-desktop.py`
blocks the main application module to exercise the real compact status startup/failure screen,
checks the offline privacy dialog's scrolling/Escape/focus restoration, and checks small desktop
menus. API and external requests are blocked. Rust status-position/size tests cover fractional
DPI, small work areas and negative monitor coordinates with `cargo test --manifest-path src-tauri/Cargo.toml --lib`.
See [privacy release requirements](docs/privacy-release-checklist.md) before distributing the app.

### Tools and AI execution

Actions and each agent's panel expose **Tools & action tags**, backed by the authenticated
`GET /api/v1/tool-tags` catalog (`crew_id` narrows it to a Crew). This is read-only discovery,
not a new permission registry. Calendar free-time calculation, workflow conditions, filters,
source reads and ordinary tool execution do not themselves require AI. Model decisions,
summaries and some safety reviews still do; cloud calls use the selected provider's credits.
The calendar helper checks actual busy events and configured working hours, not an invented
"free day" prediction. Account consent, resource-pool ceilings and Crew grants still apply.

Guarded item execution uses the shared safety ceiling instead of an eight-decision cap.
Completed tool receipts and unfinished item checkpoints are stored in existing Crew-private
working memory. A ceiling stop fails the run without marking that item handled or creating
a question the user cannot answer. Retries retain exact completed-operation receipts but
discard stale availability checks; action policy is still enforced. Identical repeated calls
and malformed responses stop early. This does not make cloud inference free or remove the
run/cycle/day runaway limits. No database migration is needed.

The `backend/tests/test_tool_tags.py` and `backend/tests/test_desk_limits.py` pytest suites
use fake models/accounts, not live mail or credits.

## Database migrations

Startup applies all Alembic migrations. Create a migration from `backend/` after changing ORM models:

```powershell
.\.venv\Scripts\alembic.exe revision --autogenerate -m "describe change"
```

Review generated SQL and add a migration test. Never edit an already released revision.

## Packaging

Interface motion uses `MotionProvider`, local `mavo-motion-v1` preferences and shared
`motion.css`. Settings → Motion offers Subtle/Off, speed, typing feedback and reply
reveal. Windows reduced motion always wins. The passive typing listener only toggles
a temporary visual attribute; it never reads/stores text or delays input events.
The chat's existing visual mirror also forms newly inserted graphemes using
`ComposerText`; the actual textarea still owns text, caret, selection and undo.
Only small direct insertions animate. Paste, composition, deletion, undo/redo and
contextual scripts stay native; motion/typing Off removes the effect immediately.
Completed spans flatten back into ordinary text to restore normal font kerning.
Run `backend\.venv\Scripts\python.exe scripts/check-interface-motion.py` against
isolated Vite on port 1432 for typing/undo/redo/IME, focus, user controls, persistence,
cross-window and reduced-motion regression checks. No backend or inference is used.

Crew avatars are composed from stable individual member glyphs, not generated images.
See [ADR 0043](docs/decisions/0043-compositional-living-crew-identities.md).
With isolated Vite on port 1432, run
`backend\.venv\Scripts\python.exe scripts/check-crew-identities.py` to verify one
through eight members, both themes, actual small UI sizes, sidebar/map integration,
working/stopped state and motion controls without touching accounts or model credits.
Screenshots go into ignored `.build`; no database migration is required.

Desktop smoke-glass styling uses the pinned MIT Glassy UI CSS in
`src/vendor/glassyui`, with the Mavo adaptation in `src/glass.css` (imported after
`styles.css`). Theme changes synchronize `data-lg-theme`; Mavo owns the single
Glass/Solid preference and always honors reduced transparency. There is no second
theme provider, refraction runtime or new package dependency. See
[ADR 0044](docs/decisions/0044-smoke-glass-desktop-material.md) and
[third-party notices](THIRD_PARTY_NOTICES.md). Against isolated Vite on port 1432,
run `backend\.venv\Scripts\python.exe scripts/check-glass-ui.py` for both themes,
all workspace screens, onboarding, setup, persistence and compact alert checks.
This uses read-only fixtures, blocks network API calls, and never changes real data.

The borderless main workspace uses a pointer-inert frosted backing rather than
applying a filter to its scroll container (which would trap fixed dialogs).
See [ADR 0050](docs/decisions/0050-borderless-frosted-workspace.md). Run
`backend\.venv\Scripts\python.exe scripts/check-borderless.py` for borderless
permissions/menus, destructive-button contrast, full-window modal bounds,
responsive layout and solid/accessibility fallbacks. Focus and real graph edges
must remain visible; do not remove them along with decorative borders.

App-wide custom dialogs must use `ModalPortal`, not a fixed backdrop inside a
frosted drawer or animated pane. Keep inline inspectors local and native reader
dialogs in the browser top layer. See [ADR 0052](docs/decisions/0052-window-level-modal-layer.md)
and run `backend\.venv\Scripts\python.exe scripts/check-window-overlays.py` for
real drawer-based dialogs, compact viewport bounds, nested Escape/focus and
synthetic failure checks. These fixtures never delete or modify live data.

`GlassBackdrop` is the authored violet ribbon behind the borderless workspace and
sheets. Keep its SVG IDs unique, pointer events disabled and reading-center mask
intact. Its one-time entrance is managed by `useSceneEntrance`: one shared window
clock across startup, onboarding and Home, followed by non-overlapping panel
fades. Gate remounts continue at the elapsed position rather than replaying the
line. Settings sheets do not redraw it. Any interaction reveals controls
immediately; no input value or runtime/agent state is read by the entrance.
Solid/reduced-transparency/high-contrast modes hide it; graph relationship lines
and keyboard focus are functional and must not be removed with decorative borders.
Run `backend\.venv\Scripts\python.exe scripts/check-ribbon-entrance.py` against
isolated Vite on 1432 for timeline progress, no typing replay, interruption and
live Off/Solid/reduced-motion checks. It blocks backend and provider requests.

Desktop chat refinement QA: start the app's Vite server on isolated port 1432 with
`node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 1432 --strictPort`, then run
`backend\.venv\Scripts\python.exe scripts/check-workspace-refinement.py`.
It mounts the real Home/Rooms/ChatPage components with isolated API fixtures and blocks
external/backend requests. Checks cover both themes at five desktop window sizes,
long input, keyboard mentions, history, collapse, loading/errors and a 100-agent list.
It does not create real agents, connect accounts, or use model credits. Screenshots
are generated under ignored `.build`. The existing download website is unaffected.

The standalone React download website lives in `website/`. Run
`npm ci --prefix website` once, then `npm start` for a loopback-only preview on port 1434.
Inside `website/`, `npm ci` and `npm start` work directly. No PowerShell script is required.
This does not start the desktop, request model credits or read account configuration. Run
`npm run check --prefix website` for its tests/build. With its production preview running
on port 1435, `backend\.venv\Scripts\python.exe scripts/check-download-site.py` checks
five viewport widths, navigation, example tabs and release availability using installed
Chrome/Edge. See [website/README.md](website/README.md) for signed release preparation;
public download links require an actual verified release, not just a frontend build.
Dependency audit commands and current platform limitations are in [SECURITY.md](SECURITY.md).

`npm run tauri build` runs `scripts/build.ps1`, which packages the managed runtime at `src-tauri/binaries/mavo-backend/`, builds the frontend, and then allows Tauri to create the NSIS package. One-directory packaging lets Tauri own the actual backend process directly. Generated binaries and PyInstaller work directories are ignored.

For public Google connection buttons, configure the publisher's Desktop OAuth client once using `MAVO_GOOGLE_CLIENT_ID` or ignored `backend/publisher.json` before packaging. End users never enter client IDs. Missing publisher configuration disables Google connection honestly. See [docs/google-setup.md](docs/google-setup.md) for setup, test users, scope review, and Google's public verification requirements. No real Google connection is claimed by the automated signed-identity/HTTP-contract tests.

Local development also accepts `GOOGLE_CLIENT_ID` and optional `GOOGLE_CLIENT_SECRET` in the project-root `.env` or `backend/.env`; the `MAVO_`-prefixed names are aliases. The desktop secret stays private runtime configuration and is excluded from bundled publisher metadata. Redirects and PKCE are generated by the backend. Restart after editing dotenv configuration.

Google diagnostics: `backend\.venv\Scripts\python.exe scripts\check-google.py` checks the real saved account with minimal probes for Gmail, Calendar, Tasks, Drive metadata and Contacts. It reports missing grants separately from failed API access and never prints credentials or user content. `--require-all` requires all five services after browser consent. Drive/Contacts probes count toward their persistent 200-request per-device daily limits.

## Logs and local data

Agent clarification QA: `backend\.venv\Scripts\python.exe scripts/check-question-reliability.py`
uses the isolated Vite preview on port 1432. It checks waiting tasks, offline/retry
states, reply draft retention, duplicate submission prevention, exact task/step
routing, stale questions and late-response isolation in both themes at three sizes.
It blocks real backend/provider I/O. Backend cases are in
`backend/tests/test_question_reliability.py`; see ADR 0053 for the lifecycle and limits.

Workflow diagram UI: `backend\.venv\Scripts\python.exe scripts/check-workflow-diagram.py`
checks the real `WorkflowFlow` component with isolated fixtures while Vite runs on
`127.0.0.1:1432`. It covers narrow/wide layouts, wrapped fan-in/fan-out, connector
obstacles, expanded reader keyboard focus, details reflow, live/blocked states,
and reduced motion. All external/API requests are blocked; no saved Crew or model
credits are used. Screenshots go to ignored `.build/workflow-*.png`.
The same check verifies a fresh reader/line/step entrance on every expansion,
including the setup accordion, with Motion Off and OS reduced motion overrides.

`backend\.venv\Scripts\python.exe scripts/check-current-activity.py` uses the same
isolated Vite preview to check current-only activity blockers, immediate recovery
and deletion, failed refresh visibility, and delayed-response fencing after a
Crew deletion or account switch. "Current problems" comes from live Crew runtime
states; historical failures stay under "Everything" and never create a blocker
on their own. No historical records are deleted by this UI change.

The backend log and database live under the Windows local application-data directory for `dev.mavo.desktop`. Logs must never contain tokens, prompts, credentials, or message bodies.

## Publisher-funded normal chat

### Editing instructions inside an agent chat

For a change that also needs new tools or account access, ask in that agent's chat
(for example, “Add the plan to my calendar and run every day at 9:20 PM”). Review
**Once** or **Every time**, the proposed specialists, required scopes and action
policies, then choose **Update Crew**. The update does not run a write to test itself.
**Run now** starts the saved workflow separately. See
[ADR 0056](docs/decisions/0056-reviewed-crew-job-updates.md) for scope and access rules.
The isolated test entry points are `backend/tests/test_crew_updates.py` and
`scripts/check-crew-updates.py` (the latter uses the QA Vite server on port 1432).

`backend/tests/test_crew_chat_independence.py` exercises one human-style flow through
the real APIs/runtime: create a Crew, delete its Core creation chat, ask that Crew
to change wording, review and save it, run it, then queue a one-run variation. The
test forbids any subsequent Mavo Core planning call. Model responses are simulated.
Legacy preference-format classifier responses now use the same scope/access review,
rather than silently saving a separate instruction path or starting a run.

For an explicitly authorized live check, run
`backend\.venv\Scripts\python.exe scripts/check-agent-chat-live.py --live --route "Your AIRouter route"`.
It uses only synthetic data in an isolated temporary workspace, seeds the creation
proposal without a Core model call, and caps all real AIRouter requests at four.
It reads only the named route and its DPAPI credential; no Google credentials,
emails, calendar or user memory are copied. It does not change the live workspace.
This opt-in command spends provider credits; ordinary pytest checks do not.

Open an agent and choose **Instructions**. Edit the prompt, choose **All future
runs** or **Next run only**, then **Save instructions**. The saved prompt and scope
remain visible; **Run now** uses the same agent and its existing connection.
Saving never grants extra access. Review access separately if the new job needs
mail, calendar, browser or other capabilities. Active work keeps its current setup;
pending persistent edits apply at the next safe boundary. Fixed reminder times and
device thresholds still belong in the agent's settings.

Run `backend\.venv\Scripts\python.exe -m pytest backend/tests/test_agent_instructions.py`
for isolated runtime tests. With the QA Vite server at `127.0.0.1:1432`, run
`backend\.venv\Scripts\python.exe scripts/check-agent-instructions.py` for real
editor interactions and narrow/wide layouts with fail-closed fake APIs. See
[ADR 0055](docs/decisions/0055-agent-chat-instructions.md) for lifecycle details.

For specific failure codes, message retention, request references and safe recovery,
see [Chat failures and recovery](docs/chat-reliability.md). After changing publisher
or sidecar code, `scripts/start-mavo.ps1 -Restart` explicitly restarts both owned
processes; it can interrupt active work. Publisher logs are timestamped in `.build/logs/`.

For Google connection failures in a packaged sidecar, verify the publisher's `/health` has `google_oauth_configured: true`, not just the Core AI key configured. Root development Google aliases or publisher-prefixed server credentials are supported; none are included in installer metadata. See [Google setup](docs/google-setup.md#packaged-sign-in-configure-the-existing-publisher-service). With a temporary native WebView debug session, `node scripts/check-google-flow-ui.mjs --check-services` prints only safe configuration/grant/probe outcomes. `--open` starts browser consent but never approves it. Always disable temporary WebView debugging afterward. Broker tests are in `backend/tests/test_publisher_oauth.py`; the existing Google suite also tests native→publisher→Google exchange/refresh using signed fixture identities.

Follow [publisher/README.md](publisher/README.md) to start the local gateway in a separate terminal with `.\scripts\publisher.ps1`. Publisher settings live in ignored `publisher/.env`; the shared key is encrypted with DPAPI on Windows. The desktop uses `MAVO_CORE_GATEWAY_URL` in root `.env`, never a shared key. Firebase sign-in must be from the same project as the gateway. Agent connection keys saved through Settings remain separate. The normal-chat UI identifies this service only as MAVO CORE. Settings provides Logout.

Resource/location regressions are in `backend/tests/test_resource_access.py` and `src/lib/geolocation.test.ts`. Revocation and simple GitHub auto-connect cases are in `backend/tests/test_connection_revocation.py`. With temporary local WebView debugging, `node scripts/check-resources-ui.mjs` checks automatic location, a single Connect Google requesting supported scopes, visible access disclosures and Logout; it intercepts sensitive requests before I/O. `node scripts/check-connectors-ui.mjs` checks compact account cards with no setup/token forms and connected-only Actions. `node scripts/check-github-ui.mjs` simulates authorization, automatic installation handoff/completion, Connected and Revoke using only isolated fixtures. `scripts/revoke-connections.mjs --revoke` is a real destructive credential/access reset: use only when explicitly requested, never as a routine UI test. Its `--confirm-github` flag records a user's provider-side revocation confirmation, not an API-verified receipt. Disable debugging after verification.

Natural-language Chat and Create Crew use `POST /api/v1/core/turn`; legacy `/chat`, `/core/chat`, and per-action `/approve` return 410. Automatic creation is safe before access is granted. Saving requested access starts ready Crew; actions execute under saved rules. Existing manual Crew editors still save stopped Crew until Run. Migration 0012 is additive and converts old ask-every-time action rules to disabled; automatic scoped rules retain their limits. Back up SQLite using its backup API before upgrading.

`npm run tauri build` invokes release validation: set the deployed public HTTPS gateway URL and publisher Firebase/Google identity first. Packaging the development sidecar directly with `.\scripts\package-backend.ps1` permits local URLs for testing. The Docker HTTPS deployment recipe is supplied, but deployment requires your server/domain and is not yet live.

`node scripts/check-coordinator-ui.mjs` verifies the live description-first builder, refinement without duplicates, loading state, mail event configuration, missing-access boundary, one main chat, and absence of logout/model pickers. It uses an independent planning session and removes only its own temporary Crew; no inbox permission is granted. Keep the local publisher gateway running. Requests use real publisher credits. Provider timeouts fail explicitly and preserve the saved configuration; no paid requests are silently repeated.
