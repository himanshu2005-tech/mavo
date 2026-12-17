"""Typed, read-only Google tools shared by workflows and the guarded agent.

No model-selected URLs, implicit write grants, cursor changes, or silent snapshot fallbacks.
Dates are local calendar days, inclusive at both ends; instants use [after, before).
"""

from __future__ import annotations

import json
import math
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from urllib.parse import quote

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PrivateAttr, model_validator

from mavo.database import CrewAgent, CrewInstance, GoogleAccount, TaskRun
from mavo.google_auth import GoogleConnectionError
from mavo.resource_pool import ceiling_error

ID = r"^[A-Za-z0-9@][A-Za-z0-9_@.:%=-]{0,254}$"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @model_validator(mode="before")
    @classmethod
    def clean_strings(cls, value):
        count = 0

        def check(item, depth=0):
            nonlocal count
            count += 1
            if depth > 4 or count > 100:
                raise ValueError("Lookup arguments are too deeply nested or too large")
            if isinstance(item, str) and any(ord(c) < 32 for c in item):
                raise ValueError("Control characters are not allowed in lookup arguments")
            if isinstance(item, dict):
                for v in item.values():
                    check(v, depth + 1)
            elif isinstance(item, list):
                for v in item:
                    check(v, depth + 1)

        check(value)
        return value


class Page(Input):
    limit: int = Field(default=10, ge=1, le=20)
    page_token: str | None = Field(default=None, max_length=2048)


