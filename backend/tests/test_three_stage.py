"""Every new agent runs in three stages: gather (code), think (its planner, and a checker that
reviews any changes), do (code, shown live). No model fetches or acts; none plans tool calls."""

import json
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from mavo.crew_composition import dispatch, set_composition
from mavo.database import ActionRequest, CrewInstance, TaskRun, utcnow
from tests.test_actions import action_env  # noqa: F401
from tests.test_crew_v2 import composition, seed, spec
from tests.test_tasks import wait

BUSY = utcnow().replace(minute=0, second=0, microsecond=0) + timedelta(days=1, hours=1)
FREE = BUSY + timedelta(hours=3)
EVENTS = [
    {
        "id": "busy",
        "summary": "Team planning",
        "start": {"dateTime": BUSY.isoformat()},
        "end": {"dateTime": (BUSY + timedelta(hours=1)).isoformat()},
    }
]


def run(
    action_env,
    chat,
    *,
    actions=("calendar.create",),
    permissions=None,
    woke=None,
    plan=None,
    mail=(),
    sources=None,
):
    client, auth, engine, state = action_env
    runtime = client.app.state.crew_runtime
    found = {"calendar": EVENTS, "gmail": list(mail), **(sources or {})}
    runtime.google_pool.read = AsyncMock(side_effect=lambda r: {"items": found.get(r, [])})
    runtime.router.chat = chat
    with runtime.factory() as session:
        crew = seed(session)
        crew.permissions = permissions or [
            "model:invoke",
            "google:calendar:read",
            "google:calendar:write",
        ]
        crew.configuration_plan = {
            **crew.configuration_plan,
            "pipeline": "three_stage",
            **(plan or {}),
        }
        set_composition(session, crew, composition(spec("planner", actions=list(actions))))
        runtime.actions.rules.inherit_requested(session, crew, list(actions))
        crew_id = crew.id
        session.commit()
    client.portal.call(dispatch, runtime, crew_id)
    with runtime.factory() as session:
        run_id = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == crew_id))
    return wait(client, auth, run_id), runtime, crew_id


def test_gather_think_do_books_a_free_slot_with_a_checked_plan_shown_live(action_env):
    said = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        said.append(system or "")
        if "You are the CHECKER" in (system or ""):
            assert "THE PLANNER'S DECISION" in messages[-1]["content"]
            return json.dumps({"verdict": "pass", "notes": "Free and in hours."})
        assert "Team planning" in messages[-1]["content"]  # gathered by code, given to it
        assert "calendar.create" in system and "WHAT YOU MAY DO" in system
        return json.dumps(
            {
                "report": "Booked \\textbf{Interview} tomorrow.",
                "alert": "Interview booked for tomorrow.",
                "actions": [
                    {
                        "operation": "calendar.create",
                        "arguments": {
                            "summary": "Interview",
                            "start": FREE.isoformat(),
                            "end": (FREE + timedelta(minutes=45)).isoformat(),
                        },
                        "why": "free slot",
                    }
                ],
            }
        )

    result, runtime, crew_id = run(action_env, chat)
    assert result["status"] in {"done", "needs_you"}, result
    assert len(said) == 2  # the planner, then the checker: no tool-planning, no extra turns
    steps = {s["id"]: s for s in result["steps"]}
    assert steps["get_calendar"]["status"] == "done"  # gathered by code
    assert [t["who"] for t in steps["think"]["conversation"]] == ["Planner", "Checker"]
    live = [t for t in steps["do"].get("thinking") or [] if t.get("tool") == "action"]
    # Its line was shown running and is updated in place when it finished: one line, done.
    assert len(live) == 1 and live[0]["outcome"] != "running"
    with runtime.factory() as session:
        rows = session.scalars(select(ActionRequest)).all()
        assert [r.operation for r in rows] == ["calendar.create"]
    # Said once: the report, not the alert's shorter copy of it as well.
    assert "Booked" in result["result"] and "Interview booked for tomorrow." not in result["result"]


def test_a_checker_that_asks_for_a_fix_gets_one_and_a_busy_time_is_never_booked(action_env):
    turns = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append("checker" if "You are the CHECKER" in (system or "") else "planner")
        if turns[-1] == "checker":
            if BUSY.isoformat()[:16] in messages[-1]["content"].rsplit("DECISION", 1)[-1]:
                return json.dumps({"verdict": "fix", "notes": "That clashes with Team planning."})
            return json.dumps({"verdict": "pass", "notes": "Free now."})
        when = BUSY if len(turns) == 1 else FREE
        return json.dumps(
            {
                "report": "Booked.",
                "alert": None,
                "actions": [
                    {
                        "operation": "calendar.create",
                        "arguments": {
                            "summary": "Interview",
                            "start": when.isoformat(),
                            "end": (when + timedelta(minutes=30)).isoformat(),
                        },
                    }
                ],
            }
        )

    result, runtime, _ = run(action_env, chat)
    assert turns == ["planner", "checker", "planner", "checker"]  # the fix is checked too
    with runtime.factory() as session:
        row = session.scalars(select(ActionRequest)).one()
        assert row.arguments["start"].startswith(FREE.isoformat()[:16])
        assert row.status == "completed"  # the checker passed the fix: it went ahead


def test_a_fix_the_checker_still_rejects_waits_for_the_person(action_env):
    """A planner told "don't book Saturday, offer weekdays" booked nothing but still wrote
    "Yes, Saturday works" to the sender, and the email went out unchecked. A fix is checked; one
    the checker still rejects is held for the person's OK, never sent on its own."""
    turns = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append("checker" if "You are the CHECKER" in (system or "") else "planner")
        if turns[-1] == "checker":
            return json.dumps({"verdict": "fix", "notes": "Saturday is outside working days."})
        return json.dumps(
            {
                "report": "I'll reply.",
                "alert": None,
                "actions": [
                    {
                        "operation": "calendar.create",
                        "arguments": {
                            "summary": "Meeting",
                            "start": FREE.isoformat(),
                            "end": (FREE + timedelta(minutes=30)).isoformat(),
                        },
                    }
                ],
            }
        )

    result, runtime, _ = run(action_env, chat)
    assert turns == ["planner", "checker", "planner", "checker"]
    with runtime.factory() as session:
        row = session.scalars(select(ActionRequest)).one()
        assert row.status == "pending"  # waits for the person; nothing done on its own
    talk = {s["id"]: s for s in result["steps"]}["think"]["conversation"]
    assert [t["who"] for t in talk] == ["Planner", "Checker", "Planner", "Checker"]


def test_only_reading_needs_no_checker_and_an_action_it_may_not_take_is_never_done(action_env):
    turns = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append(1)
        return json.dumps(
            {
                "report": "Your day: one meeting.",
                "alert": None,
                "actions": [{"operation": "gmail.send", "arguments": {"to": "x@example.com"}}],
            }
        )

    result, runtime, _ = run(action_env, chat, actions=())
    assert len(turns) == 2  # it proposed something: checked, then refused by code anyway
    assert "not allowed for this agent" in result["result"]
    with runtime.factory() as session:
        assert not session.scalars(select(ActionRequest)).all()


def test_new_agents_are_made_in_three_stages(action_env):
    from mavo.schemas import CoordinatorDecision, CrewDraft

    client, _, _, _ = action_env
    runtime = client.app.state.crew_runtime
    runtime.three_stage = True  # on in the app (config.three_stage)
    draft = CrewDraft.model_validate(
        {
            "name": "Desk",
            "template_id": "communication",
            "responsibilities": "Book meetings.",
            "trigger_type": "gmail_message",
            "requested_google_resources": ["gmail"],
            "requested_google_capabilities": ["gmail:read"],
        }
    )
    with runtime.factory() as session:
        crew = runtime.planner.apply_plan(
            session, CoordinatorDecision(reply="x", crew_proposal=draft), None
        )
        assert crew.configuration_plan["pipeline"] == "three_stage"
        session.rollback()
    assert CrewInstance


