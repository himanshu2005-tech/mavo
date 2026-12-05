"""Question admission/delivery/replies, using temporary DBs and fake models only."""

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select

from mavo.database import CrewInstance, ReminderEvent, TaskRun
from mavo.desk import answered, ask_person, keep
from mavo.reminders import answer_question
from mavo.tasks import Blocked
from tests.test_desk import Desk, mail


def fixture(client, auth, monkeypatch):
    return Desk(client, auth, monkeypatch, [])


def publish(desk, key, question="Which date?", run=None):
    ask_person(
        SimpleNamespace(factory=desk.runtime.factory),
        run or str(uuid4()),
        desk.crew_id,
        key,
        mail(key, "Person <person@example.com>", "Planning", "Details missing"),
        question,
        ["Today", "Tomorrow"],
    )


def questions(desk):
    with desk.runtime.factory() as session:
        return [
            (r.id, r.status)
            for r in session.scalars(select(ReminderEvent).where(ReminderEvent.kind == "question"))
        ]


def test_scheduled_calendar_question_is_answerable_without_an_email(client, auth, monkeypatch):
    desk = Desk(client, auth, monkeypatch, [], sources=("calendar",))
    result = desk.run(
        lambda _: {
            "tool": "ask_you",
            "args": {"question": "When do you want to leave?", "choices": ["Morning", "Evening"]},
        }
    )
    assert "Needs you" in result
    [(identifier, _)] = questions(desk)
    assert (
        client.post(
            f"/api/v1/reminders/{identifier}/answer", headers=auth, json={"answer": "Evening"}
        ).status_code
        == 204
    )
    seen = []

    def resume(prompt):
        seen.append(prompt)
        return {"tool": "done", "args": {"summary": "Noted evening; no booking made."}}

    desk.run(resume)
    assert seen and "THEY ANSWERED" in seen[0] and "Evening" in seen[0]
    assert not desk.memory().get("desk_asks")
    assert not desk.made


def test_retry_deduplicates_and_replacement_retires_old_alert(client, auth, monkeypatch):
    desk = fixture(client, auth, monkeypatch)
    publish(desk, "thread")
    [(old, _)] = questions(desk)
    publish(desk, "thread")
    assert [identifier for identifier, _ in questions(desk)] == [old]
    publish(desk, "thread", "Morning or afternoon?")
    assert dict(questions(desk))[old] == "cancelled"
    response = client.post(
        f"/api/v1/reminders/{old}/answer", headers=auth, json={"answer": "Today"}
    )
    assert response.status_code == 409
    assert len(desk.memory()["desk_asks"]) == 1


def test_blank_and_oversized_answers_do_not_wake_or_consume_questions(client, auth, monkeypatch):
    desk = fixture(client, auth, monkeypatch)
    publish(desk, "thread")
    [(identifier, _)] = questions(desk)
    for answer in [" ", "\n\t", "x" * 1001]:
        assert (
            client.post(
                f"/api/v1/reminders/{identifier}/answer", headers=auth, json={"answer": answer}
            ).status_code
            == 422
        )
    assert not desk.memory()["desk_asks"][identifier].get("answer")
    with desk.runtime.factory() as session:
        assert answer_question(session, identifier, "   ")[0] == 422  # Telegram uses this directly.


def test_parallel_questions_and_answers_are_not_lost(client, auth, monkeypatch):
    desk = fixture(client, auth, monkeypatch)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda key: publish(desk, key), ["first", "second"]))
    ids = [identifier for identifier, _ in questions(desk)]
    assert len(ids) == 2

    def answer(identifier):
        with desk.runtime.factory() as session:
            return answer_question(session, identifier, "Answer " + identifier)

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(answer, ids)) == [None, None]
    # Fresh sessions reconstruct everything without a waiting Future or an open UI.
    with desk.runtime.factory() as session:
        crew = session.get(CrewInstance, desk.crew_id)
        replies = answered(crew)
        assert {r["_ask"] for r in replies} == set(ids)
        assert all(r["_answer"] == "Answer " + r["_ask"] for r in replies)
        assert crew.permissions == ["model:invoke"]


