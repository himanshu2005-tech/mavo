# Complex Crew verification

These are deterministic regression tests, not promises that every model or website can
complete arbitrary work. They create isolated Crew in fixture databases, with mock inference
and no changes to real accounts. Browser scenarios use real Chromium against controlled
local test pages. No saved provider keys are needed.

## Missions exercised

- Internship research: two sources in parallel, source validation, combined package,
  critic correction and final delivery.
- Travel/day planning: ticket and calendar inputs, intermediate analysis, reviewer feedback
  and a revised deliverable.
- Engineering review: implementation and requirements branches, dependency-controlled
  assembly and review/fix before delivery.
- Each six-member mission injects a source-provider failure. Completed parallel branches
  must survive retry; dependent work cannot run early; retry keeps the same TaskRun;
  exactly one correction round runs without replaying the successful sources.
- Existing eight-member diamond, shared model-call limits, grant/revocation, outbox
  consumption/restart, critic approval and consequential-action receipt tests remain in use.
- Four-page browser work exercises the actual worker and action engine, consuming each
  page's returned evidence before opening the next one. Its model and site are simulated;
  the separate complex-browser fixture exercises the real Chromium layer.

## Bug reproduced and fixed

The adaptive loop previously counted `browser.read {}` against one global repeat key.
A fourth read could fail even after three successful page navigations. This was reproduced
with a failing regression test before changing the runtime.

The durable journal now retains a browser generation. Only completed browser interactions
advance it. Browser-read repeat counters are scoped to that generation. Failed, denied,
waiting, previewed or merely proposed actions do not refresh the allowance. A browser action
completed after user approval advances the generation once when its authoritative receipt
arrives, not on every receipt refresh. Generation and counters survive reload.

This does not change write fingerprints, permissions, approval requirements, revision
ceilings, overall decision/model budgets, or the three-identical-reads-per-context guard.
A browser interaction is not proof that the objective succeeded: results still need their
existing source and outcome checks. A wait or a model-written plan revision is not progress.
No schema migration or modification to live Crew configuration is necessary.

## Run

From the repository root, with the backend environment installed:

```powershell
.\backend\.venv\Scripts\python.exe -m pytest backend/tests/test_complex_crew_reliability.py backend/tests/test_complex_browser_runtime.py backend/tests/test_adaptive.py backend/tests/test_worker_planning.py -p no:cacheprovider -o addopts='' -q
```

Real-account writes and paid-provider model quality are not verified by these fixtures.
Any live test needs its own narrow task, permissions and spending bound. Unsupported sites,
expired sessions and CAPTCHA challenges should surface blockers rather than false success.

## Placement continuation and numbered pagination (24 November 2026)

Read-only inspection of the saved Placement Radar run showed successful page/table reads
before a rejected adaptive continuation. A separate later run also exposed a navigator bug:
"Jobs page 2" could match the Jobs menu after the short number was discarded. A matching
page title was incorrectly treated as proof of numbered-page navigation.

The navigator now requires an explicit numbered pagination control and an observable active
page marker. Same-URL SPA pagination can pass when that marker changes; a Jobs title alone
cannot. Dangerous-link filtering and domain restrictions still apply. Unsupported pagination
must report that the requested page was not reached, rather than inventing success.

For existing read-only browser plans, the worker can bind an unknown read-step label to one
unambiguous ready step, or journal an additional bounded inspection without replaying completed
work. A known unready step, ambiguous assignment, mixed write plan, pending write effect, full
12-step batch or exhausted revision budget still requires a valid explicit plan. This changes
neither saved Crew configuration nor permissions. Model-generated plans remain untrusted.

Verification performed:

- Mock-provider worker regression: four pages through the actual worker/action runtime,
  including stale labels and additional inspections without replacement strategies.
- Real Chromium fixtures: numeric controls, same-URL navigation, missing pagination,
  dependency enforcement, and dangerous-link rejection.
- Live read-only portal probe in a disposable copy of the saved browser profile: extracted
  the rendered 20-row table, navigated to page 2, verified the active marker, changed URL
  and different returned rows. The original browser profile and Crew were not modified;
  no applications, forms or notifications were submitted.
- One observed AIRouter checkpoint using saved portal evidence passed schema and continuation
  validation and proposed a bounded later-page inspection. A second request had started when
  the terminal session output became unavailable; its final outcome and total request count
  could not be recovered. The transport enforced a maximum of three HTTP requests, including
  retries. No replacement paid probe was run. This was plan validation with tools disabled,
  not proof of a complete autonomous monitoring cycle or successful notifications.

