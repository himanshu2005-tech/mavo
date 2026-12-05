"""Chat retention only. Execution history, permissions and saved memory are not chat."""

from datetime import UTC, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, or_, select, update

from mavo.database import (
    Conversation,
    ConversationEvent,
    CoordinatorSession,
    CoordinatorTurn,
    CrewInstance,
    Message,
    TaskRun,
    WorkspaceSetting,
    utcnow,
)

KEY = "chat-retention"


class ChatRetention(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hours: Literal[0, 24] = 24


def read_retention(session) -> ChatRetention:
    """The rule, not a choice: chats with Mavo Core disappear after 24 hours, except a chat
    that made or changed an agent, which stays until that agent is deleted; chats with an
    agent stay for good (expire_chats never touches them)."""
    return ChatRetention(hours=24)


def aware(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def expire_chats(session, *, now=None) -> int:
    """Expire completed chat content under a write fence; never abandon pending work.

    Caller commits. Idempotency tombstones remain, preventing an expired turn being replayed
    as fresh work. Busy/pending conversations wait until their work has settled.
    """
    hours = read_retention(session).hours
    if not hours:
        return 0
    now = aware(now or utcnow())
    cutoff = now - timedelta(hours=hours)
    removed = 0
    pending_updates = {
        row.value.get("id")
        for row in session.scalars(
            select(WorkspaceSetting).where(WorkspaceSetting.key.like("crew-update:%"))
        )
        if row.value.get("status") == "proposed"
    }
    waiting_rooms = {
        saved.value.get("session_id")
        for saved in session.scalars(
            select(WorkspaceSetting).where(WorkspaceSetting.key.like("asks:%"))
        )
        if any(
            item.get("pending") or item.get("update_id") in pending_updates
            for item in saved.value.get("items", [])
        )
    }
    conversations = session.scalars(select(Conversation)).all()
    for chat in conversations:
        if session.scalar(
            select(TaskRun.id)
            .where(TaskRun.conversation_id == chat.id, TaskRun.status.in_(["running", "needs_you"]))
            .limit(1)
        ) or session.scalar(
            select(ConversationEvent.id)
            .where(
                ConversationEvent.conversation_id == chat.id, ConversationEvent.status == "pending"
            )
            .limit(1)
        ):
            continue
        thread = session.scalar(
            select(CoordinatorSession).where(CoordinatorSession.conversation_id == chat.id)
        )
        if thread:
            if thread.id in waiting_rooms:
                continue
            # A chat that made or changed an agent stays as long as the agent does (draft or
            # running); it goes when the agent is deleted (api.delete_crew).
            crew_ids = [*thread.crew_ids, *([thread.crew_id] if thread.crew_id else [])]
            if crew_ids and session.scalar(
                select(CrewInstance.id).where(CrewInstance.id.in_(crew_ids)).limit(1)
            ):
                continue
            locked = session.execute(
                update(CoordinatorSession)
                .where(
                    CoordinatorSession.id == thread.id,
                    or_(
                        CoordinatorSession.lease_until.is_(None),
                        CoordinatorSession.lease_until < now,
                    ),
                )
                .values(lease_until=None, active_request=None)
                .execution_options(synchronize_session=False)
            )
            if not locked.rowcount:
                continue
        count = session.execute(
            delete(Message)
            .where(Message.conversation_id == chat.id, Message.created_at < cutoff)
            .execution_options(synchronize_session="fetch")
        ).rowcount
        if count:
            removed += count
            session.expire(chat, ["messages"])
            kept = session.scalars(
                select(Message)
                .where(Message.conversation_id == chat.id)
                .order_by(Message.created_at)
            ).all()
            if thread:
                thread.messages = [{"role": m.role, "content": m.content} for m in kept][-24:]
            chat.title = next((m.content[:160] for m in kept if m.role == "user"), "New chat")
        if thread:
            for turn in session.scalars(
                select(CoordinatorTurn).where(
                    CoordinatorTurn.session_id == thread.id, CoordinatorTurn.created_at < cutoff
                )
            ):
                if turn.result:
                    turn.request_payload = None
                    turn.result = {"expired_chat": True}
    # Chats with an agent ("asks:") are kept for good: only Mavo Core's chats expire.
    return removed