def test_it_learns_what_its_checker_corrected_and_what_the_person_turned_down(action_env):
    from types import SimpleNamespace

    from mavo.agent_life import turned_down
    from mavo.three_stage import lessons_of

    turns = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append("checker" if "You are the CHECKER" in (system or "") else "planner")
        if turns[-1] == "checker":
            if BUSY.isoformat()[:16] in messages[-1]["content"].rsplit("DECISION", 1)[-1]:
                return json.dumps({"verdict": "fix", "notes": "That clashes with Team planning."})
            return json.dumps({"verdict": "pass", "notes": "Free now."})
        when = BUSY if len(turns) == 1 else FREE
        return json.dumps(
            {
                "report": "Booked.",
                "actions": [
                    {
                        "operation": "calendar.create",
                        "arguments": {
                            "summary": "Interview",
                            "start": when.isoformat(),
                            "end": (when + timedelta(minutes=30)).isoformat(),
                        },
                    }
                ],
            }
        )

    result, runtime, crew_id = run(action_env, chat)
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        assert "clashes with Team planning" in lessons_of(session, crew)
        turned_down(
            session,
            SimpleNamespace(
                crew_id=crew_id, operation="gmail.send", target_summary="Email to ravi@example.com"
            ),
        )
        session.flush()
        assert "turned down: Email to ravi@example.com" in lessons_of(session, crew)


def test_the_room_follows_a_run_stage_by_stage_in_plain_words(action_env):
    """The room shows the run as gather, think, do: each source and how much came in, the
    planner and checker's exchange (never an action's internal name), each action's state."""
    client, auth, _, _ = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew = seed(session)
        crew.configuration_plan = {**crew.configuration_plan, "pipeline": "three_stage"}
        session.add(
            TaskRun(
                id="live-run",
                crew_id=crew.id,
                title="Run",
                request="x",
                status="running",
                plan={
                    "steps": [
                        {
                            "id": "get_calendar",
                            "kind": "read",
                            "source": "calendar",
                            "title": "Get",
                        },
                        {
                            "id": "think",
                            "kind": "automation",
                            "automation": "pipeline.think",
                            "title": "Think it through",
                        },
                        {
                            "id": "do",
                            "kind": "automation",
                            "automation": "pipeline.act",
                            "title": "Do it",
                        },
                    ]
                },
                steps=[
                    {
                        "id": "get_calendar",
                        "status": "done",
                        "output": json.dumps({"items": EVENTS}),
                    },
                    {
                        "id": "think",
                        "status": "done",
                        "conversation": [
                            {"who": "Planner", "said": "Proposes: Create event (Interview)"},
                            {"who": "Checker", "said": "Free and in hours."},
                        ],
                    },
                    {
                        "id": "do",
                        "status": "running",
                        "thinking": [
                            {
                                "tool": "action",
                                "aid": "a1",
                                "op": "calendar.create",
                                "text": "Interview",
                                "outcome": "running",
                            },
                            {
                                "tool": "action",
                                "aid": "a1",
                                "op": "calendar.create",
                                "text": "Interview",
                                "outcome": "waiting",
                            },
                        ],
                    },
                ],
            )
        )
        crew_id = crew.id
        session.commit()
    shown = next(c for c in client.get("/api/v1/crew", headers=auth).json() if c["id"] == crew_id)
    stages = shown["cycle"]["stages"]
    assert [s["stage"] for s in stages] == ["gather", "think", "do"]
    assert stages[0]["count"] == 1 and stages[0]["source"] == "calendar"
    assert [t["who"] for t in stages[1]["conversation"]] == ["Planner", "Checker"]
    assert stages[2]["actions"] == [
        {"op": "calendar.create", "text": "Interview", "outcome": "waiting"}
    ]


def test_the_planners_turn_is_said_in_plain_words():
    from mavo.three_stage import summary_of

    said = summary_of(
        {
            "actions": [
                {"operation": "gmail.draft", "arguments": {"subject": "Interview times"}},
                {"operation": "calendar.create", "arguments": {"summary": "Hold: interview"}},
            ]
        }
    )
    assert "gmail.draft" not in said and "calendar.create" not in said
    assert said.startswith("Proposes:") and "Hold: interview" in said


def test_every_agent_that_fits_is_switched_to_three_stages_at_start(action_env):
    """Agents made before three stages are switched over when Mavo starts; a daily reminder,
    a computer check, a stage in a line and one that browses websites keep their own way."""
    from mavo.three_stage import adopt, fits

    assert fits("interval", "research", ["gmail.send"])
    assert not fits("daily", "schedule", [])
    assert not fits("interval", "computer", [])
    assert not fits("interval", "operator", ["browser.open", "browser.read"])
    assert not fits("interval", "research", [], in_a_line=True)
    client, _, _, _ = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        older = seed(session)
        set_composition(session, older, composition(spec("brief")))
        browsing = CrewInstance(
            name="Credit Meter",
            template_id="operator",
            responsibilities="Check credits",
            provider="ollama",
            model="fixture",
            route_id=older.route_id,
            status="active",
            permissions=["model:invoke"],
            configuration_plan={},
        )
        session.add(browsing)
        session.flush()
        set_composition(session, browsing, composition(spec("look", actions=["browser.read"])))
        session.commit()
        assert adopt(session) == 1
        assert older.configuration_plan["pipeline"] == "three_stage"
        assert "pipeline" not in browsing.configuration_plan
        assert adopt(session) == 0  # once


def test_it_always_has_what_the_person_told_mavo_but_that_alone_never_wakes_it(action_env):
    turns = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append(1)
        return json.dumps({"report": "", "alert": None, "actions": []})

    client, auth, engine, state = action_env
    runtime = client.app.state.crew_runtime
    runtime.google_pool.read = AsyncMock(return_value={"items": []})
    runtime.router.chat = chat
    from mavo.shared_memory import add_fact

    with runtime.factory() as session:
        add_fact(session, "My manager is Ravi", source="Chat")
        crew = seed(session)
        crew.permissions = ["model:invoke", "google:gmail:read"]
        crew.configuration_plan = {**crew.configuration_plan, "pipeline": "three_stage"}
        set_composition(session, crew, composition(spec("brief")))
        crew_id = crew.id
        session.commit()
    client.portal.call(dispatch, runtime, crew_id)
    with runtime.factory() as session:
        run_id = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == crew_id))
    result = wait(client, auth, run_id)
    steps = {s["id"]: s for s in result["steps"]}
    assert steps["get_memory"]["status"] == "done"
    assert steps["think"]["status"] == "skipped" and not turns  # no new mail: no AI call


def test_a_change_waiting_for_the_ok_is_asked_on_the_desktop_and_never_reported_as_done(
    action_env,
):
    """A reply and a booking waited for an OK with no alert, under a report saying "Meeting
    booked ... Rahul was notified". The alert asks; the report says what waits."""
    from mavo.database import ReminderEvent

    async def chat(provider, model, messages, system=None, credential_id=None):
        if "You are the CHECKER" in (system or ""):
            return json.dumps({"verdict": "pass", "notes": "Fine."})
        assert "never as done" in system
        return json.dumps(
            {
                "report": "Meeting booked for Friday.",
                "alert": "Booked and Rahul was notified.",
                "actions": [
                    {
                        "operation": "calendar.create",
                        "arguments": {
                            "summary": "Project planning",
                            "start": FREE.isoformat(),
                            "end": (FREE + timedelta(minutes=30)).isoformat(),
                        },
                    }
                ],
            }
        )

    # Turned on without a test: it asks before its first changes.
    result, runtime, crew_id = run(
        action_env,
        chat,
        plan={"ask_first_choice": True, "ask_first": {"since": utcnow().isoformat(), "count": 3}},
    )
    from mavo.tasks import waiting_of

    with runtime.factory() as session:
        held = session.scalars(select(ActionRequest)).all()
        alerts = session.scalars(
            select(ReminderEvent).where(ReminderEvent.kind == "approval")
        ).all()
        run_row = session.get(TaskRun, result["id"])
        waiting = waiting_of(session, run_row)
    assert [h.status for h in held] == ["pending"]
    # Asked once, as a card on the run's own update: no second alert saying the same thing.
    assert waiting == [held[0].id] and alerts == []
    # The update is the agent's own words; what waits is the card, never fixed text.
    assert "Needs your OK" not in result["result"] and "Waiting for your OK" not in result["result"]


