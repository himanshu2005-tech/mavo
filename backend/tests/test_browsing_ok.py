"""A job-portal agent asked for the person's OK on page 2, then 3, then 4, each with a second,
buttonless "Needs your OK" alert that stayed after an OK given on the phone, and never finished."""

from mavo.action_rules import browsing_ok
from mavo.database import ActionRequest, CrewInstance, ReminderEvent, TaskRun, utcnow
from mavo.google_actions import settle_alerts
from mavo.reminders import approval_alert
from mavo.schemas import SuggestedAction
from tests.test_tasks import setup


def portal_worker(runtime, run_id="run-p"):
    with runtime.factory() as session:
        session.add(
            TaskRun(id=run_id, title="Placements", status="running", plan={"steps": []}, steps=[])
        )
        session.add(
            CrewInstance(
                id="portal-worker",
                name="_agent_portal",
                template_id="operator",
                responsibilities="Read the portal.",
                permissions=["model:invoke"],
                provider="ollama",
                model="m",
                hidden=True,
                configuration_plan={"task_run_id": run_id},
            )
        )
        session.commit()


def click(runtime, n, operation="browser.click", **extra):
    with runtime.factory() as session:
        row = ActionRequest(
            crew_id="portal-worker",
            account_subject="local",
            operation=operation,
            arguments={"ref": f"e{n}"},
            fingerprint=f"click-{n}",
            **extra,
        )
        session.add(row)
        session.commit()
        return row.id


def test_one_ok_lets_the_rest_of_the_runs_page_steps_go_ahead(client, auth):
    runtime = setup(client, auth)
    portal_worker(runtime)
    first = click(runtime, 1)
    with runtime.factory() as session:
        assert not browsing_ok(session, session.get(ActionRequest, first))  # nobody said OK yet
    click(runtime, 2, approved_by="user", status="completed")
    later = click(runtime, 3)
    typed = click(runtime, 4, operation="browser.fill")
    with runtime.factory() as session:
        assert browsing_ok(session, session.get(ActionRequest, later))
        assert not browsing_ok(session, session.get(ActionRequest, typed))  # forms still ask


def test_an_ok_anywhere_clears_both_alerts_and_a_second_alert_is_not_made(client, auth):
    runtime = setup(client, auth)
    portal_worker(runtime)
    waiting = click(runtime, 1)
    with runtime.factory() as session:
        crew = session.get(CrewInstance, "portal-worker")
        assert approval_alert(session, crew, waiting, 'Waiting for your OK: Click "2".')
        now = utcnow()
        session.add(
            ReminderEvent(
                crew_id="portal-worker",
                crew_name="Placement Radar",
                kind="crew_update",
                message='Needs your OK. Waiting for your OK: Click "2".',
                scheduled_for=now,
                local_date=now.date().isoformat(),
                deduplication_key="legacy-ok",
                status="pending",
                task_run_id="run-p",
            )
        )
        session.commit()
        settle_alerts(session, waiting)  # as the app, the alert or Telegram does on an answer
        session.commit()
        left = session.query(ReminderEvent).filter(ReminderEvent.status == "pending").all()
        assert left == []


def test_stopping_a_run_drops_what_it_was_waiting_for(client, auth):
    runtime = setup(client, auth)
    portal_worker(runtime)
    waiting = click(runtime, 1)
    with runtime.factory() as session:
        approval_alert(session, session.get(CrewInstance, "portal-worker"), waiting, "Waiting.")
        session.commit()
    assert runtime.task_runner.stop("run-p")
    with runtime.factory() as session:
        assert session.get(ActionRequest, waiting).status == "rejected"
        assert session.query(ReminderEvent).filter(ReminderEvent.status == "pending").count() == 0


def test_page_clicks_are_not_asked_about_unless_core_chose_it():
    assert SuggestedAction(operation="browser.click").ask is False
    assert SuggestedAction(operation="browser.click", ask=True).ask is True
    assert SuggestedAction(operation="browser.fill").ask is True
    assert SuggestedAction(operation="gmail.send").ask is True
