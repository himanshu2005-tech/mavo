import asyncio
from unittest.mock import AsyncMock

import pytest

from mavo.reminder_watch import snapshot, wait_for_change
from mavo.schemas import ReminderView


def test_watch_is_authenticated_and_uses_the_existing_due_projection(client, auth):
    assert client.get("/api/v1/reminders/watch").status_code == 401
    response = client.get("/api/v1/reminders/watch", headers=auth)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["reminders"] == client.get("/api/v1/reminders/due", headers=auth).json()
    assert len(response.json()["cursor"]) == 64


def test_watch_delivers_a_committed_change_without_a_browser_poll():
    calls = []

    def read():
        calls.append(1)
        return {"cursor": "old" if len(calls) == 1 else "new", "reminders": []}

    result = asyncio.run(wait_for_change(read, "old", AsyncMock(return_value=False), interval=0))
    assert result["cursor"] == "new" and len(calls) == 2


def test_watch_timeout_is_a_heartbeat_and_disconnect_cancels_the_wait():
    def read():
        return {"cursor": "same", "reminders": []}

    result = asyncio.run(wait_for_change(read, "same", AsyncMock(), timeout=0))
    assert result["cursor"] == "same"
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(wait_for_change(read, "same", AsyncMock(return_value=True)))


def test_cursor_includes_changes_to_choices_and_message_not_just_event_ids():
    from mavo.database import utcnow

    reminder = ReminderView(
        id="r1",
        crew_id="c1",
        crew_name="Crew",
        kind="question",
        message="Morning?",
        scheduled_for=utcnow(),
        local_date="2026-11-21",
        status="pending",
    )
    before = snapshot([reminder])
    reminder.choices = ["Morning", "Evening"]
    assert snapshot([reminder])["cursor"] != before["cursor"]


def test_watch_rechecks_identity_after_start(client, auth):
    client.app.state.crew_runtime.actions.session_guard = lambda: False
    assert client.get("/api/v1/reminders/watch", headers=auth).status_code == 401


def test_waiting_http_request_returns_when_an_authorized_alert_commits(client, auth, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    import mavo.reminder_watch as watch
    from mavo.database import CrewInstance, ReminderEvent, utcnow

    before = client.get("/api/v1/reminders/watch", headers=auth).json()
    reading = Event()
    original = watch.snapshot

    def observed(items):
        reading.set()
        return original(items)

    monkeypatch.setattr(watch, "snapshot", observed)
    runtime = client.app.state.crew_runtime
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            client.get, "/api/v1/reminders/watch?cursor=" + before["cursor"], headers=auth
        )
        assert reading.wait(5)
        with runtime.factory() as session:
            crew = CrewInstance(
                name="Watch fixture",
                template_id="research",
                responsibilities="Read and report",
                provider="ollama",
                model="fixture",
                status="active",
                is_running=True,
                permissions=["notifications:show"],
            )
            session.add(crew)
            session.flush()
            event = ReminderEvent(
                crew_id=crew.id,
                crew_name=crew.name,
                kind="crew_update",
                message="Report ready",
                scheduled_for=utcnow(),
                local_date="2026-11-21",
                status="pending",
                deduplication_key="watch-fixture",
            )
            session.add(event)
            session.commit()
            event_id = event.id
        response = future.result(timeout=8)
    assert response.status_code == 200
    assert response.json()["cursor"] != before["cursor"]
    assert response.json()["reminders"][0]["id"] == event_id