def test_at_start_no_agent_asks_first_any_more(action_env):
    from mavo.three_stage import stop_asking_first

    client, _, _, _ = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew = seed(session)
        crew.configuration_plan = {
            **crew.configuration_plan,
            "ask_first_choice": True,
            "ask_first": {"since": utcnow().isoformat(), "count": 3},
        }
        session.commit()
        assert stop_asking_first(session) == 1
        assert "ask_first" not in crew.configuration_plan
        assert stop_asking_first(session) == 0


def test_no_with_what_to_do_instead_reaches_the_agent_and_is_kept(action_env):
    """ "No, and tell it what to do instead": the change is not made, the agent's next run hears
    what the person said, and it keeps it as a lesson."""
    client, auth, _, _ = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew = seed(session)
        crew.configuration_plan = {**crew.configuration_plan, "pipeline": "three_stage"}
        row = ActionRequest(
            crew_id=crew.id,
            operation="calendar.create",
            arguments={"summary": "Focus block"},
            status="pending",
            account_subject="local",
            source="agent",
            fingerprint="f",
            policy_revision="r",
            target_summary="Focus block, Thu 10:00",
        )
        session.add(row)
        session.commit()
        crew_id, action_id = crew.id, row.id
    said = client.post(
        f"/api/v1/actions/{action_id}/reject",
        headers=auth,
        json={"note": "Make it 45 minutes, after lunch"},
    )
    assert said.status_code == 200, said.text
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        assert session.get(ActionRequest, action_id).status == "rejected"
        assert "after lunch" in crew.observation["user_messages"][-1]
        assert "They said: Make it 45 minutes" in crew.configuration_plan["lessons"]["planner"][-1]
    again = client.post(f"/api/v1/actions/{action_id}/reject", headers=auth)
    assert again.status_code == 409  # already answered


def test_the_alert_offers_the_planners_own_answers_and_one_tells_it_what_instead(action_env):
    """The buttons on a waiting change are the planner's likely answers, not fixed ones; a
    "go" answer approves it as written, any other is told to the agent."""
    from mavo.google_actions import answer_waiting

    async def chat(provider, model, messages, system=None, credential_id=None):
        if "You are the CHECKER" in (system or ""):
            return json.dumps({"verdict": "pass", "notes": "Fine."})
        assert '"choices"' in system
        return json.dumps(
            {
                "report": "I'll book planning.",
                "alert": None,
                "actions": [
                    {
                        "operation": "calendar.create",
                        "arguments": {
                            "summary": "Project planning",
                            "start": FREE.isoformat(),
                            "end": (FREE + timedelta(minutes=30)).isoformat(),
                        },
                        "choices": [
                            {"say": "Yes, book it", "go": True},
                            {"say": "Make it Friday instead", "go": False},
                        ],
                    }
                ],
            }
        )

    result, runtime, crew_id = run(
        action_env,
        chat,
        plan={"ask_first_choice": True, "ask_first": {"since": utcnow().isoformat(), "count": 3}},
    )
    client, auth, _, _ = action_env
    waiting = [
        a for a in client.get("/api/v1/actions", headers=auth).json() if a["status"] == "pending"
    ]
    assert [a["choices"] for a in waiting] == [
        [{"say": "Yes, book it", "go": True}, {"say": "Make it Friday instead", "go": False}]
    ]
    said = answer_waiting(runtime.actions, waiting[0]["id"], 1)
    assert said == "Told it: Make it Friday instead"
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        assert session.get(ActionRequest, waiting[0]["id"]).status == "rejected"
        assert "Make it Friday instead" in crew.observation["user_messages"][-1]
    gone = answer_waiting(runtime.actions, waiting[0]["id"], 0)
    assert gone == "This change is no longer waiting."


def test_an_agent_that_reads_nothing_still_thinks_every_run(action_env):
    """A poem-mailer reads no sources: "nothing new" skipped its thinking on every run, so it
    never wrote or sent anything."""
    calls = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        calls.append(system)
        return json.dumps({"report": "Wrote today's poem.", "alert": None, "actions": []})

    result, _, _ = run(action_env, chat, actions=(), permissions=["model:invoke"])
    assert calls and "PLANNER" in calls[0]
    assert "Wrote today's poem." in result["result"]


def test_an_agent_reads_contacts_drive_and_youtube_when_it_may(action_env):
    """Contacts, Drive and YouTube are gathered like mail when the agent may read them
    (YouTube could be granted but was never read)."""
    seen = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        seen.append(messages[-1]["content"])
        return json.dumps({"report": "Read them.", "alert": None, "actions": []})

    sources = {
        "contacts": [{"id": "p1", "name": "Rahul Mehta", "emails": ["rahul@example.com"]}],
        "drive": [{"id": "f1", "name": "Resume.pdf", "modified": "2026-11-18"}],
        "youtube": [{"id": "v1", "title": "New talk on agents", "channel": "PyCon"}],
    }
    result, _, _ = run(
        action_env,
        chat,
        actions=(),
        sources=sources,
        permissions=[
            "model:invoke",
            "google:contacts:read",
            "google:drive:read",
            "google:youtube:read",
        ],
    )
    assert result["status"] == "done", result
    for word in ("Rahul Mehta", "Resume.pdf", "New talk on agents"):
        assert word in seen[0], word


def test_an_agent_that_sends_mail_is_told_which_files_it_may_attach(action_env, tmp_path):
    import mavo.knowledge_files as knowledge_files

    before = knowledge_files.ACTIVE
    knowledge_files.ACTIVE = tmp_path
    knowledge_files.add(tmp_path, "Resume.pdf", b"%PDF-1.4 resume")
    seen = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        seen.append(messages[-1]["content"])
        return json.dumps({"report": "Nothing to send.", "alert": None, "actions": []})

    try:
        run(
            action_env,
            chat,
            actions=("gmail.send",),
            permissions=["model:invoke", "google:gmail:send"],
        )
    finally:
        knowledge_files.ACTIVE = before
    assert "FILES YOU MAY ATTACH" in seen[0] and "Resume.pdf" in seen[0]


