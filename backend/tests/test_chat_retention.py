"""Retention tests run against temporary databases, never the user's workspace."""

from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from mavo.chat_retention import expire_chats
from mavo.database import (
    Conversation,
    ConversationEvent,
    CoordinatorSession,
    CoordinatorTurn,
    Message,
    TaskRun,
    WorkspaceSetting,
    utcnow,
)


def fixture_chat(factory, *, busy=False, waiting=False):
    with factory() as session:
        now = utcnow()
        chat = Conversation(title="Private expired title")
        session.add(chat)
        session.flush()
        old = Message(
            conversation_id=chat.id,
            role="user",
            content="expired",
            created_at=now - timedelta(hours=25),
        )
        new = Message(conversation_id=chat.id, role="user", content="recent", created_at=now)
        thread = CoordinatorSession(
            id=str(uuid4()),
            conversation_id=chat.id,
            messages=[
                {"role": "user", "content": "expired"},
                {"role": "user", "content": "recent"},
            ],
            lease_until=now + timedelta(minutes=1) if busy else None,
        )
        session.add_all([old, new, thread])
        session.flush()
        turn = CoordinatorTurn(
            id=str(uuid4()),
            session_id=thread.id,
            fingerprint="hash",
            result={"reply": "expired"},
            request_payload={"text": "expired"},
            created_at=old.created_at,
        )
        session.add(turn)
        if waiting:
            session.add(
                ConversationEvent(
                    source_key=str(uuid4()),
                    conversation_id=chat.id,
                    kind="question",
                    sender="crew",
                    status="pending",
                    payload={"question": "still pending"},
                )
            )
        session.commit()
        return chat.id, thread.id, turn.id


def test_expiry_cleans_both_chat_and_model_context_preserving_idempotency(client):
    factory = client.app.state.crew_runtime.factory
    chat_id, thread_id, turn_id = fixture_chat(factory)
    with factory() as session:
        assert expire_chats(session) == 1
        session.commit()
    with factory() as session:
        assert [m.content for m in session.scalars(select(Message))] == ["recent"]
        assert session.get(CoordinatorSession, thread_id).messages == [
            {"role": "user", "content": "recent"}
        ]
        assert session.get(Conversation, chat_id).title == "recent"
        turn = session.get(CoordinatorTurn, turn_id)
        assert turn.result == {"expired_chat": True} and turn.request_payload is None
        assert turn.fingerprint == "hash"
        assert expire_chats(session) == 0


@pytest.mark.parametrize("busy,waiting", [(True, False), (False, True)])
def test_busy_and_unanswered_chats_are_not_erased(client, busy, waiting):
    factory = client.app.state.crew_runtime.factory
    fixture_chat(factory, busy=busy, waiting=waiting)
    with factory() as session:
        assert expire_chats(session) == 0
        assert len(list(session.scalars(select(Message)))) == 2


def test_chats_with_an_agent_are_kept_for_good(client):
    """The rule: Mavo Core's chats disappear after 24 hours; chats with an agent stay."""
    factory = client.app.state.crew_runtime.factory
    with factory() as session:
        old = (utcnow() - timedelta(hours=25)).isoformat()
        session.add(
            WorkspaceSetting(
                key="asks:fixture",
                value={
                    "items": [
                        {"id": "expired", "at": old, "pending": False},
                        {"id": "pending", "at": old, "pending": True},
                        {"id": "legacy", "pending": False},
                    ]
                },
            )
        )
        session.add(
            TaskRun(
                id="history", title="Audit", plan={}, status="done", result="Original work report"
            )
        )
        session.commit()
    with factory() as session:
        expire_chats(session)
        session.commit()
    with factory() as session:
        assert [i["id"] for i in session.get(WorkspaceSetting, "asks:fixture").value["items"]] == [
            "expired",
            "pending",
            "legacy",
        ]
        assert session.get(TaskRun, "history").result == "Original work report"


def test_core_chats_always_expire_after_a_day_with_no_setting_to_change_it(client, auth):
    assert client.get("/api/v1/chat-retention", headers=auth).json() == {"hours": 24}
    assert client.put("/api/v1/chat-retention", headers=auth, json={"hours": 0}).status_code == 405
    assert client.get("/api/v1/chat-retention", headers=auth).json() == {"hours": 24}
    assert client.get("/api/v1/chat-retention").status_code == 401