def test_concurrent_duplicate_answer_first_commit_wins(client, auth, monkeypatch):
    desk = fixture(client, auth, monkeypatch)
    publish(desk, "thread")
    [(identifier, _)] = questions(desk)

    def submit(value):
        with desk.runtime.factory() as session:
            return answer_question(session, identifier, value)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, ["Morning", "Evening"]))
    assert results.count(None) == 1
    assert sum(bool(r and r[0] == 409) for r in results) == 1
    assert desk.memory()["desk_asks"][identifier]["answer"] in ["Morning", "Evening"]


def test_stale_generation_is_not_answered_and_paused_crew_is_not_started(client, auth, monkeypatch):
    desk = fixture(client, auth, monkeypatch)
    publish(desk, "thread")
    [(identifier, _)] = questions(desk)
    with desk.runtime.factory() as session:
        crew = session.get(CrewInstance, desk.crew_id)
        crew.runtime_generation += 1
        session.commit()
    assert (
        client.post(
            f"/api/v1/reminders/{identifier}/answer", headers=auth, json={"answer": "Tomorrow"}
        ).status_code
        == 409
    )
    publish(desk, "thread", "Which date now?")
    current = next(identifier for identifier, state in questions(desk) if state != "cancelled")
    with desk.runtime.factory() as session:
        crew = session.get(CrewInstance, desk.crew_id)
        crew.is_running = False
        session.commit()
    assert (
        client.post(
            f"/api/v1/reminders/{current}/answer", headers=auth, json={"answer": "Tomorrow"}
        ).status_code
        == 204
    )
    with desk.runtime.factory() as session:
        assert not session.get(CrewInstance, desk.crew_id).is_running


def test_question_limit_never_discards_pending_input(client, auth, monkeypatch):
    desk = fixture(client, auth, monkeypatch)
    monkeypatch.setattr("mavo.desk.ASKS", 1)
    publish(desk, "first")
    with pytest.raises(Blocked, match="no questions were discarded"):
        publish(desk, "second")
    assert len(questions(desk)) == 1
    assert len(desk.memory()["desk_asks"]) == 1


def test_next_question_preserves_an_answer_not_yet_consumed(client, auth, monkeypatch):
    desk = fixture(client, auth, monkeypatch)
    publish(desk, "thread")
    [(identifier, _)] = questions(desk)
    with desk.runtime.factory() as session:
        assert answer_question(session, identifier, "Tomorrow") is None
    publish(desk, "thread", "What time tomorrow?")
    saved = desk.memory()["desk_asks"]
    assert len(saved) == 2
    assert saved[identifier]["answer"] == "Tomorrow"
    assert dict(questions(desk))[identifier] == "dismissed"


def test_cancelled_run_cannot_publish_a_late_question(client, auth, monkeypatch):
    desk = Desk(client, auth, monkeypatch, [], sources=("calendar",))
    desk.run(lambda _: {"tool": "ask_you", "args": {"question": "Which day?"}})
    with desk.runtime.factory() as session:
        alert = session.scalar(select(ReminderEvent).where(ReminderEvent.kind == "question"))
        run_id = alert.task_run_id
        session.get(TaskRun, run_id).status = "cancelled"
        session.commit()
    with pytest.raises(Blocked, match="no longer active"):
        publish(desk, "late-question", run=run_id)
    assert len(questions(desk)) == 1


def test_checkpoint_and_question_reply_preserve_each_other(client, auth, monkeypatch):
    desk = fixture(client, auth, monkeypatch)
    publish(desk, "thread")
    [(identifier, _)] = questions(desk)

    def save_progress():
        with desk.runtime.factory() as session:
            keep(session, desk.crew_id, "thread", {"state": "Waiting for the day"}, None)

    def save_answer():
        with desk.runtime.factory() as session:
            assert answer_question(session, identifier, "Tomorrow") is None

    with ThreadPoolExecutor(max_workers=2) as pool:
        progress = pool.submit(save_progress)
        reply = pool.submit(save_answer)
        progress.result()
        reply.result()
    memory = desk.memory()
    assert memory["desk_asks"][identifier]["answer"] == "Tomorrow"
    assert memory["desk_memory"]["thread"]["state"] == "Waiting for the day"
