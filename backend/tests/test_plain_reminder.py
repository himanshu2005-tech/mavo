"""A plain reminder ("remind me drink water") turns on without a test run: its only test was a
check of its times. Anything that reads or acts is still tested first."""

from mavo.database import CrewInstance
from mavo.schemas import CoordinatorDecision
from tests.test_planner import mail_decision, planning, turn  # noqa: F401


def water():
    return CoordinatorDecision.model_validate(
        {
            "reply": "I've set a water reminder.",
            "crew_proposal": {
                "template_id": "schedule",
                "name": "Hydration Nudge",
                "responsibilities": "Every day at 8:00 AM, remind you to drink water.",
                "trigger_type": "daily",
                "schedule_time": "08:00",
                "requested_notifications": True,
            },
        }
    )


def test_a_water_reminder_turns_on_without_a_test(planning):
    client, auth, runtime, coordinator = planning
    client.post("/api/v1/routes", headers=auth, json={"name": "A", "provider": "ollama", "model": "t"})
    coordinator.decision = water()
    draft = turn(planning, "remind me drink water")["draft"]
    assert not draft["configuration_plan"]["first_run_required"]
    assert not any("first-run" in m for m in draft["configuration_plan"]["missing"])
    on = client.post(
        f"/api/v1/crew/{draft['id']}/access",
        headers=auth,
        json={"capabilities": [], "actions": {}, "notifications": True},
    )
    assert on.status_code == 200, on.text
    assert on.json()["configuration_plan"]["first_run"]["status"] == "skipped"
    with runtime.factory() as session:
        assert session.get(CrewInstance, draft["id"]).status == "active"


def test_an_agent_that_reads_mail_is_still_tested_first(planning):
    _, _, _, coordinator = planning
    coordinator.decision = mail_decision()
    draft = turn(planning, "watch my mail")["draft"]
    assert draft["configuration_plan"]["first_run_required"]


def test_a_lazy_edit_changes_the_existing_reminders_times(planning):
    """ "water reminder every 3 hrs pls" changes the reminder there is (no second reminder, no
    "only the next run, or all future runs?" question), for the person to apply."""
    from mavo.database import ConfigurationEdit

    client, auth, runtime, coordinator = planning
    client.post("/api/v1/routes", headers=auth, json={"name": "A", "provider": "ollama", "model": "t"})
    coordinator.decision = water()
    draft = turn(planning, "remind me drink water")["draft"]
    client.post(
        f"/api/v1/crew/{draft['id']}/access",
        headers=auth,
        json={"capabilities": [], "actions": {}, "notifications": True},
    )
    times = ["09:00", "12:00", "15:00", "18:00", "21:00"]
    coordinator.decision = CoordinatorDecision.model_validate(
        {
            "reply": "I'll change your water reminder to every 3 hours.",
            "configuration_change": {
                "crew_id": draft["id"],
                "scope": "persistent",
                "changes": {"daily_triggers": [{"time": t, "message": "Drink water"} for t in times]},
                "reason": "Every 3 hours",
            },
        }
    )
    result = turn(planning, "water reminder every 3 hrs pls")
    assert not result.get("draft") and "next run" not in (result.get("reply") or "")
    with runtime.factory() as session:
        edit = session.query(ConfigurationEdit).filter_by(crew_id=draft["id"], status="proposed").one()
        edit_id = edit.id
    assert client.post(f"/api/v1/configuration/{edit_id}/apply", headers=auth).status_code == 200
    with runtime.factory() as session:
        crew = session.get(CrewInstance, draft["id"])
        assert [t["time"] for t in crew.daily_triggers] == times
        assert len(session.query(CrewInstance).all()) == 1  # still one reminder


def test_a_reminder_only_design_becomes_a_plain_reminder():
    """ "call mom every Sunday" came back as a model-run agent waking every 24 hours."""
    from mavo.coordinator_contract import parse_decision

    import json as _json

    raw = _json.dumps(
        {
            "reply": "Sunday reminder set.",
            "crew_proposal": {
                "template_id": "personal-admin",
                "name": "Sunday Mom Call",
                "responsibilities": "Every Sunday at 6 PM, remind you to call your mom.",
                "trigger_type": "interval",
                "review_interval_minutes": 1440,
                "daily_triggers": [{"time": "18:00", "message": "Call mom", "weekdays": [6]}],
            },
        }
    )
    proposal = parse_decision(raw).crew_proposal
    assert (proposal.template_id, proposal.trigger_type, proposal.schedule_time) == ("schedule", "daily", "18:00")
    assert proposal.daily_triggers[0].weekdays == [6] and proposal.composition is None