def test_expired_turn_cannot_replay_an_assignment(client, auth):
    import hashlib

    from mavo.schemas import CoordinatorRequest

    factory = client.app.state.crew_runtime.factory
    chat_id, thread_id, turn_id = fixture_chat(factory)
    request = CoordinatorRequest(
        message="Do not repeat this work",
        conversation_id=chat_id,
        session_id=thread_id,
        request_id=turn_id,
    )
    with factory() as session:
        turn = session.get(CoordinatorTurn, turn_id)
        turn.fingerprint = hashlib.sha256(request.model_dump_json().encode()).hexdigest()
        session.commit()
    response = client.post("/api/v1/core/turn", headers=auth, json=request.model_dump())
    assert response.status_code == 410
    assert "expired" in response.text


def test_pending_task_and_draft_setup_survive_expiry(client):
    from mavo.database import CrewInstance

    factory = client.app.state.crew_runtime.factory
    chat_id, thread_id, _ = fixture_chat(factory)
    with factory() as session:
        session.add(
            TaskRun(title="Needs an answer", status="needs_you", plan={}, conversation_id=chat_id)
        )
        session.commit()
    with factory() as session:
        assert expire_chats(session) == 0
        for run in session.scalars(select(TaskRun)):
            run.status = "done"
        draft = CrewInstance(
            name="Unfinished setup",
            template_id="schedule",
            status="draft",
            provider="ollama",
            model="fixture",
            responsibilities="A fixture",
        )
        session.add(draft)
        session.flush()
        session.get(CoordinatorSession, thread_id).crew_id = draft.id
        session.commit()
    with factory() as session:
        assert expire_chats(session) == 0


def test_a_chat_that_made_an_agent_is_kept_until_the_agent_is_deleted(client, auth):
    from mavo.database import CrewInstance

    factory = client.app.state.crew_runtime.factory
    chat_id, thread_id, _ = fixture_chat(factory)
    with factory() as session:
        crew = CrewInstance(
            name="Credit Watch",
            template_id="schedule",
            status="active",
            provider="ollama",
            model="fixture",
            responsibilities="A fixture",
        )
        session.add(crew)
        session.flush()
        crew_id = crew.id
        session.get(CoordinatorSession, thread_id).crew_id = crew_id
        session.commit()
    # Not erased after a day, even once the agent is running.
    with factory() as session:
        assert expire_chats(session) == 0
        session.commit()
    # Not deleted by hand while the agent exists.
    refused = client.delete(f"/api/v1/conversations/{chat_id}", headers=auth)
    assert refused.status_code == 409 and "Credit Watch" in refused.text
    with factory() as session:
        assert session.get(Conversation, chat_id) is not None
    # Once the agent is deleted, the chat is the person's to delete.
    assert client.delete(f"/api/v1/crew/{crew_id}", headers=auth).status_code == 204
    with factory() as session:
        assert session.get(Conversation, chat_id) is not None
    assert client.delete(f"/api/v1/conversations/{chat_id}", headers=auth).status_code == 204


def test_a_chat_shared_by_two_agents_stays_while_either_exists(client, auth):
    from mavo.database import CrewInstance

    factory = client.app.state.crew_runtime.factory
    chat_id, thread_id, _ = fixture_chat(factory)
    with factory() as session:
        crews = [
            CrewInstance(name=n, template_id="schedule", status="active", provider="ollama", model="fixture", responsibilities="A fixture")
            for n in ("One", "Two")
        ]
        session.add_all(crews)
        session.flush()
        ids = [c.id for c in crews]
        thread = session.get(CoordinatorSession, thread_id)
        thread.crew_id, thread.crew_ids = ids[0], ids
        session.commit()
    assert client.delete(f"/api/v1/crew/{ids[0]}", headers=auth).status_code == 204
    with factory() as session:
        assert session.get(Conversation, chat_id) is not None  # Two still uses it
    assert client.delete(f"/api/v1/conversations/{chat_id}", headers=auth).status_code == 409
    assert client.delete(f"/api/v1/crew/{ids[1]}", headers=auth).status_code == 204
    assert client.delete(f"/api/v1/conversations/{chat_id}", headers=auth).status_code == 204
