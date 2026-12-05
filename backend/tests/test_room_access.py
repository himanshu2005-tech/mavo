"""An added agent waiting on access is unblocked from its room, and a question asked there shows
what it is doing as it does it.

An inbox agent sat at "needs setup" ("Allow gmail:read · Allow gmail:body") with nothing in its
room to press; asked "Give me inbox summary", it answered "Nothing new." from 14 emails."""

from types import SimpleNamespace

from mavo.crew_workers import ASKED_NOW
from mavo.database import CrewInstance, TaskRun, WorkspaceSetting
from tests.test_actions import action_env  # noqa: F401
from tests.test_inbox_reader_access import setup_reader


def added_without_access(env):
    """An agent that is on, but was never given the reads its setup asked for."""
    runtime, crew_id = setup_reader(env)
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        crew.status = "active"
        crew.configuration_plan = {
            **crew.configuration_plan,
            "setup_confirmed": True,
            "first_run_required": False,
            "first_run": {"status": "skipped"},
        }
        runtime.planner.reconcile(session, crew)
        session.commit()
        assert crew.runtime_state == "needs_setup"
        assert "Allow gmail:read" in crew.configuration_plan["missing"]
    return runtime, crew_id


def test_allow_gives_only_the_reads_it_asked_for(action_env):
    client, auth, _, _ = action_env
    runtime, crew_id = added_without_access(action_env)
    refused = client.post(
        f"/api/v1/crew/{crew_id}/allow", headers=auth, json={"capabilities": ["gmail:send"]}
    )
    assert refused.status_code == 400  # it never asked to send
    other = client.post(
        f"/api/v1/crew/{crew_id}/allow", headers=auth, json={"capabilities": ["calendar:read"]}
    )
    assert other.status_code == 400  # never more than its setup asked for
    given = client.post(
        f"/api/v1/crew/{crew_id}/allow",
        headers=auth,
        json={"capabilities": ["gmail:read", "gmail:body"], "notifications": True},
    )
    assert given.status_code == 200, given.text
    crew = given.json()
    assert {"google:gmail:read", "google:gmail:body", "notifications:show"} <= set(
        crew["permissions"]
    )
    missing = crew["configuration_plan"]["missing"]
    assert not any(m.startswith("Allow gmail") for m in missing)
    assert "Allow desktop updates" not in missing


def test_a_question_asked_in_its_room_shows_its_steps_live(action_env):
    client, auth, _, _ = action_env
    runtime, crew_id = added_without_access(action_env)
    with runtime.factory() as session:
        session.add(
            TaskRun(
                id="asked",
                crew_id=None,  # a one-time task: not one of the agent's own runs
                title="Inbox summary",
                request="Give me inbox summary",
                status="running",
                plan={"steps": [{"id": "read", "title": "Read inbox"}]},
                steps=[
                    {
                        "id": "read",
                        "status": "running",
                        "thinking": [{"label": "", "text": "Read 14 emails"}],
                    }
                ],
            )
        )
        session.add(
            WorkspaceSetting(
                key=f"asks:{crew_id}",
                value={
                    "items": [
                        {
                            "id": "q",
                            "question": "Give me inbox summary",
                            "pending": True,
                            "task_id": "asked",
                        }
                    ]
                },
            )
        )
        session.commit()
    crew = next(c for c in client.get("/api/v1/crew", headers=auth).json() if c["id"] == crew_id)
    cycle = crew["cycle"]
    assert cycle["asked"] == "Give me inbox summary"
    assert cycle["steps"] == [{"title": "Read inbox", "status": "running"}]
    assert cycle["thoughts"][-1]["text"] == "Read 14 emails"


def test_progress_lines_land_on_the_step_and_never_break_it():
    from mavo.crew_workers import CrewWorkerRuntime

    seen = []
    pool = SimpleNamespace(
        task_runner=SimpleNamespace(add_thought=lambda run, step, t: seen.append((run, step, t)))
    )
    crew = SimpleNamespace(configuration_plan={"task_run_id": "r", "task_step_id": "s"})
    CrewWorkerRuntime.progress(pool, crew, "Reading your Gmail")
    assert seen == [("r", "s", {"label": "", "text": "Reading your Gmail"})]
    # An agent of its own (no task) has nowhere to show it; a failing runner is ignored.
    CrewWorkerRuntime.progress(pool, SimpleNamespace(configuration_plan={}), "x")
    broken = SimpleNamespace(task_runner=SimpleNamespace(add_thought=lambda *a: 1 / 0))
    CrewWorkerRuntime.progress(broken, crew, "x")
    assert len(seen) == 1


def test_a_request_made_now_is_answered_not_reported_as_nothing_new():
    assert "Never answer only 'Nothing new.'" in ASKED_NOW


def test_an_action_shows_live_in_its_own_words_then_how_it_ended():
    from mavo.crew_workers import CrewWorkerRuntime
    from mavo.google_actions import ActionDraft

    seen = []
    pool = SimpleNamespace(
        task_runner=SimpleNamespace(add_thought=lambda run, step, t: seen.append(t))
    )
    crew = SimpleNamespace(configuration_plan={"task_run_id": "r", "task_step_id": "s"})
    draft = ActionDraft.model_validate(
        {
            "operation": "browser.open",
            "arguments": {"url": "https://airouter.in"},
            "run_text": "Opening the credits page",
        },
        context={"allowed": set()},
    )
    said = CrewWorkerRuntime.action_line(pool, crew, "a1", draft, "running")
    CrewWorkerRuntime.action_line(pool, crew, "a1", draft, "completed", said)
    assert [(t["text"], t["outcome"], t["aid"]) for t in seen] == [
        ("Opening the credits page", "running", "a1"),
        ("Opening the credits page", "done", "a1"),
    ]
    # Without its own words, the action's plain name.
    plain = ActionDraft.model_validate(
        {"operation": "browser.read", "arguments": {}}, context={"allowed": set()}
    )
    assert CrewWorkerRuntime.action_line(pool, crew, "a2", plain, "pending") == "Read page"
    assert seen[-1]["outcome"] == "waiting"


