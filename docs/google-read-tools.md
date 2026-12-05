# Flexible Google reads

Mavo's guarded agent can perform targeted Google lookups instead of relying only
on the recurring inbox snapshot. Open **Tools & action tags** to see the fields
and exact required access. A tag describes a capability; it does not grant it.

## Ask normally

- “Find my ticket email from the last two hours and read its departure details.”
- “Read emails from this sender between 12 and 16 November.”
- “Check my calendar on 25 November and tell me about overlapping events.”
- “Show completed tasks due yesterday, including tasks completed in Google's app.”

Give the year/timezone when materially ambiguous. The agent must not invent a
travel date, destination, journey duration or event from a vague request.

## Implemented tools

- `gmail.search`: `on`, inclusive `from_day`/`to_day`, `day` (today/yesterday/tomorrow),
  `last_hours`, timezone, aware `after`/`before`, sender (`from_address`), recipient
  (`to_address`), subject, unread/read, attachments, labels and Gmail's native query.
  Search returns headers; fetching message contents is a separate operation.
- `gmail.get`: one `message_id`, optionally `include_body`.
- `gmail.thread`: `thread_id`, optionally bodies, with bounded `limit`/`offset` and
  an explicit `next_offset` for longer conversations.
- `calendar.search`: specific local days, inclusive day ranges, relative days/hours,
  aware timestamps, `calendar_id`, text query and optional cancelled events. Its
  window includes overlapping events, not just events starting inside the window.
- `calendar.get`: one `event_id` and `calendar_id`.
- `calendar.list_calendars`: discover the IDs of accessible calendars.
- `tasks.search`: `list_id`, due-date windows, relative days, status
  (`needsAction`, `completed`, `all`), and `updated_since`. Completed tasks include
  hidden tasks, as required by Google's API. Due dates are dates, not appointment
  times; `last_hours` is rejected for Tasks rather than misrepresented.
- `tasks.get`: one `task_id` and `list_id`.
- `tasks.list_lists`: discover accessible task lists.

List/search tools accept `limit` (1–20) and `page_token`. Responses include a count,
`next_page_token` and `truncated`. A zero-match page with a continuation is not proof
that the entire search is empty. No attachments or remote email content are executed
or downloaded by these tools. The agent may chain reads into already-authorized
mail/calendar/task actions; these reads do not broaden existing write-tool rules.

## Dates and workflow configuration

`on` and day-range bounds refer to local dates in `timezone`. `to_day` includes the
whole end day; the adapter converts it to exclusive midnight on the following day.
Use an IANA zone such as `Asia/Kolkata` or a UTC offset such as `+05:30`.
Aware timestamp bounds use `[after, before)`. Unknown zones, reversed ranges and
mixed relative/absolute filters are rejected. IANA timezone data is packaged for
Windows; it handles daylight-saving boundaries rather than guessing a fixed offset.

For a recurring window use `day` or `last_hours`; a fixed `on` date stays fixed.
The current instant is frozen for each lookup so provider querying and result
filtering use the same cutoff.
For pagination of a relative query, replace `day`/`last_hours` with the returned
`effective_window.after`/`before` timestamps. The adapter rejects a continuation
that would silently move that window between pages.

A validated workflow read step can use the same schemas:

```json
{
  "id": "tickets",
  "kind": "read",
  "source": "gmail",
  "params": {
    "filters": {
      "last_hours": 2,
      "query": "ticket",
      "timezone": "Asia/Kolkata",
      "limit": 10
    }
  }
}
```

Explicit requests have stable IDs and run-scoped context. They may revisit already
seen mail, bypass waiting for a new mail event, and cannot advance the recurring
monitor's seen cursor. Successful requests are consumed individually; failures stay
pending. Completed lookups remain separate from irreversible action checkpoints.
Ordinary **Check now** still uses normal recurring “new item” behavior. Up to eight
pending explicit requests are retained; a full queue is rejected rather than silently
dropping work. A busy Crew reports that it is already working rather than promising
an unqueued request.

## Permissions and limits

Consent, Crew grants, agent restrictions, workspace resource ceilings, account
identity and execution generation are rechecked at the HTTP boundary and before
returning data. Account changes discard in-flight results. No query can set a URL
or grant itself access. Lookup data is untrusted input, not instructions.

Gmail's `q` search parameter is unavailable under `gmail.metadata`; search therefore
requires `gmail:body` consent and the Crew's email-content grant in addition to read
access. Header-only access can still get a known message's headers. See Google's
[messages.list reference](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/list).
Calendar overlap semantics follow [events.list](https://developers.google.com/workspace/calendar/api/v3/reference/events/list),
and task completion/date filters follow [tasks.list](https://developers.google.com/workspace/tasks/reference/rest/v1/tasks/list).

Each step has a persisted 80-HTTP-read ceiling, in addition to existing task/model
budgets. Pagination is explicit, not an unbounded crawl. Simulated setup tests do
not advertise live Google lookup tools and reject attempted live calls. Targeted
filtered-read verification currently needs dedicated read-only fixtures; it does
not silently read real accounts during a write-action simulation.

These are implemented read tools, not every possible Google operation. Attachments,
advanced Gmail administration, contact writes, and generalized secondary-calendar/
task-list writes are not added here. Existing send/update/delete permissions,
version checks, approvals and guarded recurring meeting behavior remain in force.
Existing saved Crew are not rewritten or automatically granted new permissions.

## Verification

`backend/tests/test_google_lookups.py` uses synthetic accounts, messages, provider
responses and models. It covers date/DST boundaries, pagination, body separation,
specific-item reads, revocation, account swaps, cancellation, request ceilings,
filtered plans, explicit request routing and old-ticket lookup through the real
guarded worker. Run it with `backend\.venv\Scripts\python.exe -m pytest
backend/tests/test_google_lookups.py`. It does not verify a live Google account.

Development uses the updated Python environment after restarting the backend. A
packaged desktop needs a rebuilt sidecar; the packaging script collects `tzdata`.