def test_a_one_time_reminder_goes_off_once_then_ends(client):
    """ "kal subah 7 baje utha dena": one day, then finished, never weekly."""
    from datetime import datetime, timedelta

    from mavo.database import ReminderEvent
    from mavo.reminders import create_due_reminders

    runtime = client.app.state.crew_runtime
    day = datetime(2026, 12, 6, 7, 30).astimezone()  # a Sunday, after 7:00
    with runtime.factory() as session:
        crew = CrewInstance(
            name="Wake up",
            template_id="schedule",
            trigger_type="daily",
            schedule_time="07:00",
            status="active",
            is_running=True,
            provider="ollama",
            model="m",
            responsibilities="Wake up",
            daily_triggers=[{"id": "once", "time": "07:00", "message": "Utho", "weekdays": [6], "enabled": True}],
            configuration_plan={"draft": {"run_until": "2026-12-06"}},
            permissions=["notifications:show"],
        )
        session.add(crew)
        session.commit()
        crew_id = crew.id
        create_due_reminders(session, day)
        assert session.query(ReminderEvent).filter_by(crew_id=crew_id, kind="reminder").count() == 1
        create_due_reminders(session, day + timedelta(days=7))  # next Sunday: over
        session.expire_all()
        ended = session.get(CrewInstance, crew_id)
        assert not ended.is_running and ended.configuration_plan.get("finished")
        assert session.query(ReminderEvent).filter_by(crew_id=crew_id, kind="reminder").count() == 1


def test_mavos_own_reminder_grant_is_not_taken_for_google_access():
    """A helper holding google:user:write (the reminder utility) put "user:write" among the
    draft's Google access, and the draft's next check failed: a 502 in the chat."""
    from mavo.schemas import CrewDraft

    draft = CrewDraft.model_validate(
        {
            "template_id": "schedule",
            "name": "Stretch",
            "responsibilities": "Remind you to stretch.",
            "trigger_type": "interval",
            "review_interval_minutes": 30,
            "composition": {
                "agents": [
                    {
                        "key": "r",
                        "name": "Reminder",
                        "role": "Reminds",
                        "instructions": "Remind the person to stretch.",
                        "capabilities": ["google:user:write", "google:gmail:read"],
                        "actions": [],
                        "completion_criteria": "The reminder is shown.",
                    }
                ]
            },
        }
    )
    assert draft.requested_google_capabilities == ["gmail:read"]
    CrewDraft.model_validate(draft.model_dump())


def test_the_remind_action_does_not_ask_for_google_access():
    """A reminder that asked for the "Remind you" action (user.remind) got "user:write" in its
    Google access and failed its next check: a 502 for a Telugu water reminder."""
    from mavo.schemas import CrewDraft

    draft = CrewDraft.model_validate(
        {
            "template_id": "schedule",
            "name": "Water",
            "responsibilities": "Every day at 8 AM remind you to drink water.",
            "trigger_type": "daily",
            "schedule_time": "08:00",
            "requested_actions": [{"operation": "user.remind", "reason": "Remind you"}],
        }
    )
    assert "user:write" not in draft.requested_google_capabilities
    CrewDraft.model_validate(draft.model_dump())


def test_a_reminder_for_a_date_rings_only_that_day(client):
    """ "remind me on 20 december" rang on 6 and 13 December too, as a Sunday reminder."""
    from datetime import datetime

    from mavo.database import ReminderEvent
    from mavo.daily_triggers import next_occurrence
    from mavo.reminders import create_due_reminders

    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew = CrewInstance(
            name="Train tickets",
            template_id="schedule",
            trigger_type="daily",
            schedule_time="09:00",
            status="active",
            is_running=True,
            provider="ollama",
            model="m",
            responsibilities="Book train tickets",
            daily_triggers=[{"id": "d20", "time": "09:00", "message": "Book tickets", "weekdays": [6], "on_date": "2026-12-20", "enabled": True}],
            configuration_plan={"draft": {"run_until": "2026-12-20"}},
            permissions=["notifications:show"],
        )
        session.add(crew)
        session.commit()
        for day in (6, 13):  # the Sundays before
            create_due_reminders(session, datetime(2026, 12, day, 9, 30).astimezone())
        assert session.query(ReminderEvent).filter_by(crew_id=crew.id, kind="reminder").count() == 0
        assert next_occurrence(crew, datetime(2026, 12, 6, 10, 0).astimezone()).date().isoformat() == "2026-12-20"
        create_due_reminders(session, datetime(2026, 12, 20, 9, 30).astimezone())
        assert session.query(ReminderEvent).filter_by(crew_id=crew.id, kind="reminder").count() == 1