def test_an_agents_email_says_it_comes_from_the_persons_assistant(action_env):
    """Safety: whoever reads an agent's email learns it was written by the person's assistant."""
    import base64
    from email import message_from_bytes

    from mavo.google_actions import ASSISTANT_NOTE, with_assistant_note
    from mavo.shared_memory import add_fact

    client, auth, _, state = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        add_fact(session, "My name is Himu", source="Setup")
        session.commit()

    async def chat(provider, model, messages, system=None, credential_id=None):
        if "You are the CHECKER" in (system or ""):
            return json.dumps({"verdict": "pass", "notes": "Fine."})
        return json.dumps(
            {
                "report": "Sent.",
                "alert": None,
                "actions": [
                    {
                        "operation": "gmail.send",
                        "arguments": {
                            "to": "rahul@example.com",
                            "subject": "Hello",
                            "body": "See you Friday.",
                        },
                    }
                ],
            }
        )

    from_rahul = [
        {
            "id": "m1",
            "thread_id": "t1",
            "sender": "Rahul <rahul@example.com>",
            "subject": "Hello",
            "internal_date": "1",
        }
    ]
    state["items"]["/gmail/v1/users/me/messages/m1"] = {
        "id": "m1",
        "threadId": "t1",
        "payload": {
            "headers": [
                {"name": "Subject", "value": "Hello"},
                {"name": "Message-ID", "value": "<rahul1@example.com>"},
            ]
        },
    }
    result, runtime, _ = run(
        action_env,
        chat,
        actions=("gmail.send",),
        mail=from_rahul,
        permissions=["model:invoke", "google:gmail:read", "google:gmail:send"],
    )
    # With no recipients allowed yet, the email waits for the person's OK: approve it.
    from mavo.google_actions import approve_waiting

    with runtime.factory() as session:
        held = session.scalars(
            select(ActionRequest).where(
                ActionRequest.operation == "gmail.send", ActionRequest.status == "pending"
            )
        ).all()
    for row in held:
        approve_waiting(runtime.actions, row.id)
    import time

    for _ in range(100):
        if any(w.url.path.endswith("/messages/send") for w in state["writes"]):
            break
        time.sleep(0.05)
    sends = [w for w in state["writes"] if w.url.path.endswith("/messages/send")]
    assert sends, result.get("result")
    raw = json.loads(sends[-1].content)["raw"]
    body = message_from_bytes(base64.urlsafe_b64decode(raw)).get_payload(decode=True).decode()
    assert "See you Friday." in body
    assert ASSISTANT_NOTE.format("Himu") in body
    assert with_assistant_note(body, "Himu") == body  # never twice


def test_a_change_the_planner_asks_about_waits_with_its_buttons_whatever_its_rule(action_env):
    """ "Tell me if you want me to reply" came as words with nothing to press. A change the
    planner wants a yes to waits for the person's OK, with its answers as buttons, even where
    its rule would let it run on its own."""
    from mavo.database import ReminderEvent

    async def chat(provider, model, messages, system=None, credential_id=None):
        if "You are the CHECKER" in (system or ""):
            return json.dumps({"verdict": "pass", "notes": "Fine."})
        assert "never only ask in words" in system
        return json.dumps(
            {
                "report": "I'll hold planning for your OK.",
                "alert": None,
                "actions": [
                    {
                        "operation": "calendar.create",
                        "ask": True,
                        "arguments": {
                            "summary": "Project planning",
                            "start": FREE.isoformat(),
                            "end": (FREE + timedelta(minutes=30)).isoformat(),
                        },
                        "choices": [
                            {"say": "Yes, book it", "go": True},
                            {"say": "Don't book it", "go": False},
                        ],
                    }
                ],
            }
        )

    result, runtime, _ = run(action_env, chat)  # its rule lets it book on its own
    client, auth, _, _ = action_env
    with runtime.factory() as session:
        held = session.scalars(select(ActionRequest)).all()
        alerts = session.scalars(
            select(ReminderEvent).where(ReminderEvent.kind == "approval")
        ).all()
    assert [h.status for h in held] == ["pending"]
    assert alerts == []  # its card is on the run's update
    waiting = [
        a for a in client.get("/api/v1/actions", headers=auth).json() if a["status"] == "pending"
    ]
    assert [c["say"] for c in waiting[0]["choices"]] == ["Yes, book it", "Don't book it"]
    assert result["result"] == "I'll hold planning for your OK."


def test_a_question_comes_with_buttons_and_the_answer_reaches_its_next_run(action_env):
    """Asked for a résumé it does not have, the agent asks with buttons ("Yes, I'll add it
    first" / "Don't reply"); the person's answer wakes it, and its next run hears it once."""
    from mavo.database import ReminderEvent

    mail = [
        {
            "id": "m1",
            "sender": "Hiring <hr@example.com>",
            "subject": "Shortlisted",
            "thread_id": "t1",
        }
    ]
    heard = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        if "You are the CHECKER" in (system or ""):
            return json.dumps({"verdict": "pass", "notes": "Fine."})
        data = messages[-1]["content"]
        heard.append(data)
        if "THE PERSON ANSWERED" in data:
            return json.dumps(
                {"report": "I'll wait for your résumé.", "alert": None, "actions": []}
            )
        return json.dumps(
            {
                "report": "Hiring asks for your updated résumé.",
                "alert": None,
                "actions": [],
                "ask": {
                    "question": "Reply with your résumé?",
                    "about": "m1",
                    "choices": ["Yes, I'll add it first", "Don't reply"],
                },
            }
        )

    result, runtime, crew_id = run(
        action_env,
        chat,
        woke=mail,
        mail=mail,
        permissions=["model:invoke", "google:calendar:read", "notifications:show"],
        plan={"draft": {"requested_notifications": True}},
    )
    client, auth, _, _ = action_env
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        crew.status = "active"
        session.commit()
        asked = session.scalars(select(ReminderEvent).where(ReminderEvent.kind == "question")).all()
    assert len(asked) == 1 and "Reply with your résumé?" in asked[0].message
    # One message, not two: the run's update is on its question (Telegram showed both).
    assert asked[0].message.startswith("Hiring asks for your updated résumé.")
    with runtime.factory() as session:
        updates = session.scalars(
            select(ReminderEvent).where(
                ReminderEvent.crew_id == crew_id, ReminderEvent.kind == "crew_update"
            )
        ).all()
    assert updates == []
    shown = [
        r for r in client.get("/api/v1/reminders", headers=auth).json() if r["id"] == asked[0].id
    ]
    assert shown and shown[0]["choices"] == ["Yes, I'll add it first", "Don't reply"]
    answer = client.post(
        f"/api/v1/reminders/{asked[0].id}/answer", headers=auth, json={"answer": "Don't reply"}
    )
    assert answer.status_code == 204, answer.text

    client.portal.call(dispatch, runtime, crew_id)
    with runtime.factory() as session:
        latest = session.scalars(
            select(TaskRun).where(TaskRun.crew_id == crew_id).order_by(TaskRun.created_at.desc())
        ).first()
    wait(client, auth, latest.id)
    assert "THE PERSON ANSWERED" in heard[-1] and "Don't reply" in heard[-1]
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        assert not (crew.observation or {}).get("desk_asks")  # used once, never asked again


def test_playbooks_keep_only_their_shape_and_always_have_a_catch_all():
    from mavo.mail_playbooks import CATCH_ALL, tidy

    ops = ["calendar.create", "gmail.send"]
    made = tidy(
        {
            "playbooks": [
                {
                    "name": "Meeting requests",
                    "when": "Someone asks to meet",
                    "how": "Book a free time",
                    "actions": ["calendar.create", "files.delete"],
                },
                {"name": "meeting requests", "when": "dup", "how": "", "actions": []},
                {
                    "name": "Asks for documents",
                    "when": "Someone asks for a file",
                    "how": "Send it",
                    "actions": ["gmail.send"],
                },
            ]
        },
        ops,
    )
    assert [p["name"] for p in made] == ["Meeting requests", "Asks for documents", CATCH_ALL]
    assert made[0]["actions"] == ["calendar.create"]  # never what the agent may not do
    assert made[-1]["actions"] == []
    assert tidy({"playbooks": [{"name": "Only one", "when": "x", "how": "y"}]}, ops) == []
    assert tidy("not json", ops) == []