Manual probes: `scripts/check-placement-continuation.py --live-airouter` (uses credits,
explicit authorization required) and, from backend, `python -m
tests.browser_agent.live_read_diagnostic --numbered` (browser-only, no inference). Live
authorization/session expiry, source changes and the full recurring Crew outcome still need
separate verification; do not bypass their checks or restart a user-stopped Crew automatically.

Final regression checks: 86 tests passed across worker planning, adaptive journals, complex
Crew missions, Chromium control/approval fixtures and complex browser runtime; 127 tests
passed across legacy Crew workers, Crew V2 and orchestration. The only reported test warning
was the existing Starlette/httpx deprecation. No schema migration was required.

## Follow-up: completed browser work rejected by the reviewer

The later Placement Watch failure was not another inability to read the jobs table.
Its persisted scout step completed and reported the observed open role; Outcome Steward
then failed. The saved routes were AIRouter MiniMax for the scout and local Ollama
`qwen2.5:3b` for the reviewer. Raw invalid model responses are not retained, so the exact
unavailable operation in that response cannot be recovered from the old error message.

Comparison with `D:\winter\browser.py`, `browser_contracts.py`, its action adapters and
receipt tests confirmed the same managed-browser/snapshot/reference/verified-receipt
pattern. Mavo already has these mechanisms and structured table extraction; copying
Winter's entire browser thread/RPC/desktop runtime would create a competing executor and
would not repair this reviewer failure. No Winter profiles, credentials or user data were
copied into Mavo. The important boundary is an observed browser result versus a later
agent's interpretation of it, not permission to bypass the existing driver.

Changes:

- Provider checkpoint schemas now enumerate the effective role's available operations,
  rather than advertising the whole action catalogue. Unused schema definitions are pruned.
- Context-only reviewers are not offered public lookup instructions, browser actions or
  independent notification delivery. They review the supplied artifact and receipts.
- An attempted reviewer action/lookup gets one repair. Persistently invalid review output
  becomes a typed `fix` verdict, never a fabricated pass or an executed/ungranted tool.
  The existing bounded review loop remains authoritative.
- Unavailable-action errors now identify the requested operation and the actual available
  operations, making repair feedback actionable without logging credentials or arguments.

`scripts/check-placement-review.py --live-airouter` tested saved job-page evidence in memory
using the actual saved routes: one AIRouter request (5,808 reported total tokens) and one
local Ollama call. Both checkpoints validated; the scout reported the one observed open
listing with explicit current-page/history limitations, and the reviewer returned `pass`
without requesting actions. No tools, notifications or live Crew/configuration changes
occurred. This does not prove all-page coverage or a complete recurring notification cycle.
Mock-provider integration separately exercises the actual worker/action/task runtime,
including repairing a reviewer that mistakenly asks to read the browser again; only the
scout's original open/read execute, and its report is retained.

A fresh isolated-profile browser probe also read the 20 rendered rows and verified page 2
by its active marker, changed URL and different rows. The standalone diagnostic emitted
Windows asyncio pipe/transport cleanup warnings after the successful probe; those are not
evidence of failed extraction, but clean diagnostic shutdown remains an environment-level
limitation. No full unattended monitoring/notification cycle was activated on the user's Crew.

Follow-up test results: 172 passed for context-review, worker-planning, legacy/V2 Crew,
orchestration and news checkpoints; 90 passed for browser controls/approvals, complex browser
and Crew runtime, adaptive planning, feed fallback/citations and review gates. After synchronizing
the advertised action enum with each turn's exact parser allowance, a focused 45-test rerun
also passed. Ruff check and formatting passed. These suites use deterministic model fixtures,
except for the explicitly identified one-request AIRouter and one-call local probe above.

## Local adversarial HTML and malformed-checkpoint testing

Reusable synthetic pages are in `backend/tests/browser_agent/fixtures/`:

- `complex-jobs.html`: blocking dialog, delayed rendering, three same-URL pages, mixed
  open/closed roles, a duplicate opening, a status filter and hostile advertisement text.
- `crowded-enquiry.html`: 48 unrelated controls, an off-screen form, constrained booking
  reference, native invalid-input handling, selection, reset and explicit local submission.
  Its status is synthetic; it never queries a real PNR service.
- `nested-controls.html`: same-origin embedded form plus open shadow-DOM controls.
- `dense-records.html`: 240 Unicode/multilingual rows with mixed statuses and currency
  values. The test must extract all 22 open rows through the table filter, not assume a
  clipped page-body excerpt contains the entire dataset.

