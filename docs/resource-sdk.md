# Resource adapter SDK direction

For executable operations and their scopes/results, use the existing executor through
the [action registry SDK](action-sdk.md). Registering a resource or action manifest does
not connect an account, grant permissions or authorize a change.

See [flexible Google reads](google-read-tools.md) for the implemented typed email,
calendar and task query schemas, date semantics, grants, pagination and worker integration.

See [reference-bound reporting](source-reporting.md) for the implemented connector
receipt/item-reference contract, partial result handling and verification boundaries.

This document fixes the intended Resource Pool contract. A small read-only Open-Meteo adapter now implements the initial `read(query)` boundary for local personal use with permission-checked destination lookups for Crew. General resource subscriptions remain in development.

A resource adapter will identify its resource type, capabilities, freshness policy, required grants, and normalized snapshot/event schemas. Adapters will be registered with the Resource Pool, not imported directly by Crew.

```python
class ResourceAdapter(Protocol):
    manifest: ResourceManifest

    async def read(self, request: ReadRequest, context: AccessContext) -> Snapshot: ...
    async def refresh(self, context: AccessContext) -> RefreshResult: ...
    async def subscribe(self, subscription: Subscription, context: AccessContext) -> None: ...
```

`AccessContext` will carry the user, Crew instance, purpose, and resolved permission decision. The Resource Pool must deny access before invoking the adapter. Writes use separate tool contracts and grants; a read connection never silently enables writes.

Snapshots include collection time, source time when available, expiry, content hash, and provenance. Refresh events describe collection mechanics; domain events describe meaningful changes. Signals subscribe to domain events, not every cache write.

Adapter inputs and outputs use versioned Pydantic schemas. Credentials are referenced by opaque credential IDs and resolved only inside provider code. Adapters must not return secrets or log sensitive payloads.

## Initial weather adapter

`OpenMeteoWeatherAdapter.search` returns candidate cities with state and country. Ambiguous queries require exact city/state/country; legacy ambiguous `read(query)` refuses to select the first match. `read_location` accepts validated coordinates and caches forecasts by approximate coordinates for 15 minutes. Production or paid redistribution must review provider licensing or use the planned credentialed WeatherAPI/Mavo proxy option.

`GET/PUT /api/v1/resources/access` persists strict independent Weather and Location flags, both false by default. All weather endpoints require Weather. `GET/PUT /api/v1/resources/location` requires Location and stores device coordinates independently of weather, rounded to three decimals with accuracy. Device-sourced forecasts require both permissions. Collection checks run before I/O and again before saving results; revoked access must not be replaced by cached information. Location revocation deletes device coordinates, GPS-derived selected weather locations, and cached forecasts. The UI automatically requests Windows/WebView geolocation when permitted, discards late callbacks after revocation, and reports Windows permission failures without silently substituting another place. No IP fallback is used.

Weather grants cover any public destination, not only the selected preview or the user's position. `resources/crew_weather.py` accepts up to three typed city/country or explicit destination-coordinate requests. It requires global Weather access and the Crew's `weather:read` grant before and after I/O. It cannot request device coordinates or overwrite the user's preview location. Exact-name city matching excludes unrelated prefix/airport results; same-named cities remain ambiguous. Errors and ambiguity are returned explicitly, never replaced with invented forecasts. Disabling Weather stops weather-enabled Crew and fences in-flight results.

The current Resources UI is automatic-only for computer location: no Set location, Detect, or manual city form. Opening the page or enabling Location starts detection. Returning to the page refreshes stale device data with a five-minute throttle; failed detection can retry when the user returns after fixing Windows permissions. Revoked access and late callbacks remain fenced. Typed destination searches remain available to authorized Crew and API consumers independently of computer Location.

## Bounded Google adapters

For current Google/GitHub setup, weather/location, server-owned registration, exact capability IDs, and adding actions, use [the provider README](providers/README.md). `ConnectorHub` extends existing Google behavior rather than replacing it, with fixed-authority bounded GitHub reads and a shared 60-second cache. GitHub supports interval reviews, not resource-event subscriptions; no general event engine is implied.