def test_an_inbox_is_sorted_by_playbook_and_each_kind_is_decided_on_its_own(action_env):
    """One inbox agent, very different mail: the job is split into playbooks once, each new
    email sorted into one, and each kind decided with only its own instructions and emails."""
    mail = [
        {"id": "m1", "sender": "Rahul <rahul@example.com>", "subject": "Can we meet?"},
        {"id": "m2", "sender": "HR <hr@example.com>", "subject": "Send your resume"},
    ]
    calls = {"split": 0, "sort": 0, "parts": []}

    async def chat(provider, model, messages, system=None, credential_id=None):
        if "You organise a Mavo agent's work" in (system or ""):
            calls["split"] += 1
            return json.dumps(
                {
                    "playbooks": [
                        {
                            "name": "Meeting requests",
                            "when": "Someone asks to meet",
                            "how": "Book a free time",
                            "actions": ["calendar.create"],
                        },
                        {
                            "name": "Asks for documents",
                            "when": "Someone asks for a file",
                            "how": "Ask the person first",
                            "actions": [],
                        },
                    ]
                }
            )
        if "You sort a Mavo agent's new emails" in (system or ""):
            calls["sort"] += 1
            return json.dumps({"sorted": {"m1": "Meeting requests", "m2": "Asks for documents"}})
        if "You are the CHECKER" in (system or ""):
            return json.dumps({"verdict": "pass", "notes": "Fine."})
        data = messages[-1]["content"]
        if "THIS PART OF YOUR JOB NOW: Meeting requests" in system:
            calls["parts"].append(("meeting", "m1" in data, "m2" in data))
            return json.dumps(
                {
                    "report": "Rahul wants to meet; I'll book it.",
                    "alert": None,
                    "actions": [
                        {
                            "operation": "calendar.create",
                            "arguments": {
                                "summary": "Meet Rahul",
                                "start": FREE.isoformat(),
                                "end": (FREE + timedelta(minutes=30)).isoformat(),
                            },
                        }
                    ],
                }
            )
        assert "THIS PART OF YOUR JOB NOW: Asks for documents" in system
        calls["parts"].append(("documents", "m1" in data, "m2" in data))
        return json.dumps(
            {
                "report": "HR asks for your resume.",
                "alert": None,
                "actions": [
                    {"operation": "calendar.create", "arguments": {"summary": "not this part's"}}
                ],
            }
        )

    result, runtime, crew_id = run(
        action_env,
        chat,
        mail=mail,
        permissions=[
            "model:invoke",
            "google:calendar:read",
            "google:calendar:write",
            "google:gmail:read",
        ],
    )
    assert result["status"] == "done", result
    assert calls["split"] == 1 and calls["sort"] == 1
    # Each kind saw only its own email.
    assert sorted(calls["parts"]) == [("documents", False, True), ("meeting", True, False)]
    assert "Rahul wants to meet" in result["result"]
    assert "HR asks for your resume" in result["result"]
    with runtime.factory() as session:
        made = session.scalars(select(ActionRequest)).all()
        crew = session.get(CrewInstance, crew_id)
        books = crew.configuration_plan["playbooks"]["items"]
    # The documents part may not book: only the meeting was made.
    assert [a.arguments.get("summary") for a in made] == ["Meet Rahul"]
    assert [b["name"] for b in books] == ["Meeting requests", "Asks for documents", "Anything else"]


def test_a_resume_request_in_the_body_is_sorted_by_it_and_an_answer_can_act():
    """ "You've Been Shortlisted" asked for a resume only in its body; sorted by its subject it
    went to the catch-all, which could not send. The "yes, I applied" that came back went to a
    part that could not send either, and said resumes were another playbook's."""
    import asyncio
    from types import SimpleNamespace

    import mavo.mail_playbooks as mail_playbooks
    from mavo.three_stage import by_playbook

    books = [
        {
            "name": "Resume requests",
            "when": "Asks for the resume",
            "how": "Send it",
            "actions": ["gmail.send"],
        },
        {"name": "Anything else", "when": "None fits", "how": "Tell them", "actions": []},
    ]
    shown = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        shown.append(messages[-1]["content"])
        return json.dumps({"sorted": {"m1": "Resume requests"}})

    runner = SimpleNamespace(
        spend=lambda *a: None, runtime=SimpleNamespace(router=SimpleNamespace(chat=chat))
    )
    route = SimpleNamespace(provider="p", model="m", credential_id=None)

    async def playbooks_for(*args):
        return books

    mail = [{"id": "m1", "sender": "HR <hr@example.com>", "subject": "You've Been Shortlisted"}]
    gathered = {
        "new_emails_that_woke_it": json.dumps(mail),
        "their_full_text": json.dumps({"m1": "Please reply with your updated resume."}),
        "THE PERSON ANSWERED": json.dumps(
            [
                {
                    "you_asked": "Did you apply?",
                    "they_answered": "Yes",
                    "about": {"id": "m0", "sender": "hr@example.com"},
                }
            ]
        ),
    }
    original = mail_playbooks.playbooks_for
    mail_playbooks.playbooks_for = playbooks_for
    try:
        plan = SimpleNamespace(steps=[])
        groups = asyncio.run(
            by_playbook(runner, "r", route, "c", plan, "job", ["gmail.send"], mail, gathered)
        )
    finally:
        mail_playbooks.playbooks_for = original
    assert "Please reply with your updated resume." in shown[0]  # sorted by what it says
    assert list(groups) == ["Resume requests", "Your answers"]
    assert "THE PERSON ANSWERED" not in groups["Resume requests"][2]
    answers = groups["Your answers"]
    assert answers[0]["actions"] == ["gmail.send"]  # an answer can always be acted on
    assert "THE PERSON ANSWERED" in answers[2] and "new_emails_that_woke_it" not in answers[2]


def test_ask_me_first_holds_an_allowed_action_and_off_lets_it_run(action_env):
    """Each action that cannot be undone has an "Ask me first" switch: on, it waits for the
    person's OK even though it is allowed; off, once allowed, it is done directly."""
    from mavo.database import WorkspaceSetting

    async def chat(provider, model, messages, system=None, credential_id=None):
        if "You are the CHECKER" in (system or ""):
            return json.dumps({"verdict": "pass", "notes": "Fine."})
        return json.dumps(
            {
                "report": "I'll book planning.",
                "alert": None,
                "actions": [
                    {
                        "operation": "calendar.create",
                        "arguments": {
                            "summary": "Project planning",
                            "start": FREE.isoformat(),
                            "end": (FREE + timedelta(minutes=30)).isoformat(),
                        },
                    }
                ],
            }
        )

    client, auth, _, _ = action_env
    runtime = client.app.state.crew_runtime
    original = runtime.actions.rules.inherit_requested

    def asking(session, crew, operations):
        original(session, crew, operations)
        for op in operations:
            row = session.get(WorkspaceSetting, runtime.actions.rules.key(op, crew.id))
            row.value = {**row.value, "ask": True}

    runtime.actions.rules.inherit_requested = asking
    try:
        result, runtime, _ = run(action_env, chat)
    finally:
        runtime.actions.rules.inherit_requested = original
    with runtime.factory() as session:
        held = session.scalars(select(ActionRequest)).all()
    assert [h.status for h in held] == ["pending"]  # allowed, but asked first
    assert result["result"] == "I'll book planning."


def test_core_chooses_ask_me_first_only_for_what_cannot_be_undone():
    from mavo.action_rules import Rule
    from mavo.schemas import SuggestedAction

    assert SuggestedAction(operation="gmail.send").ask is True  # not said: asks, to be safe
    assert SuggestedAction(operation="gmail.send", ask=False).ask is False  # "no need to ask me"
    assert SuggestedAction(operation="gmail.archive", ask=True).ask is None  # can be undone
    assert Rule().ask is False  # rules saved before this run as they did


