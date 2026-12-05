"""Deterministic fake-model tests for flexible work and durable bounded stops."""

from sqlalchemy import select

from mavo.database import ReminderEvent, TaskRun
from tests.test_desk import Desk, at, mail
from tests.test_desk_cases import done, scripted


def test_a_guarded_item_can_finish_more_than_eight_decisions(client, auth, monkeypatch):
    desk = Desk(client, auth, monkeypatch, [])
    desk.mails = [mail(1, "Ravi <ravi@example.com>", "Plan", "Review my plan.")]
    result = desk.run(
        scripted(
            *[{"tool": "remember", "args": {"note": f"Checked part {n}"}} for n in range(10)],
            done("Reviewed the plan."),
        )
    )
    assert "Reviewed the plan." in result
    assert len(desk.prompts) == 11
    assert desk.memory()["desk_handled"] == ["m1"]
    assert desk.memory()["desk_memory"]["t1"]["_pending"] is None


def test_safety_stop_is_not_a_question_or_a_handled_email_and_retry_retains_work(
    client, auth, monkeypatch
):
    monkeypatch.setattr("mavo.tasks.CYCLE_MAX", 2)
    monkeypatch.setattr("mavo.limits.CYCLE_MAX", 2)
    desk = Desk(client, auth, monkeypatch, ["calendar.create"])
    desk.mails = [mail(1, "Ravi <ravi@example.com>", "Sync", "3:30 PM?")]
    check = {"tool": "find_free_times", "args": {"offered": [{"start": at(15, 30), "end": at(16)}]}}
    book = {
        "tool": "calendar.create",
        "args": {"summary": "Sync", "start": at(15, 30), "end": at(16)},
    }
    result = desk.run(scripted(check, book))
    assert "safety ceiling" in result
    state = desk.memory()
    assert "m1" not in state.get("desk_handled", [])
    assert not state.get("desk_asks")
    pending = state["desk_memory"]["t1"]["_pending"]
    assert pending["item_id"] == "m1" and pending["completed"]
    assert all(not line.startswith("find_free_times ") for line in pending["history"])
    with desk.runtime.factory() as session:
        run = session.scalar(
            select(TaskRun)
            .where(TaskRun.crew_id == desk.crew_id)
            .order_by(TaskRun.created_at.desc())
        )
        assert run.status == "failed" and run.used_calls == 2
        assert any(step.get("outside") for step in run.steps)
        assert not session.scalar(select(ReminderEvent).where(ReminderEvent.kind == "question"))
    # Deliberately attempt the exact same booking: the persisted receipt prevents a duplicate.
    desk.run(scripted(book, done("Finished.")))
    assert len(desk.made) == 1
    assert desk.memory()["desk_handled"] == ["m1"]


def test_decision_ceiling_keeps_progress_without_inventing_a_user_question(
    client, auth, monkeypatch
):
    monkeypatch.setattr("mavo.desk.TURNS", 2)
    desk = Desk(client, auth, monkeypatch, [])
    desk.mails = [mail(1, "Ravi <ravi@example.com>", "Review", "Review it.")]
    result = desk.run(
        scripted(
            {"tool": "remember", "args": {"note": "First"}},
            {"tool": "remember", "args": {"note": "Second"}},
        )
    )
    assert "safety step limit" in result
    assert not desk.memory().get("desk_handled")
    assert not desk.memory().get("desk_asks")
    assert desk.memory()["desk_memory"]["t1"]["_pending"]["item_id"] == "m1"


def test_answered_question_survives_a_stopped_attempt(client, auth, monkeypatch):
    from tests.test_desk_ask import asks_first, the_alert

    desk = Desk(client, auth, monkeypatch, [])
    desk.mails = [mail(1, "Ravi <ravi@example.com>", "Roadmap", "2 PM?")]
    desk.run(asks_first)
    alert_id, _, _ = the_alert(desk)
    response = client.post(
        f"/api/v1/reminders/{alert_id}/answer",
        headers=auth,
        json={"answer": "Summarise it only."},
    )
    assert response.status_code == 204
    desk.mails = []
    monkeypatch.setattr("mavo.tasks.CYCLE_MAX", 1)
    monkeypatch.setattr("mavo.limits.CYCLE_MAX", 1)
    desk.run(scripted({"tool": "remember", "args": {"note": "Read the answer."}}))
    assert desk.memory()["desk_asks"][alert_id]["answer"] == "Summarise it only."
    result = desk.run(lambda prompt: done("Summarised as requested."))
    assert "Summarised as requested." in result
    assert not desk.memory()["desk_asks"]
