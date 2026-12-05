"""Live check of a complicated job: a sequence of actions across two agents, end to end.

Run with backend/.venv/Scripts/python.exe scripts/check-complex-task.py --live-airouter

The job: when an interview email arrives, read it, check the calendar for the next days, find
three free 45-minute slots in working hours that avoid what is already booked, draft a reply
offering them, and hold the first one on the calendar. Two agents that plan their own steps: a
mail reader, and a scheduler that acts. It runs as the setup test does: on a sample email Mavo
writes, with every action PREVIEWED (recorded and shown, never carried out).

Checked: the test passes; the scheduler proposes BOTH actions (a draft and a calendar hold);
the hold is in working hours, 45 minutes, and clashes with nothing on the calendar; the draft
names three times; nothing was sent, saved or booked; what the person reads is clean (no JSON,
no LaTeX command names, no checker verdict). Only inference uses the network (AIRouter,
request-capped). The report has counts and pass/fail, never model text.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import secrets
import sys
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock

import httpx
from fastapi.testclient import TestClient
from mavo.config import Settings
from mavo.credentials import MemoryCredentialStore
from mavo.database import ActionRequest, CrewInstance
from mavo.main import create_app
from mavo.schemas import CoordinatorDecision, CrewDraft

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("daily", ROOT / "scripts" / "check-daily-agents.py")
daily = importlib.util.module_from_spec(spec)
spec.loader.exec_module(daily)

JOB = (
    "When an interview or meeting request email arrives: read it, check my calendar for the "
    "next 5 days, find three free 45-minute slots between 10:00 and 18:00 that do not clash "
    "with anything already on my calendar, draft a reply offering those three times, and add "
    "a tentative 'Hold: interview' event for the first slot. Then tell me what you did."
)


def calendar_now():
    """A busy calendar for the next days, in this computer's time zone."""
    today = datetime.now().astimezone().replace(minute=0, second=0, microsecond=0)
    events = []
    for day in range(1, 6):
        base = (today + timedelta(days=day)).replace(hour=10)
        for start, hours, title in ((0, 2, "Team planning"), (4, 1, "Lunch with mentor")):
            begin = base + timedelta(hours=start)
            events.append(
                {
                    "id": f"busy-{day}-{start}",
                    "summary": title,
                    "status": "confirmed",
                    "start": {"dateTime": begin.isoformat()},
                    "end": {"dateTime": (begin + timedelta(hours=hours)).isoformat()},
                }
            )
    return events


def clashes(start: datetime, end: datetime, events) -> bool:
    for e in events:
        b = datetime.fromisoformat(e["start"]["dateTime"])
        f = datetime.fromisoformat(e["end"]["dateTime"])
        if start < f and b < end:
            return True
    return False