def test_an_update_carries_its_waiting_changes_for_the_desktop_to_show_as_cards(client, auth):
    from mavo.database import ReminderEvent

    with client.app.state.crew_runtime.factory() as session:
        crew = seed(session)
        row = ActionRequest(
            crew_id=crew.id,
            operation="gmail.send",
            arguments={},
            status="pending",
            account_subject="local",
            source="agent",
            fingerprint="w1",
            policy_revision="r",
        )
        done = ActionRequest(
            crew_id=crew.id,
            operation="gmail.send",
            arguments={},
            status="completed",
            account_subject="local",
            source="agent",
            fingerprint="w2",
            policy_revision="r",
        )
        session.add_all([row, done])
        session.flush()
        run_row = TaskRun(
            crew_id=crew.id,
            title="Mail",
            request="r",
            status="done",
            plan={},
            steps=[
                {
                    "id": "do",
                    "thinking": [
                        {"aid": row.id, "outcome": "waiting"},
                        {"aid": done.id, "outcome": "waiting"},
                    ],
                }
            ],
        )
        session.add(run_row)
        session.flush()
        now = utcnow()
        session.add(
            ReminderEvent(
                crew_id=crew.id,
                crew_name=crew.name,
                kind="crew_update",
                message="I'll reply with your resume.",
                scheduled_for=now,
                local_date=now.date().isoformat(),
                status="pending",
                deduplication_key="u",
                task_run_id=run_row.id,
            )
        )
        session.commit()
        waiting_id = row.id
    shown = [
        r
        for r in client.get("/api/v1/reminders", headers=auth).json()
        if r["kind"] == "crew_update"
    ]
    assert shown[0]["waiting"] == [waiting_id]  # only what still waits
    assert shown[0]["message"] == "I'll reply with your resume."


def test_a_reply_with_an_attachment_stays_in_the_conversation_it_answers(action_env):
    """A reply sending the resume arrived as a separate new email: the planner wrote its own
    subject and no thread. The email it answers sets its address, "Re:" subject and thread."""
    mail = [
        {
            "id": "m2",
            "thread_id": "t2",
            "sender": "Talent Team <careers@example.com>",
            "subject": "Shortlisted: Web Developer Intern",
        }
    ]

    async def chat(provider, model, messages, system=None, credential_id=None):
        if "You are the CHECKER" in (system or ""):
            return json.dumps({"verdict": "pass", "notes": "Fine."})
        if "You organise a Mavo agent's work" in (system or ""):
            return json.dumps({"playbooks": []})
        if "You check a message before it is sent" in (system or ""):
            return json.dumps({"ok": True})
        assert '"reply_to"' in system
        return json.dumps(
            {
                "report": "I'll send your resume.",
                "alert": None,
                "actions": [
                    {
                        "operation": "gmail.send",
                        "arguments": {
                            "reply_to": "m2",
                            "to": "careers@example.com",
                            "subject": "My resume",
                            "body": "Please find my resume attached.",
                        },
                    },
                ],
            }
        )

    result, runtime, _ = run(
        action_env,
        chat,
        actions=("gmail.send",),
        mail=mail,
        permissions=["model:invoke", "google:gmail:read", "google:gmail:send"],
        plan={"ask_first_choice": True, "ask_first": {"since": utcnow().isoformat(), "count": 3}},
    )
    with runtime.factory() as session:
        sent = session.scalars(select(ActionRequest)).all()
    assert len(sent) == 1, (result["status"], result.get("result"), result.get("error"))
    args = sent[0].arguments
    assert args["thread_id"] == "t2"
    assert args["subject"] == "Re: Shortlisted: Web Developer Intern"
    assert args["to"] == "careers@example.com" and "reply_to" not in args


def test_a_reply_without_its_email_id_still_finds_its_conversation_by_sender():
    from mavo.three_stage import in_thread

    args = {"to": "Careers <careers@example.com>", "subject": "Resume", "body": "Attached."}
    in_thread(
        args,
        {
            "m2": {
                "id": "m2",
                "thread_id": "t2",
                "sender": "careers@example.com",
                "subject": "Re: Shortlisted",
            }
        },
    )
    assert args["thread_id"] == "t2" and args["subject"] == "Re: Shortlisted"
    fresh = {"to": "someone@else.com", "subject": "Hello", "body": "Hi."}
    in_thread(
        fresh,
        {
            "m2": {
                "id": "m2",
                "thread_id": "t2",
                "sender": "careers@example.com",
                "subject": "Shortlisted",
            }
        },
    )
    assert "thread_id" not in fresh and fresh["subject"] == "Hello"  # a new email stays new


def test_an_agent_that_runs_commands_is_told_its_workplace_to_zip_in(action_env, tmp_path):
    """ "Zip it" is a command on a folder in the workplace: an agent allowed commands is told
    where the workplace is, what is in it, and that its commands run only there."""
    client, auth, _, _ = action_env
    place = tmp_path / "Mavo"
    assert (
        client.put("/api/v1/workplace", headers=auth, json={"folder": str(place)}).status_code
        == 200
    )
    (place / "Pomodoro").mkdir()
    seen = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        if "You are the PLANNER" in (system or ""):
            seen.append(messages[-1]["content"])
        return json.dumps({"report": "Nothing to do.", "alert": None, "actions": []})

    result, _, _ = run(
        action_env,
        chat,
        actions=("terminal.run",),
        permissions=["model:invoke", "google:calendar:read"],
    )
    assert result["status"] == "done", result
    assert f"THE PERSON'S WORKPLACE FOLDER: {place}" in seen[0]
    assert "Compress-Archive" in seen[0] and "Pomodoro/" in seen[0]


def test_a_mail_agent_carries_on_with_an_answer_even_with_no_new_mail(action_env):
    """ "Which slot should I book?" was answered with "Nov 22, 2:30 PM" and nothing happened: a
    "when mail arrives" agent only woke for new mail. An answer is a reason to run, as a
    message to it is."""
    from mavo.database import ReminderEvent

    mail = [
        {
            "id": "m1",
            "sender": "Rahul <rahul@example.com>",
            "subject": "Meeting?",
            "thread_id": "t1",
        }
    ]
    heard = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        if "You are the CHECKER" in (system or ""):
            return json.dumps({"verdict": "pass", "notes": "Fine."})
        if "You organise a Mavo agent's work" in (system or ""):
            return json.dumps({"playbooks": []})
        data = messages[-1]["content"]
        heard.append(data)
        if "THE PERSON ANSWERED" in data:
            return json.dumps({"report": "Booking Nov 22, 2:30 PM.", "alert": None, "actions": []})
        return json.dumps(
            {
                "report": "Rahul wants to meet.",
                "alert": None,
                "actions": [],
                "ask": {
                    "question": "Which slot should I book?",
                    "about": "m1",
                    "choices": ["Nov 22, 2:30 PM", "Don't book"],
                },
            }
        )

    _, runtime, crew_id = run(
        action_env,
        chat,
        woke=mail,
        mail=mail,
        permissions=["model:invoke", "google:calendar:read", "notifications:show"],
    )
    client, auth, _, _ = action_env
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        crew.status, crew.trigger_type = "active", "gmail_message"
        session.commit()
        asked = session.scalars(select(ReminderEvent).where(ReminderEvent.kind == "question")).all()
    assert (
        client.post(
            f"/api/v1/reminders/{asked[0].id}/answer",
            headers=auth,
            json={"answer": "Nov 22, 2:30 PM"},
        ).status_code
        == 204
    )
    runtime.google_pool.read = AsyncMock(return_value={"items": []})  # no new mail at all
    client.portal.call(dispatch, runtime, crew_id)
    with runtime.factory() as session:
        runs = session.scalars(
            select(TaskRun).where(TaskRun.crew_id == crew_id).order_by(TaskRun.created_at.desc())
        ).all()
    assert len(runs) == 2, "it ran again for the answer"
    wait(client, auth, runs[0].id)
    assert "THE PERSON ANSWERED" in heard[-1] and "Nov 22, 2:30 PM" in heard[-1]