def test_a_deleted_agents_updates_and_waiting_changes_go_with_it(client, auth):
    """Updates from deleted agents showed as "Removed"; a deleted helper's command waited for
    a Run for days; a missing agent could fail the desktop check for every alert."""
    from datetime import timedelta

    from mavo.database import ActionRequest, CrewInstance, ReminderEvent, utcnow
    from mavo.reminders import create_due_reminders, plain_line

    runtime = client.app.state.crew_runtime
    now = utcnow()

    def crew(name):
        c = CrewInstance(
            name=name,
            template_id="research",
            responsibilities="x",
            provider="ollama",
            model="m",
            status="active",
            permissions=["model:invoke", "notifications:show"],
            configuration_plan={},
        )
        session.add(c)
        session.flush()
        return c

    def event(crew_id, name, message, key, status="dismissed"):
        e = ReminderEvent(
            crew_id=crew_id,
            crew_name=name,
            kind="crew_update",
            message=message,
            scheduled_for=now - timedelta(minutes=1),
            local_date=now.date().isoformat(),
            status=status,
            deduplication_key=key,
        )
        session.add(e)
        session.flush()
        return e

    with runtime.factory() as session:
        alive, hourly = crew("Alive"), crew("Hourly Email Summary")
        source = event(hourly.id, "Hourly Email Summary", "x", "src", "summarised")
        event(alive.id, "Mavo", "1 update from Hourly Email Summary\n\nhi", f"summary:{source.id}")
        event(alive.id, "Alive", r"\textbf{Kept:} here", "kept")
        event(hourly.id, "Hourly Email Summary", "never shown", "due", "pending")
        session.add(
            ActionRequest(
                crew_id=hourly.id,
                operation="terminal.run",
                arguments={},
                status="pending",
                account_subject="local",
                source="agent",
                fingerprint="t",
                policy_revision="r",
            )
        )
        session.commit()
        hourly_id = hourly.id
    assert client.delete(f"/api/v1/crew/{hourly_id}", headers=auth).status_code in {200, 204}
    with runtime.factory() as session:
        assert [e.message for e in create_due_reminders(session)] == []  # no crash, nothing of it
    listed = [r["message"] for r in client.get("/api/v1/reminders", headers=auth).json()]
    assert listed == [r"\textbf{Kept:} here"]
    assert plain_line(r"\textbf{Kept:} here") == "Kept: here"
    actions = client.get("/api/v1/actions", headers=auth).json()
    assert all(a["status"] != "pending" for a in actions if a["operation"] == "terminal.run")


def test_one_card_of_switches_allows_sending_too(action_env):
    """An agent asked to send mail sat at "Allow gmail:send · Allow gmail.send" with only a
    trip to its settings. Its room's switches now allow sending as well, in one press: the
    action keeps the limits its setup named, and brings the Google access it runs on."""
    client, auth, _, _ = action_env
    runtime, crew_id = added_without_access(action_env)
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        draft = dict(crew.configuration_plan["draft"])
        draft["requested_google_capabilities"] = [
            *draft["requested_google_capabilities"],
            "gmail:send",
        ]
        draft["requested_actions"] = [
            {"operation": "gmail.send", "recipients": ["prof@example.edu"]}
        ]
        crew.configuration_plan = {**crew.configuration_plan, "draft": draft}
        runtime.planner.reconcile(session, crew)
        session.commit()
        assert {"Allow gmail:send", "Allow gmail.send"} <= set(crew.configuration_plan["missing"])
    refused = client.post(
        f"/api/v1/crew/{crew_id}/allow", headers=auth, json={"actions": ["calendar.create"]}
    )
    assert refused.status_code == 400  # never what its setup did not ask for
    given = client.post(
        f"/api/v1/crew/{crew_id}/allow",
        headers=auth,
        json={"capabilities": ["gmail:read", "gmail:body"], "actions": ["gmail.send"]},
    )
    assert given.status_code == 200, given.text
    crew = given.json()
    assert "google:gmail:send" in crew["permissions"]
    assert not any(m.startswith("Allow gmail") for m in crew["configuration_plan"]["missing"])
    with runtime.factory() as session:
        rule = runtime.actions.rules.read(session, "gmail.send", crew_id)
    assert rule["enabled"] and rule["mode"] == "restricted"
    assert rule["recipients"] == ["prof@example.edu"]
    assert rule["ask"] is True  # sending cannot be undone: its setup asks first unless told not to
    again = client.post(
        f"/api/v1/crew/{crew_id}/allow",
        headers=auth,
        json={"capabilities": [], "actions": ["gmail.send"], "ask": {"gmail.send": False}},
    )
    assert again.status_code == 200, again.text
    with runtime.factory() as session:
        assert runtime.actions.rules.read(session, "gmail.send", crew_id)["ask"] is False