class Window(Page):
    day: Literal["today", "yesterday", "tomorrow"] | None = None
    on: date | None = None
    last_hours: float | None = Field(default=None, gt=0, le=8760)
    # A window that moves with each run, in local days around today (both ends included):
    # past_days=1, next_days=7 is yesterday through a week from today. An agent's setup sets it.
    past_days: int | None = Field(default=None, ge=0, le=366)
    next_days: int | None = Field(default=None, ge=0, le=366)
    from_day: date | None = None
    to_day: date | None = None
    after: AwareDatetime | None = None
    before: AwareDatetime | None = None
    timezone: str = Field(default="", max_length=80)
    _now: datetime = PrivateAttr(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def dates(self):
        moving = self.past_days is not None or self.next_days is not None
        if (
            self.page_token
            and (self.day or moving)
            and self.last_hours is None
            and not any([self.on, self.from_day, self.to_day, self.after, self.before])
        ):
            # The next page asked with the first page's own window ("past_days": 3): a window
            # of whole days ends at midnight, so it is that window, fixed here, not refused.
            self.after, self.before = self.bounds()
            self.day, self.past_days, self.next_days = None, None, None
        if self.page_token and (self.day or self.last_hours is not None):
            raise ValueError("Continue relative queries with effective_window after/before bounds")
        if (self.day or self.last_hours is not None) and any(
            [self.on, self.from_day, self.to_day, self.after, self.before]
        ):
            raise ValueError("Use a relative day/time OR absolute date bounds, not both")
        if self.day and self.last_hours is not None:
            raise ValueError("Use day OR last_hours, not both")
        moving = self.past_days is not None or self.next_days is not None
        if moving and (
            self.day
            or self.last_hours is not None
            or any([self.on, self.from_day, self.to_day, self.after, self.before])
        ):
            raise ValueError("Use past_days/next_days alone, not with other dates")
        if moving and self.page_token:
            # Said so a model can put it right: the bare rule made one guess its way to the fix.
            raise ValueError(
                "With page_token, give the exact window instead of past_days, next_days, day or "
                "last_hours: after and before, copied from the last result's effective_window"
            )
        if self.on and any([self.from_day, self.to_day, self.after, self.before]):
            raise ValueError("Use on OR a range, not both")
        if (self.from_day or self.to_day) and (self.after or self.before):
            raise ValueError("Use local days OR timestamp bounds, not both")
        if self.from_day and self.to_day and self.to_day < self.from_day:
            raise ValueError("to_day must not precede from_day")
        if self.after and self.before and self.before <= self.after:
            raise ValueError("before must be later than after")
        self.bounds()  # validate zone even when no dates were supplied
        return self

    def bounds(self):
        from mavo.workflow import zone_of

        zone = zone_of(self.timezone) if self.timezone else None
        # zone_of is deliberately forgiving for legacy settings; new tool input is strict.
        if self.timezone:
            from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

            if self.timezone.startswith(("+", "-")):
                import re

                if not re.fullmatch(r"[+-](?:0\d|1[0-4]):[0-5]\d", self.timezone):
                    raise ValueError("Use an IANA timezone or a valid UTC offset")
            else:
                try:
                    zone = ZoneInfo(self.timezone)
                except (ZoneInfoNotFoundError, ValueError):
                    raise ValueError("Unknown timezone") from None
        if self.last_hours is not None:
            return self._now - timedelta(hours=self.last_hours), self._now
        relative = (
            (
                self._now.astimezone(zone).date()
                + timedelta(days={"today": 0, "yesterday": -1, "tomorrow": 1}[self.day])
            )
            if self.day
            else None
        )
        start = relative or self.on or self.from_day
        end = relative or self.on or self.to_day
        if self.past_days is not None or self.next_days is not None:
            today = self._now.astimezone(zone).date()
            start = today - timedelta(days=self.past_days or 0)
            end = today + timedelta(days=self.next_days or 0)

        def midnight(day):
            value = datetime.combine(day, time.min, zone)
            return value if zone is not None else value.astimezone()

        try:
            return (
                midnight(start) if start else self.after,
                midnight(end + timedelta(days=1)) if end else self.before,
            )
        except (OverflowError, OSError):
            raise ValueError("Date is outside the supported range") from None


class MailSearch(Window):
    query: str = Field(default="", max_length=1000)
    from_address: str = Field(default="", max_length=254)
    to_address: str = Field(default="", max_length=254)
    subject: str = Field(default="", max_length=300)
    unread: bool | None = None
    has_attachment: bool | None = None
    label_ids: list[str] = Field(default_factory=list, max_length=10)
    include_spam_trash: bool = False

    def query_text(self):
        parts = [self.query] if self.query else []
        for key, value in (
            ("from", self.from_address),
            ("to", self.to_address),
            ("subject", self.subject),
        ):
            if value:
                parts.append(f"{key}:{json.dumps(value, ensure_ascii=False)}")
        if self.unread is not None:
            parts.append("is:unread" if self.unread else "is:read")
        if self.has_attachment is not None:
            parts.append("has:attachment" if self.has_attachment else "-has:attachment")
        start, end = self.bounds()
        if start:
            # Gmail after is strict; include the exact starting second as well.
            parts.append(f"after:{int(start.timestamp()) - 1}")
        if end:
            parts.append(f"before:{math.ceil(end.timestamp())}")
        return " ".join(parts)


class MailGet(Input):
    message_id: str = Field(pattern=ID)
    include_body: bool = False


class ThreadGet(Input):
    thread_id: str = Field(pattern=ID)
    include_body: bool = False
    limit: int = Field(default=10, ge=1, le=20)
    offset: int = Field(default=0, ge=0, le=10000)


class Events(Window):
    calendar_id: str = Field(default="primary", pattern=ID)
    query: str = Field(default="", max_length=500)
    show_cancelled: bool = False


class EventGet(Input):
    calendar_id: str = Field(default="primary", pattern=ID)
    event_id: str = Field(pattern=ID)


class Tasks(Window):
    list_id: str = Field(default="@default", pattern=ID)
    status: Literal["needsAction", "completed", "all"] = "needsAction"
    updated_since: AwareDatetime | None = None

    @model_validator(mode="after")
    def date_only(self):
        if self.last_hours is not None:
            raise ValueError("Google Tasks due dates are date-only; use day or a day range")
        return self


class TaskGet(Input):
    list_id: str = Field(default="@default", pattern=ID)
    task_id: str = Field(pattern=ID)


# Operation, schema, account/Crew capabilities, consumer label and useful behavior.
LOOKUPS = {
    "gmail.search": (
        MailSearch,
        ("gmail:read", "gmail:body"),
        "Search email",
        "Search any authorized mail, including already-seen mail. Filter on a day, "
        "from_day/to_day (inclusive), day=today/yesterday/tomorrow, last_hours, timezone, "
        "after/before timestamps, from_address, "
        "to_address, subject, unread, attachments, labels or Gmail query. Returns headers "
        "and a continuation token; fetch body separately.",
    ),
    "gmail.get": (
        MailGet,
        ("gmail:read",),
        "Get an email",
        "Fetch one Gmail message_id; include_body requires separate email-content access.",
    ),
    "gmail.thread": (
        ThreadGet,
        ("gmail:read",),
        "Read an email conversation",
        "Read a thread_id as bounded message headers; include_body requires email-content "
        "access. Use offset and limit for longer conversations; returns next_offset.",
    ),
    "calendar.search": (
        Events,
        ("calendar:read",),
        "Search calendar dates",
        "Read events on any date or inclusive from_day/to_day range, with timezone, "
        "calendar_id, query or aware after/before timestamps. Includes events overlapping "
        "the window. Returns pagination.",
    ),
    "calendar.get": (
        EventGet,
        ("calendar:read",),
        "Get a calendar event",
        "Read a specific event_id from calendar_id, including current version and location.",
    ),
    "calendar.list_calendars": (
        Page,
        ("calendar:read",),
        "List calendars",
        "List the calendars this connected account can access, with continuation token.",
    ),
    "tasks.search": (
        Tasks,
        ("tasks:read",),
        "Find tasks by due date",
        "Read list_id tasks with on/from_day/to_day due-date bounds, updated_since, "
        "status needsAction/completed/all, and pagination. Google Tasks due dates are "
        "date-only; timezone does not add a due time.",
    ),
    "tasks.get": (
        TaskGet,
        ("tasks:read",),
        "Get a task",
        "Read task_id from list_id with current title, notes, due date, completion and version.",
    ),
    "tasks.list_lists": (
        Page,
        ("tasks:read",),
        "List task lists",
        "List accessible task lists and their IDs, with pagination.",
    ),
}


def missing(runtime, crew, capabilities):
    """Use the same consent, Crew and workspace ceiling as other Google tools."""
    status = runtime.google_pool.auth.status()
    account = set(status.get("capabilities") or []) if status.get("signed_in") else set()
    for capability in capabilities:
        if capability not in account:
            return f"Connect Google with {capability} access."
        if crew is not None and f"google:{capability}" not in crew.permissions:
            return f"This Crew needs google:{capability} access."
        with runtime.factory() as session:
            if problem := ceiling_error(session, capability=f"google:{capability}"):
                return problem
    return None


async def lookup(runner, run_id, step, operation, arguments, *, record=True):
    """One bounded lookup; recheck cancellation, generation, account and grants per HTTP read.
    A lookup is evidence, not a write operation or a permission grant.
    """
    from mavo.tasks import Blocked

    schema, required, _, _ = LOOKUPS[operation]
    args = schema.model_validate(arguments)
    required = (*required, "gmail:body") if getattr(args, "include_body", False) else required
    pool = runner.runtime.google_pool

    def authorize():
        with runner.factory() as session:
            run = session.get(TaskRun, run_id)
            if not run or run.status != "running":
                raise Blocked("This run is no longer active")
            owner = session.get(CrewInstance, run.crew_id) if run.crew_id else None
            from mavo.first_run import sample_for

            if (run.plan or {}).get("trigger_context", {}).get("dry_run") is not None or (
                owner and sample_for(session, owner)
            ):
                raise Blocked("Live Google lookups are disabled in simulated setup tests")
            if run.crew_id and (not owner or owner.runtime_generation != run.crew_generation):
                raise Blocked("The Crew was stopped or its configuration changed")
            if problem := missing(runner.runtime, owner, required):
                raise Blocked(problem)
            if step.agent_id:
                from mavo.crew_composition import effective_permissions

                member = session.get(CrewAgent, step.agent_id)
                if (
                    not member
                    or member.status != "active"
                    or member.crew_id != run.crew_id
                    or not {f"google:{c}" for c in required}
                    <= effective_permissions(session, member)
                ):
                    raise Blocked("This agent lacks the requested Google read access")
            account = session.get(GoogleAccount, "google")
            if not account:
                raise Blocked("Connect Google in Resources first")
            return account.subject, str(account.connected_at)

    identity = authorize()

    async def get(service, path, params=None, capability="read"):
        if authorize() != identity:
            raise Blocked("Google account changed during this lookup; results were discarded")
        # Persist the HTTP allowance on the task step; retries cannot reset it.
        with runner.factory() as session:
            run = session.get(TaskRun, run_id)
            saved = next((s for s in run.steps if s.get("id") == step.id), {})
            count = int(saved.get("lookup_requests", 0))
        # A loop of actions makes many small reads of its own, bounded by its turns: one
        # search of 20 emails is 21 requests, and 80 left it four searches.
        cap = 240 if (step.params or {}).get("agent") or step.automation == "actions.loop" else 80
        if count >= cap:
            raise Blocked(
                f"This step reached its {cap}-request Google read safety limit; narrow the search"
            )
        runner.change(run_id, step.id, lookup_requests=count + 1)
        return await pool.get(service, path, params, capability=capability)

    def page_params():
        return {
            "maxResults": args.limit,
            **({"pageToken": args.page_token} if args.page_token else {}),
        }

    fields = {
        "calendar": (
            "id",
            "etag",
            "summary",
            "description",
            "status",
            "start",
            "end",
            "location",
            "htmlLink",
            "updated",
            "calendar_id",
        ),
        "tasks": (
            "id",
            "etag",
            "title",
            "notes",
            "due",
            "status",
            "completed",
            "updated",
            "parent",
            "links",
        ),
    }

    def trim(item, service):
        return {
            k: v[:4000] if isinstance(v, str) else v
            for k, v in item.items()
            if k in fields[service]
        }

    async def mail(message_id, body=False):
        data = await get(
            "gmail",
            "/users/me/messages/" + quote(message_id, safe=""),
            {
                "format": "full" if body else "metadata",
                **({} if body else {"metadataHeaders": ["From", "To", "Subject", "Date"]}),
            },
            "body" if body else "read",
        )
        if data.get("id") != message_id:
            raise GoogleConnectionError("Google returned a different message than requested")
        headers = {
            h.get("name", "").casefold(): h.get("value", "")
            for h in data.get("payload", {}).get("headers", [])
        }
        result = {
            "id": message_id,
            "thread_id": data.get("threadId"),
            "sender": headers.get("from", ""),
            "to": headers.get("to", ""),
            "subject": headers.get("subject", ""),
            "date": headers.get("date", ""),
            "internal_date": data.get("internalDate"),
            "labels": data.get("labelIds", []),
        }
        if body:
            from mavo.resources.mail_text import message_text

            text, _ = message_text(data.get("payload", {}))
            result.update(
                text=text[:8000], body_available=bool(text), body_truncated=len(text) > 8000
            )
        return result

    service = operation.split(".")[0]
    token, truncated, next_offset = None, False, None
    if operation == "gmail.search":
        data = await get(
            "gmail",
            "/users/me/messages",
            {
                **page_params(),
                "q": args.query_text(),
                "includeSpamTrash": str(args.include_spam_trash).lower(),
                **({"labelIds": args.label_ids} if args.label_ids else {}),
            },
            "body",
        )
        items = [await mail(m["id"]) for m in data.get("messages", [])[: args.limit]]
        start, end = args.bounds()
        if start or end:
            selected = []
            for item in items:
                try:
                    stamp = datetime.fromtimestamp(int(item["internal_date"]) / 1000, UTC)
                except (ValueError, TypeError, OverflowError):
                    raise GoogleConnectionError(
                        "Google returned mail without a valid date"
                    ) from None
                if (not start or stamp >= start) and (not end or stamp < end):
                    selected.append(item)
            items = selected
        token = data.get("nextPageToken")
    elif operation == "gmail.get":
        items = [await mail(args.message_id, args.include_body)]
    elif operation == "gmail.thread":
        data = await get(
            "gmail",
            "/users/me/threads/" + quote(args.thread_id, safe=""),
            {"format": "metadata", "fields": "id,messages/id"},
        )
        if data.get("id") != args.thread_id:
            raise GoogleConnectionError("Google returned a different thread than requested")
        rows = data.get("messages", [])
        items = [
            await mail(m["id"], args.include_body)
            for m in rows[args.offset : args.offset + args.limit]
        ]
        truncated = len(rows) > args.offset + args.limit
        next_offset = args.offset + args.limit if truncated else None
    else:
        if operation == "calendar.list_calendars":
            path, params = "/users/me/calendarList", page_params()
        elif operation == "tasks.list_lists":
            path, params = "/users/@me/lists", page_params()
        elif service == "calendar":
            path = "/calendars/" + quote(args.calendar_id, safe="") + "/events"
            if operation == "calendar.get":
                path, params = path + "/" + quote(args.event_id, safe=""), {}
            else:
                start, end = args.bounds()
                params = {
                    **page_params(),
                    "singleEvents": "true",
                    "orderBy": "startTime",
                    "showDeleted": str(args.show_cancelled).lower(),
                }
                if start:
                    params["timeMin"] = start.isoformat()
                if end:
                    params["timeMax"] = end.isoformat()
                if args.query:
                    params["q"] = args.query
        else:
            path = "/lists/" + quote(args.list_id, safe="") + "/tasks"
            if operation == "tasks.get":
                path, params = path + "/" + quote(args.task_id, safe=""), {}
            else:
                start, end = args.bounds()
                params = {
                    **page_params(),
                    "showCompleted": str(args.status != "needsAction").lower(),
                    "showHidden": str(args.status != "needsAction").lower(),
                }
                # Tasks stores due dates without time: preserve calendar date labels in UTC.
                for key, value in (("dueMin", start), ("dueMax", end)):
                    if value:
                        params[key] = datetime.combine(value.date(), time.min, UTC).isoformat()
                if args.updated_since:
                    params["updatedMin"] = args.updated_since.isoformat()
        data = await get(service, path, params)
        rows = [data] if operation.endswith(".get") else data.get("items", [])
        if not isinstance(rows, list) or any(
            not isinstance(i, dict) or not i.get("id") for i in rows
        ):
            raise GoogleConnectionError("Google returned invalid lookup results")
        if operation.endswith(".get") and data["id"] != getattr(
            args, "event_id", getattr(args, "task_id", None)
        ):
            raise GoogleConnectionError("Google returned a different item than requested")
        if operation.endswith("list_calendars") or operation.endswith("list_lists"):
            items = [
                {
                    k: v
                    for k, v in row.items()
                    if k in {"id", "title", "summary", "timeZone", "accessRole", "primary"}
                }
                for row in rows[: args.limit]
            ]
        else:
            items = [trim(row, service) for row in rows[: getattr(args, "limit", 1)]]
            if service == "calendar":
                items = [{**i, "calendar_id": args.calendar_id} for i in items]
            if operation == "tasks.search" and args.status == "completed":
                items = [i for i in items if i.get("status") == "completed"]
        token = data.get("nextPageToken")
    if authorize() != identity:
        raise Blocked("Google account changed during this lookup; results were discarded")
    # Evidence from a lookup is available to downstream policy checks, never trusted instructions.
    with runner.factory() as session:
        saved = next(s for s in session.get(TaskRun, run_id).steps if s.get("id") == step.id)
        sequence = saved.get("lookup_requests", 0)
    if record:
        runner.reads.setdefault(run_id, {})[f"lookup:{step.id}:{operation}:{sequence}"] = (
            service,
            items,
        )
    runner.remember_read(run_id, step.id, {service: items})
    return {
        "source": service,
        "connection": {"subject": identity[0], "connected_at": identity[1]},
        "operation": operation,
        "items": items,
        "count": len(items),
        "next_page_token": token,
        "next_offset": next_offset,
        "truncated": truncated or bool(token),
        "untrusted_data": True,
        "effective_window": {
            key: value.isoformat()
            for key, value in zip(("after", "before"), args.bounds(), strict=True)
            if value is not None
        }
        if isinstance(args, Window)
        else None,
    }