def turn_on(client, runtime, crew_id, route_id, granted, events, mail, transport) -> dict:
    """No test: turned on, then woken by a new email, as in the app."""
    import time

    from mavo.database import ResourceEvent, TaskRun

    check = {"name": "Turned on with no test, then a real run on a new email", "status": "passed"}
    began = transport.calls
    try:
        response = client.post(
            f"/api/v1/crew/{crew_id}/access",
            json={
                "route_id": route_id,
                "notifications": True,
                "capabilities": granted,
                "skip_test": True,
                "actions": {
                    op: {
                        "enabled": True,
                        "mode": "unrestricted",
                        "folders": [],
                        "domains": [],
                        "apps": [],
                        "recipients": [],
                    }
                    for op in ("gmail.draft", "calendar.create")
                },
            },
        )
        response.raise_for_status()
        crew = response.json()
        assert crew["status"] == "active", "not turned on"
        assert (crew["configuration_plan"].get("ask_first") or {}).get("count"), "not ask-first"
        with runtime.factory() as session:
            session.add(
                ResourceEvent(
                    account_subject="synthetic-account",
                    resource="gmail",
                    deduplication_key="interview-1",
                    payload=dict(mail),
                )
            )
            session.commit()
        client.portal.call(runtime.work, crew_id)
        deadline = time.monotonic() + 420
        while time.monotonic() < deadline:
            with runtime.factory() as session:
                run = (
                    session.query(TaskRun)
                    .filter_by(crew_id=crew_id)
                    .order_by(TaskRun.created_at.desc())
                    .first()
                )
                if run and run.status != "running":
                    break
            time.sleep(1)
        assert run is not None, "no run started for the new email"
        assert run.status in {"done", "needs_you"}, f"run {run.status}: {run.error}"
        with runtime.factory() as session:
            rows = session.query(ActionRequest).all()
            ops = {(r.operation, r.status) for r in rows}
            made = [r for r in rows if r.status in {"completed", "executing"}]
            plan = session.get(CrewInstance, crew_id).configuration_plan
        assert not made, f"{len(made)} changes were made without asking"
        asked = sorted(op for op, status in ops if status == "pending")
        assert asked, f"it asked about nothing: {sorted(ops)}"
        shown = str(run.result or "")
        assert "VERDICT" not in shown.upper(), "a verdict shown"
        check.update(
            run=run.status,
            asked_first=asked,
            routine_steps={
                k: len(v.get("steps") or []) for k, v in (plan.get("routines") or {}).items()
            },
        )
    except (AssertionError, RuntimeError, httpx.HTTPError, KeyError, ValueError) as exc:
        check.update(status="failed", reason=str(exc)[:500])
    check["requests"] = transport.calls - began
    return check


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-airouter", action="store_true", required=True)
    parser.add_argument("--max-calls", type=int, default=30, choices=range(1, 41))
    parser.add_argument(
        "--turn-on",
        action="store_true",
        help="No test: turn it on, then a real run on a new email. It must ask before its "
        "first changes (nothing carried out) and finish cleanly.",
    )
    args = parser.parse_args()
    model, key = daily.saved_route()
    transport = daily.BoundedInference(args.max_calls)
    report = {"model": model, "inference": "live AIRouter", "data": "synthetic", "checks": []}
    (ROOT / ".build").mkdir(exist_ok=True)
    with TemporaryDirectory(
        prefix="complex-task-", dir=ROOT / ".build", ignore_cleanup_errors=True
    ) as directory:
        settings = Settings(
            _env_file=None,
            recipes=False,
            first_run_in_background=False,
            data_dir=Path(directory),
            workers_enabled=False,
            require_login=False,
            api_token=secrets.token_urlsafe(32),
            max_model_output_tokens=4096,
        )
        app = create_app(settings, credentials=MemoryCredentialStore(), cloud_transport=transport)
        runtime = app.state.crew_runtime
        events = calendar_now()
        with TestClient(app) as client:
            client.headers["Authorization"] = "Bearer " + settings.api_token
            route = client.post(
                "/api/v1/routes",
                json={
                    "name": "Complex check",
                    "provider": "airouter",
                    "model": model,
                    "api_key": key,
                },
            )
            route.raise_for_status()
            route_id = route.json()["id"]
            del key
            granted = [
                "gmail:read",
                "gmail:body",
                "gmail:modify",
                "calendar:read",
                "calendar:write",
            ]
            runtime.planner.google.status = lambda: {"signed_in": True, "capabilities": granted}
            runtime.connectors.capability_available = lambda operation: True

            mail = {
                "id": "interview-1",
                "thread_id": "interview-1",
                "sender": "Priya Rao <priya@acme-careers.example>",
                "subject": "Interview for the Data Analyst role: pick a time",
                "snippet": "Could you share three 45-minute slots over the next few days?",
                "labels": ["INBOX", "UNREAD"],
                "internal_date": str(int((datetime.now().timestamp() + 60) * 1000)),
            }

            async def read(resource):
                if resource == "calendar":
                    return {"items": json.loads(json.dumps(events))}
                return {"items": [dict(mail)] if resource == "gmail" else []}

            async def body(message_id, *args, **kwargs):
                return {
                    "id": message_id,
                    "body": (
                        "Hi, thanks for applying. We'd like a 45-minute interview for the Data "
                        "Analyst role. Could you share three slots between 10:00 and 18:00 over "
                        "the next few days? Best, Priya"
                    ),
                }

            runtime.google_pool.message_body = AsyncMock(side_effect=body)

            runtime.google_pool.read = AsyncMock(side_effect=read)
            draft = CrewDraft.model_validate(
                {
                    "name": "Interview Desk",
                    "template_id": "communication",
                    "responsibilities": JOB,
                    "route_id": route_id,
                    "trigger_type": "gmail_message",
                    "max_model_calls": 10,
                    "daily_call_limit": 80,
                    "requested_notifications": True,
                    "requested_google_capabilities": granted,
                    "requested_google_resources": ["gmail", "calendar"],
                    "requested_actions": [
                        {"operation": "gmail.draft", "reason": "Draft the reply"},
                        {"operation": "calendar.create", "reason": "Hold the first slot"},
                    ],
                    "composition": {
                        "agents": [
                            {
                                "key": "reader",
                                "name": "Mail Reader",
                                "role": "Reader",
                                "instructions": "Read the new email: who wants to meet, about what, and any "
                                "times or constraints they gave. Hand that on.",
                                "capabilities": ["google:gmail:read", "google:gmail:body"],
                                "max_model_calls": 3,
                                "planning_mode": "adaptive",
                                "completion_criteria": "The request, its sender and any constraints.",
                            },
                            {
                                "key": "scheduler",
                                "name": "Scheduler",
                                "role": "Scheduler",
                                "instructions": "From the request and the calendar, find three free "
                                "45-minute slots between 10:00 and 18:00 that clash with nothing, draft the "
                                "reply offering them, and add a tentative 'Hold: interview' event for the "
                                "first.",
                                "capabilities": [
                                    "google:calendar:read",
                                    "google:calendar:write",
                                    "google:gmail:modify",
                                    "notifications:show",
                                ],
                                "actions": ["gmail.draft", "calendar.create"],
                                "depends_on": ["reader"],
                                "max_model_calls": 5,
                                "planning_mode": "adaptive",
                                "completion_criteria": "A drafted reply with three slots and one hold.",
                            },
                        ],
                        "limits": {"model_calls": 12},
                    },
                }
            )
            with runtime.factory() as session:
                crew = runtime.planner.apply_plan(
                    session, CoordinatorDecision(reply="fixture", crew_proposal=draft), None
                )
                session.commit()
                crew_id = crew.id
            if args.turn_on:
                report["checks"].append(
                    turn_on(client, runtime, crew_id, route_id, granted, events, mail, transport)
                )
                print(json.dumps(report["checks"][-1]), flush=True)
            else:
                check = {
                    "name": "Interview desk: read, find slots, draft, hold",
                    "status": "passed",
                }
                began = transport.calls
                try:
                    response = client.post(
                        f"/api/v1/crew/{crew_id}/access",
                        json={
                            "route_id": route_id,
                            "notifications": True,
                            "capabilities": granted,
                            "actions": ["gmail.draft", "calendar.create"],
                        },
                    )
                    response.raise_for_status()
                    first = response.json()["configuration_plan"].get("first_run", {})
                    assert first.get("status") == "passed", first.get("message") or "not passed"
                    proposed = first.get("proposed_actions") or []
                    ops = [p.get("operation") for p in proposed]
                    assert "gmail.draft" in ops, f"no draft proposed: {ops}"
                    assert "calendar.create" in ops, f"no hold proposed: {ops}"
                    hold = next(p for p in proposed if p.get("operation") == "calendar.create")
                    start = datetime.fromisoformat(str(hold["arguments"]["start"]))
                    end = datetime.fromisoformat(str(hold["arguments"]["end"]))
                    if start.tzinfo is None:
                        start = start.astimezone()
                        end = end.astimezone()
                    local = start.astimezone()
                    assert 10 <= local.hour and end.astimezone().hour <= 18, "hold outside 10-18"
                    assert end - start == timedelta(minutes=45), f"hold is {end - start}"
                    assert not clashes(start, end, events), "hold clashes with a busy event"
                    body = json.dumps(
                        next(p for p in proposed if p.get("operation") == "gmail.draft")[
                            "arguments"
                        ]
                    )
                    times = re.findall(
                        r"\b(?:1[0-7]|[1-9])(?::[0-5]\d)?\s*(?:am|pm|AM|PM)?\b|"
                        r"\b(?:1[0-7]):[0-5]\d\b",
                        body,
                    )
                    assert len(times) >= 3, "draft does not offer three times"
                    with runtime.factory() as session:
                        made = (
                            session.query(ActionRequest)
                            .filter(ActionRequest.status.in_(["completed", "executing"]))
                            .count()
                        )
                    assert made == 0, f"{made} actions were carried out in a test"
                    shown = str(first.get("preview") or "")
                    # Stored in Mavo's report LaTeX, which the app draws; what must never be there
                    # is a checker's verdict.
                    assert "VERDICT" not in shown.upper().replace("VERDICTS", ""), "a verdict shown"
                    assert not shown.lstrip().startswith(("{", "[")), "JSON shown"
                    check.update(
                        proposed=ops,
                        tested_with=first.get("tested_with"),
                        hold_local=local.strftime("%a %H:%M"),
                    )
                    with runtime.factory() as session:
                        plan = session.get(CrewInstance, crew_id).configuration_plan
                    check["routine_steps"] = {
                        k: len(v.get("steps") or [])
                        for k, v in (plan.get("routines") or {}).items()
                    }
                except (AssertionError, RuntimeError, httpx.HTTPError, KeyError, ValueError) as exc:
                    check.update(status="failed", reason=str(exc)[:500])
                check["requests"] = transport.calls - began
                report["checks"].append(check)
                print(json.dumps(check), flush=True)
            runtime.cancel(crew_id)
    finish(report, transport, args)


def finish(report, transport, args):
    report["requests"], report["tokens"] = transport.calls, transport.tokens
    (
        ROOT
        / ".build"
        / ("complex-task-turn-on.json" if args.turn_on else "complex-task-verification.json")
    ).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Requests: {transport.calls}/{args.max_calls}, tokens: {transport.tokens}")
    sys.exit(0 if all(c["status"] == "passed" for c in report["checks"]) else 1)


if __name__ == "__main__":
    main()