`GoogleResourcePool` also supports `drive` and `contacts`, using `google:drive:read` and `google:contacts:read`. See [setup and cost boundaries](plugins/SETUP.md#drive-and-contacts--read-only-plugins). These are bounded metadata/contact snapshots, not document downloads, write tools or full synchronization. Their account scopes, per-Crew grants, cache TTLs, persistent request ceilings and account-generation fences apply before model input. Neither currently emits domain change events.

## Curated public feeds

`ConnectorHub.feeds` implements `feeds:arxiv-ai:read` and `feeds:bbc-tech:read` without credentials. `POST /connectors/feeds/connect` accepts only `sources` from those two IDs; an empty list disables all. Global source enablement and exact per-Crew grants are independent. `GET /connectors/feeds/{source}` is an authenticated manual read. Background Crew collect only their saved source grants, with 15-minute shared caching, 20 metadata entries, 2 MB XML and total 15-second collection limits. Fixed source URLs, no redirects, rejected DTD/entities and no article fetches prevent arbitrary model-selected network access. Source changes are atomic; removing one fences/stops affected workers, clears their checkpoints/observations and preserves other providers. Add unknown-URL, network-error, malformed XML, caching, isolation and in-flight revocation tests before extending this catalog.

`GoogleResourcePool` implements shared authorized reads for inbox headers, primary-calendar events, and default incomplete tasks. Account OAuth consent and per-Crew read grants are separate boundaries. The shared cache lasts 60 seconds; baseline refreshes emit no domain events. Subsequent meaningful changes use persisted deduplication keys and worker cursors. These adapters are precursors to the general registry, not a claim of complete Signals or bidirectional sync. See [Google connection coverage](google-setup.md).

Message bodies use a separate `gmail:body` grant, bounded plain-text extraction, and no attachment downloads or HTML execution. Google mutations use the separate `GoogleActions` service with strict typed arguments, exact per-Crew grants, saved user action access settings, version checks for existing items, and outcome verification. Resource reads never execute writes.

## Saved-file retrieval and browser evidence

Saved PDFs and documents are extracted at upload time. The `files` read step now
retrieves bounded excerpts instead of taking only the beginning of every file.
When the configured local memory embedding model is ready, retrieval uses Ollama
embeddings and caches derived vectors within the account's file directory. Otherwise
it uses offline text matching. No cloud embedding service or automatic model download
is used. File removal/replacement invalidates generated retrieval caches.

Each excerpt carries its filename, file ID, character offset, retrieval method and
an untrusted-content marker. The read step records those sources in work details.
Character offsets are not PDF page citations. Scanned/image-only PDFs still require
OCR; an empty extraction must not be presented as having read the resume.

Browser fills now verify the retained field value and attempt one keyboard-based
correction before reporting a failure. They never implicitly submit a form or bypass
CAPTCHA. A completed strategy read can gather more focused page evidence without
advancing dependent steps; identical-read and total-work ceilings still apply.

### Interactive browser reviews

An automatically added Outcome Steward checks the browsing result, not each
intermediate click. For its task-linked worker, browser interactions may execute
under existing grants and scopes before that final quality review. Deliberately
configured pre-action reviewers still hold browser changes. Email/calendar/task
writes remain held for review. User `ask` policies, provider consent and first-run
preview restrictions are independent and are not bypassed by outcome review.

The worker journals the actual review hold rather than assuming every action in
a reviewed role is pending. A proposed or failed interaction does not trigger an
automatic page reread as though it succeeded. Unexpected dependency mismatches
return bounded replanning feedback instead of crashing the entire assignment.

### Generic structured browser reads

`browser.read` remains the single permission-checked reader. Its normal output includes
table/row refs, separate cells and links, source URLs and row-content fingerprints,
forms with labels and validation constraints, and navigation regions. No provider-specific
selectors, job statuses, company names or automatic submission rules are installed.

The model can select a table and filter its observed column values:

```json
{"table_ref":"e42","filters":[{"column":"Observed header","operator":"equals","value":"Observed value"}],"row_offset":0,"row_limit":60}
```

Filters are ANDed, case-insensitive exact matches by default; `contains` is explicitly
available. An unambiguous exact header or a zero-based column index is required. Missing
or duplicate headers, merged cells and layout containers require inspection rather than
guessed alignment. Offsets page through extracted DOM rows, not other website pages.

For a difficult section, use `{"format":"html","ref":"e42"}`. This returns only a
bounded sanitized fragment for a latest-read table, row, form or element. Scripts,
handlers, hidden content, password fields and input values are excluded. HTML is still
untrusted data and must never become instructions. No arbitrary JavaScript is accepted.

All reads disclose current-DOM coverage and truncation. A stable `content_hash` helps
recognize unchanged evidence; row fingerprints ignore transient interaction refs and
support comparing content, but are not guaranteed business-record IDs. Inspect actual
pagination and virtual scrolling separately. Limits: six tables/frame, 1,000 rows/table,
bounded extraction/output sizes and 100 returned rows/table/request. Scanned/canvas-only
content, closed shadow roots, CAPTCHAs, inaccessible frames and unusual custom widgets
remain possible blockers; never claim full-site verification from this projection.