def test_the_model_chosen_for_its_team_decides_and_the_news_is_said_once(action_env):
    """A news agent's curator was set to minimax, yet every run was decided by the agent's small
    local model, and its update said the same news twice (the alert, then the report)."""
    from mavo.database import ModelRoute

    used = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        used.append(model)
        return json.dumps(
            {
                "report": "AI: a long paragraph about the news.",
                "alert": "AI: the news, short.",
                "actions": [],
            }
        )

    client, auth, _, _ = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        strong = ModelRoute(name="Strong", provider="ollama", model="strong-model")
        session.add(strong)
        session.commit()
        strong_id = strong.id
    original = set_composition

    def with_member_route(session, crew, comp):
        data = comp.model_dump()
        data["agents"][0]["route_id"] = strong_id
        from mavo.crew_composition import CrewComposition

        original(session, crew, CrewComposition.model_validate(data))

    import tests.test_three_stage as here

    here.set_composition = with_member_route
    try:
        result, _, _ = run(action_env, chat, actions=())
    finally:
        here.set_composition = original
    assert used and set(used) == {"strong-model"}  # the member's model, not the agent's own
    assert result["result"] == "AI: a long paragraph about the news."  # said once


def test_spam_gets_stay_silent_and_nothing_happens(action_env):
    """Spam needs no reply: the planner may stay silent on it, a choice every agent has without
    an Action rule. Nothing is sent, proposed or refused, and the person hears nothing."""
    seen = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        seen.append(system or "")
        if "You are the CHECKER" in (system or ""):
            assert "Staying silent on spam" in system
            return json.dumps({"verdict": "pass", "notes": "Spam: silent is right."})
        assert "stay_silent" in system and "need no reply, no alert" in system
        return json.dumps({
            "report": "",
            "alert": None,
            "actions": [{"operation": "stay_silent", "arguments": {"about": "m1", "why": "spam"}}],
        })

    result, runtime, _ = run(action_env, chat, actions=("gmail.send",))
    assert result["status"] in {"done", "needs_you"}, result
    assert "Not done" not in (result["result"] or "")
    assert (result["result"] or "").strip() in {"", "Nothing new."}
    with runtime.factory() as session:
        assert session.scalars(select(ActionRequest)).all() == []
    think = {s["id"]: s for s in result["steps"]}["think"]
    assert any("Stays silent on 1 (spam)" in str(t) for t in think["conversation"])


def test_silences_are_said_in_the_planners_turn():
    from mavo.three_stage import summary_of

    said = summary_of({"actions": [
        {"operation": "gmail.send", "arguments": {"subject": "Re: interview"}},
        {"operation": "stay_silent", "arguments": {"why": "spam"}},
        {"operation": "stay_silent", "arguments": {"why": "promotion"}},
    ]})
    assert said.startswith("Proposes: ") and "Stays silent on 2 (spam, promotion)" in said
    silent = {"actions": [{"operation": "stay_silent", "why": "newsletter"}]}
    assert summary_of(silent) == "Stays silent on 1 (newsletter)."


def test_looks_into_notion_are_gathered_before_the_planner_decides():
    """Search Notion and Read a Notion page are reads: Gather does them (the page its job names,
    found and read) so the planner sees the page; they are never among its changes."""
    from types import SimpleNamespace

    from mavo.tasks import notion_page_of
    from mavo.three_stage import page_named, plan_for, reads_only

    job = "Append it to the Notion page titled exactly “Daily Poetry,” keeping it"
    assert page_named(job) == "Daily Poetry"
    assert page_named("Summarise my mail") is None
    ops = ("notion.search", "notion.fetch", "notion.update_page")
    assert [reads_only(o) for o in ops] == [True, True, False]
    page = "https://www.notion.so/Daily-Poetry-2b1c3d4e5f6a7b8c9d0e1f2a3b4c5d6e"
    assert notion_page_of(json.dumps({"results": [{"url": page}]})) == page
    crew = SimpleNamespace(
        permissions=["model:invoke", "notion:read", "notion:write"],
        configuration_plan={"draft": {}},
        responsibilities="Add a poem to the Notion page “Daily Poetry” every evening.",
        trigger_type="daily", id="c", name="Poet",
    )
    plan = plan_for(crew, None, None)
    notion = [s for s in plan.steps if s.id == "get_notion"]
    assert notion and notion[0].params["limits"] == {"query": "Daily Poetry"}


def test_every_provider_reads_in_gather_or_runs_the_way_that_can_look():
    """Each source's reads, provider by provider: Google, WhatsApp, Slack and Notion are gathered
    before the planner decides; a file, note, project or web page must be looked at as the agent
    goes, so an agent that needs one does not run in three stages; and no read of any provider
    is ever offered to the planner as a change."""
    from types import SimpleNamespace

    from mavo.action_registry import READ_ACTIONS
    from mavo.three_stage import fits, must_look, plan_for, reads_only

    assert all(reads_only(op) for op in READ_ACTIONS)
    changes = ("gmail.send", "notion.update_page", "slack.send_message", "files.write")
    assert not any(reads_only(op) for op in changes)
    looks = (
        "browser.open", "files.read", "files.list", "notes.find", "project.read", "windows.list"
    )
    for op in looks:
        assert must_look(op) and not fits("gmail_message", "communication", [op]), op
    gathered_first = (
        "notion.search", "slack.read_thread", "whatsapp.read_messages", "files.write",
        "notes.write",
    )
    for op in gathered_first:
        assert not must_look(op) and fits("gmail_message", "communication", [op]), op

    def gathered(job, permissions):
        crew = SimpleNamespace(
            permissions=permissions, configuration_plan={"draft": {}}, responsibilities=job,
            trigger_type="interval", id="c", name="A",
        )
        steps = plan_for(crew, None, None).steps
        return {s.id: s.params.get("limits") for s in steps if s.kind == "read"}

    slack = gathered(
        "Every hour, sum up what was said in #launch and post it.", ["model:invoke", "slack:read"]
    )
    assert slack["get_slack"] == {"channel": "launch"}
    quoted = gathered(
        "Watch Slack for “release blocker” and tell me.", ["model:invoke", "slack:read"]
    )
    assert quoted["get_slack"] == {"query": "release blocker"}
    google = gathered(
        "Plan my day",
        ["model:invoke", "google:gmail:read", "google:calendar:read", "google:tasks:read"],
    )
    assert {"get_gmail", "get_calendar", "get_tasks", "get_memory"} <= set(google)
    assert "get_whatsapp" in gathered("Sum up my chats", ["model:invoke", "whatsapp:read"])


def test_an_agent_put_in_three_stages_that_must_read_files_goes_back_to_looking(action_env):
    from mavo.three_stage import adopt

    client, auth, engine, state = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew = seed(session)
        crew.configuration_plan = {**crew.configuration_plan, "pipeline": "three_stage",
                                   "draft": {"requested_actions": [{"operation": "files.read"}]}}
        crew_id = crew.id
        session.commit()
        adopt(session)
    with runtime.factory() as session:
        assert "pipeline" not in session.get(CrewInstance, crew_id).configuration_plan


def test_a_solo_agent_is_never_offered_a_helper():
    """The inbox agent handed its reply to a helper, which works only inside a team's run: "A
    helper can only be asked while a Crew is working", and no reply was sent."""
    from types import SimpleNamespace

    from mavo.three_stage import allowed_actions

    crew = SimpleNamespace(
        id="c1",
        configuration_plan={
            "draft": {
                "requested_actions": [
                    {"operation": "gmail.send"},
                    {"operation": "helper.ask"},
                    {"operation": "notion.search"},
                ]
            }
        },
    )
    rules = SimpleNamespace(read=lambda session, op, crew_id: {"enabled": True})
    runtime = SimpleNamespace(actions=SimpleNamespace(rules=rules))
    assert allowed_actions(runtime, None, crew) == ["gmail.send"]