`backend/tests/test_hostile_html_workflows.py` uses the existing managed-browser harness
and real headless Chromium. All requests are intercepted; no external site, account or
model credits are used. Its full runtime test exercises the real action engine, adaptive
journal, task queue, source verification and scout-to-Outcome-Steward handoff. Inference is
scripted and explicitly injects a cut-off JSON reply after the opening succeeds. Recovery
must finish all three pages, retain three distinct open roles and execute the opening and
dialog click once each. This proves the integration for these fixtures, not arbitrary model
planning quality or universal support for every website.

Changes arising from these tests:

- Browser-action memories retain URL, content hash, coverage and table summaries. View
  clipping is explicit. History is serialized as a complete JSON document; oversized old
  entries are omitted with a count, never cut mid-string. An oversized newest result is
  explicitly unavailable rather than fabricated evidence.
- Plain-text results from bounded same-origin frames are included in the read and evidence
  hash. A changing/detached child is recorded as incomplete rather than discarding the main
  page. Third-party frame text (including nested third-party srcdoc) is not newly exposed.
- Literal newline/tab formatting inside otherwise complete JSON strings is normalized
  losslessly before canonical validation. Incomplete strings/actions/objects are never
  completed heuristically and never executed. The existing one-repair and execution-budget
  limits remain enforced; permissions, approvals and write receipts are unchanged.

Run from the repository root:

```powershell
.\backend\.venv\Scripts\python.exe -m pytest backend/tests/test_hostile_html_workflows.py -p no:cacheprovider -o addopts='' --basetemp=.test-tmp/hostile-html-check -q
```

The existing browser scenario suite additionally covers login/CAPTCHA blockers, menus,
lazy content, frames and stale controls. A CAPTCHA or unsupported source remains a human
blocker, never a successful zero-results claim. No live Crew was activated by these tests.

Verification for this change: 53 browser/HTML/control/approval/runtime/scenario checks passed,
plus the separate 240-row dense-table case; 169 core planning/orchestration/review/report checks
passed. An overlapping 109-test worker/model-router compatibility run also passed, and the
history/checkpoint unit cases were rerun after final compatibility handling for legacy reads.
Ruff and whitespace checks passed. All inference was deterministic; paid model requests: zero.
The existing Starlette/httpx deprecation warning remains.

## Plan continuation repair (25 November 2026)

The saved failure represented remaining pagination as one click, then supplied a continuation
that did not bind to a ready action. A separate run exhausted six material revisions while
pruning completed pages and recovering the browser. The fixes extend WorkerPlanning, not the
executor, permission system or persistent Crew configuration:

- Stable step IDs, tools and dependencies identify the graph; display wording and pruning
  completed steps no longer spend a corrective revision. Unchanged authoritative statuses
  and completed-operation titles survive a material replan. New work must use a new identity.
- A read-only action carrying an old completed-click label may bind to exactly one ready
  read. Known unmet dependencies, ambiguous reads and write labels are not rebound.
- Additional authorized browser inspection is journalled within the existing 12-step,
  model-call, 120-decision and repeat-read ceilings. A completed browser interaction does
  not prevent further reading; unresolved/proposed effects still prevent this extension.
- A report-only final checkpoint may settle at the revision ceiling only when all actual
  operations are done. It cannot silently skip unfinished tool steps or unresolved writes.
- Model inputs and repair feedback include the exact ready step/tool pairs. One interaction
  is explicitly distinguished from completion of the overall page-scan objective.

Regression evidence: 206 core tests passed, plus 27 browser/approval/review checks. Both the
granular and coarse-plan HTML missions complete with an injected malformed response and no
replayed opening or dialog click. A read-only replay of saved task
`203ee5a4-866e-5336-a0a3-67090bca0dad` binds the old completed label
`read_remaining_pages` to `inspect_additional_open` without changing the live task.

The explicitly authorized live probe (`scripts/check-placement-progress.py --live-airouter`)
used four AIRouter HTTP requests, including repair, and 46,077 reported tokens. In an isolated
profile it read seven sequential pages/127 rows; in a copied failed journal the read resumed,
then source finalization succeeded with its revision counter set to the six-revision ceiling.
The saved MiniMax routes produced a source report and final writer update identifying the
explicitly open Hyundai AutoEver B.TECH 2027 (POB) role, deadline 26 November. Unshown fields
were labelled unavailable rather than invented. No live Crew, account data, application or
notification was changed.

Scope: the live probe uses deterministic read-only pagination collection between model
turns, and validates the saved-plan journal and model handoff; it is not activation of the
recurring scheduler or proof of arbitrary model-directed browser workflows. The real worker,
action engine, queue and model-directed action sequence are exercised by the isolated HTML
regressions with scripted inference. Desktop pause/sign-in guards are not bypassed by this
fix. Restart Mavo to load the updated backend before using Run now.