def test_turning_on_says_which_action_needs_a_choice():
    """A mail agent would not turn on, with no word why, until sending was set to Anyone."""
    from pydantic import ValidationError

    from mavo.action_rules import Rule, RuleChange
    from mavo.crew_planner import rule_choice_needed

    try:
        RuleChange(operation="gmail.send", rule=Rule(enabled=True, mode="restricted"))
    except ValidationError as exc:
        said = rule_choice_needed("gmail.send", exc)
    assert said.startswith("It can't turn on yet. Send & reply: it needs to know who it may email")
    assert "choose Anyone" in said and "gmail" not in said


@pytest.mark.parametrize("how, skipped", [
    ("Ignore them.", True),
    ("Ignore them; do nothing.", True),
    ("Leave them alone.", True),
    ("Ignore them unless they mention a deadline, then tell me.", False),
    ("Ignore them, but tell me if a bill is due.", False),
    ("Do nothing unless it is from my bank.", False),
    ("List each in one line: who and why.", False),
])
def test_a_kind_of_mail_the_job_says_to_ignore_costs_no_model_call(how, skipped):
    """The promotions of an inbox cost a planner's turn that said nothing."""
    from mavo.three_stage import IGNORED

    assert bool(IGNORED.match(how)) is skipped


def test_mail_gmail_files_as_a_promotion_needs_no_planner():
    from mavo.three_stage import only_promotion

    assert only_promotion({"labels": ["CATEGORY_PROMOTIONS", "INBOX"]})
    assert only_promotion({"labels": ["CATEGORY_SOCIAL"]})
    assert not only_promotion({"labels": ["IMPORTANT", "CATEGORY_UPDATES", "INBOX"]})
    assert not only_promotion({"subject": "no labels"})


def test_the_checker_reviews_changes_and_silenced_real_mail_only():
    """Staying silent on a newsletter cost a checker's turn that could only say yes."""
    from mavo.three_stage import worth_checking

    mail = [{"id": "n1", "labels": ["CATEGORY_PROMOTIONS"]},
            {"id": "r1", "labels": ["IMPORTANT", "INBOX"]}]
    quiet = {"operation": "stay_silent", "arguments": {"about": "n1", "why": "newsletter"}}
    assert not worth_checking([quiet], mail)
    assert worth_checking([{**quiet, "arguments": {"about": "r1"}}], mail)
    assert worth_checking([quiet, {"operation": "gmail.draft", "arguments": {}}], mail)
    assert not worth_checking([], mail)


def test_the_planner_reads_its_calendar_again_for_other_dates_and_keeps_them(action_env):
    """Its setup read the calendar a week ahead; asked about a trip three weeks out, it could
    not look. The planner gives its own from and to dates, Mavo reads them by code, and when
    the job needs them every later run reads that way."""
    turns = []
    trip = {"id": "trip", "summary": "Trip to Goa", "start": {"date": "2027-01-02"}}

    async def within(run_id, step, source, limits):
        if limits.get("from_day"):
            return [trip], "Only 2026-12-28 to 2027-01-03."
        return list(EVENTS), "Only the next 7 days."

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append(messages[-1]["content"])
        if len(turns) == 1:
            assert "YOUR READS AND THEIR LIMITS" in turns[0] and '"next_days": 7' in turns[0]
            return json.dumps({
                "report": "", "actions": [], "keep": True,
                "reread": {"calendar": {"from_day": "2026-12-28", "to_day": "2027-01-03"},
                           "gmail": {"past_days": 2}},
            })
        assert "READ AGAIN WITH YOUR LIMITS" in turns[-1] and "Trip to Goa" in turns[-1]
        assert "gmail: this agent does not read it" in turns[-1]
        return json.dumps({"report": "Your Goa trip starts Sat 2 Jan.", "actions": []})

    client, *_ = action_env
    client.app.state.crew_runtime.task_runner.google_within = within
    result, runtime, crew_id = run(
        action_env, chat, actions=(),
        permissions=["model:invoke", "google:calendar:read"],
        plan={"draft": {"gather": {"calendar": {"past_days": 0, "next_days": 7}}}},
    )
    assert result["status"] == "done", result
    assert "Goa trip" in result["result"] and len(turns) == 2
    with runtime.factory() as session:
        gather = session.get(CrewInstance, crew_id).configuration_plan["draft"]["gather"]
    assert gather["calendar"] == {"from_day": "2026-12-28", "to_day": "2027-01-03"}
    assert "gmail" not in gather  # only what it could read is kept


def test_limits_the_planner_cannot_use_are_refused_and_nothing_is_kept(action_env):
    turns = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append(messages[-1]["content"])
        if len(turns) == 1:
            return json.dumps({"report": "", "actions": [], "keep": True,
                               "reread": {"calendar": {"next_days": 9999}}})
        assert "COULD NOT READ AGAIN: calendar:" in turns[-1]
        return json.dumps({"report": "Nothing this week.", "actions": []})

    async def within(run_id, step, source, limits):
        return list(EVENTS), "Only the next 7 days."

    client, *_ = action_env
    client.app.state.crew_runtime.task_runner.google_within = within
    result, runtime, crew_id = run(
        action_env, chat, actions=(),
        permissions=["model:invoke", "google:calendar:read"],
        plan={"draft": {"gather": {"calendar": {"past_days": 0, "next_days": 7}}}},
    )
    assert result["status"] == "done", result
    with runtime.factory() as session:
        gather = session.get(CrewInstance, crew_id).configuration_plan["draft"]["gather"]
    assert gather == {"calendar": {"past_days": 0, "next_days": 7}}



def test_a_reader_with_only_subjects_asks_the_person_for_email_contents(action_env):
    """A team's reader could read only subjects and senders: no asks, no deadlines, and three
    weeks of a 30-day window unread. It asks the person, once, for the contents (its team
    had them; the reader did not), and its work goes on with the subjects."""
    from types import SimpleNamespace

    from mavo.database import ConversationEvent, CrewAgent

    client, *_ = action_env
    runner = client.app.state.crew_runtime.task_runner
    with runner.factory() as session:
        crew = seed(session)
        crew.permissions = ["model:invoke", "google:gmail:read", "google:gmail:body"]
        set_composition(session, crew, composition(
            spec("reader", capabilities=["google:gmail:read"])))
        agent = session.scalar(select(CrewAgent).where(CrewAgent.crew_id == crew.id))
        step = SimpleNamespace(id="reader", crew_id=crew.id, agent_id=agent.id)
        session.commit()
    assert runner.ask_for_mail_contents(None, step)
    assert runner.ask_for_mail_contents(None, step)  # the same request, not a second one
    with runner.factory() as session:
        asked = session.scalars(select(ConversationEvent).where(
            ConversationEvent.kind == "permission_request")).all()
    assert len(asked) == 1
    assert asked[0].payload["capability"]["capability"] == "google:gmail:body"
    assert "Reader could read only the subjects" in asked[0].payload["summary"]
    assert not runner.ask_for_mail_contents(None, SimpleNamespace(id="x", crew_id=None,
                                                                   agent_id=None))


def test_an_empty_calendar_window_is_still_thought_about(action_env):
    """An empty week ahead says nothing is planned, and its job may name other dates: an
    agent whose calendar window was empty was skipped as "Nothing new" and never thought."""
    turns = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append(messages[-1]["content"])
        return json.dumps({"report": "Nothing planned this week.", "actions": []})

    result, *_ = run(
        action_env, chat, actions=(),
        permissions=["model:invoke", "google:calendar:read"], sources={"calendar": []},
    )
    assert result["status"] == "done", result
    assert len(turns) == 1 and "Nothing planned this week." in result["result"]
