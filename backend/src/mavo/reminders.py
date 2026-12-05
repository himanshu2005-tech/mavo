from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime, time

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from mavo.daily_triggers import rules_for
from mavo.database import CrewInstance, ReminderEvent, utcnow


def set_notification_access(session: Session, crew: CrewInstance, allowed: bool) -> None:
    """Reset delivery baselines on a grant transition, not physical alert hysteresis."""
    previously_allowed = "notifications:show" in crew.permissions
    crew.permissions = [p for p in crew.permissions if p != "notifications:show"] + (
        ["notifications:show"] if allowed else []
    )
    if previously_allowed != allowed:
        crew.observation = {
            key: value
            for key, value in crew.observation.items()
            if key not in {"delivered_status", "delivered_alerts", "delivered_device_error"}
        }
    if not allowed:
        session.execute(
            update(ReminderEvent)
            .where(
                ReminderEvent.crew_id == crew.id,
                ReminderEvent.kind == "crew_update",
                ReminderEvent.status.in_(["pending", "digest"]),
            )
            .values(status="cancelled")
        )


DAILY_PATTERN = re.compile(
    r"\b(?:at\s*)?(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<period>am|pm)\b",
    re.IGNORECASE,
)


def parse_daily_time(text: str) -> str | None:
    lowered = text.lower()
    if "every day" not in lowered and "everyday" not in lowered and "daily" not in lowered:
        return None
    match = DAILY_PATTERN.search(text)
    if not match:
        return None
    hour = int(match.group("hour"))
    minute = int(match.group("minute") or 0)
    if hour < 1 or hour > 12 or minute > 59:
        return None
    if match.group("period").lower() == "pm" and hour != 12:
        hour += 12
    if match.group("period").lower() == "am" and hour == 12:
        hour = 0
    return f"{hour:02d}:{minute:02d}"


def backfill_daily_schedules(session: Session) -> None:
    crews = session.scalars(
        select(CrewInstance).where(
            CrewInstance.template_id == "schedule",
            CrewInstance.schedule_time.is_(None),
        )
    ).all()
    changed = False
    for crew in crews:
        parsed = parse_daily_time(crew.responsibilities)
        if parsed:
            crew.schedule_time = parsed
            crew.reminder_text = crew.responsibilities
            changed = True
    if changed:
        session.commit()


def create_due_reminders(session: Session, now: datetime | None = None) -> list[ReminderEvent]:
    local_now = now or datetime.now().astimezone()
    if local_now.tzinfo is None:
        local_now = local_now.astimezone()
    crews = session.scalars(
        select(CrewInstance).where(
            CrewInstance.trigger_type == "daily",
            CrewInstance.status == "active",
            CrewInstance.is_running.is_(True),
        )
    ).all()
    today = local_now.date().isoformat()
    from mavo.crew_workers import ends_on, finish_crew

    for crew in crews:
        until = ends_on(crew)
        if until and local_now.date() > until:
            # A one-time reminder (or one with an end date) is over: it stops, marked done.
            finish_crew(session, crew, f"Its last reminder was on {until:%d %b %Y}.")
            session.commit()
            continue
        for rule in rules_for(crew):
            if not rule.enabled or not rule.fires_on(local_now.date()):
                continue
            hour, minute = (int(part) for part in rule.time.split(":"))
            scheduled_local = datetime.combine(
                local_now.date(), time(hour=hour, minute=minute), tzinfo=local_now.tzinfo
            )
            if scheduled_local > local_now:
                continue
            # The pre-multi-trigger key format is kept for a single legacy schedule so an
            # upgrade never re-delivers a reminder that was already shown today.
            short = hashlib.sha1(rule.id.encode()).hexdigest()[:8]
            key = f"{crew.id}:{today}" if rule.id == "legacy" else f"{crew.id}:{short}:{today}"
            event = ReminderEvent(
                crew_id=crew.id,
                crew_name=crew.name,
                message=rule.message or crew.reminder_text or crew.responsibilities,
                scheduled_for=scheduled_local.astimezone(UTC),
                local_date=today,
                deduplication_key=key,
                status="pending",
            )
            session.add(event)
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                continue
            # The reminder has fired (once a day per time): Crew that hear from this one are
            # handed it and woken ("whenever my Lunch Reminder goes off, put my laptop to sleep").
            from mavo.crew_workers import deliver_handoffs

            deliver_handoffs(
                session, crew, f"{crew.name} went off at {rule.time}: {event.message}"[:1500]
            )
            session.commit()
    pending = list(
        session.scalars(
            select(ReminderEvent)
            .join(CrewInstance, CrewInstance.id == ReminderEvent.crew_id)
            .where(
                ReminderEvent.status == "pending",
                CrewInstance.status == "active",
                CrewInstance.is_running.is_(True),
                or_(
                    CrewInstance.trigger_type == "daily",
                    ReminderEvent.kind.in_(["crew_update", "approval", "question", "permission"]),
                ),
                # Crew results remain available after midnight/restart in Missed.
                # Daily time reminders keep their same-day delivery semantics.
                or_(
                    ReminderEvent.kind.in_(["crew_update", "approval", "question", "permission"]),
                    ReminderEvent.local_date == local_now.date().isoformat(),
                ),
                ReminderEvent.scheduled_for <= local_now.astimezone(UTC),
            )
            .order_by(ReminderEvent.scheduled_for)
        ).all()
    )
    result = []
    for event in pending:
        crew = session.get(CrewInstance, event.crew_id)
        # A change waiting for the person's OK ("approval") always reaches them: without it,
        # the crew waits and they never know. Routine updates follow their alert setting.
        if crew is None or from_removed_agent(session, event):
            # Its agent was deleted: nothing of it pops up. (A missing agent here once failed
            # the whole check, so no alert reached the desktop at all.)
            event.status = "cancelled"
        elif event.kind == "crew_update" and "notifications:show" not in crew.permissions:
            event.status = "cancelled"
        else:
            result.append(event)
    session.commit()
    return result


def approval_alert(session: Session, crew: CrewInstance, action_id: str, message: str) -> bool:
    """A desktop alert for one change waiting for the person's OK, carrying the change so the
    alert's own buttons answer it (Run or Approve, and Deny). One per change; always delivered.
    A held command once only said "Open Actions to review it", with no way to answer there."""
    from mavo.database import utcnow

    key = f"approval:{action_id}"
    if session.scalar(select(ReminderEvent.id).where(ReminderEvent.deduplication_key == key)):
        return False
    now = utcnow()
    now = now if now.tzinfo else now.replace(tzinfo=UTC)
    session.add(
        ReminderEvent(
            crew_id=crew.id,
            crew_name=crew.name[:80],
            kind="approval",
            message=message[:1500],
            scheduled_for=now,
            local_date=now.astimezone().date().isoformat(),
            deduplication_key=key,
            status="pending",
            task_run_id=(crew.configuration_plan or {}).get("task_run_id"),
            task_step_id=f"action:{action_id}",  # whole: the alert answers this exact change
        )
    )
    return True


def lock_question_owner(session: Session, crew_id: str) -> CrewInstance | None:
    """Serialize updates to a Crew's bounded question map before reading it.

    A no-op row update takes a write lock on SQLite and a row lock on other
    SQLAlchemy databases, without changing the Crew's configuration/generation.
    Callers commit the question and its alert in the same transaction.
    """
    changed = session.execute(
        update(CrewInstance)
        .where(CrewInstance.id == crew_id)
        .values(observation=CrewInstance.observation)
        .execution_options(synchronize_session=False)
    )
    return session.get(CrewInstance, crew_id, populate_existing=True) if changed.rowcount else None


def answer_question(session, reminder_id: str, answer: str) -> tuple[int, str] | None:
    """The person answers an agent's question (from its desktop alert, or from Telegram): the
    agent carries that item on with the answer. Returns (status, why) when it cannot."""
    answer = answer.strip()
    if not answer or len(answer) > 1000:
        return 422, "Please provide an answer between 1 and 1000 characters"
    reminder = session.get(ReminderEvent, reminder_id)
    if reminder is None or reminder.kind != "question":
        return 404, "Question not found"
    crew = lock_question_owner(session, reminder.crew_id)
    if crew is None:
        return 404, "This Crew no longer exists"
    session.refresh(reminder)
    observation = dict(crew.observation or {})
    asks = dict(observation.get("desk_asks") or {})
    if crew.status != "active" or reminder.status == "cancelled":
        return 409, "This question is no longer active"
    if reminder.id not in asks or asks[reminder.id].get("answer"):
        return 409, "Already answered"
    pending = asks[reminder.id]
    if pending.get("generation", crew.runtime_generation) != crew.runtime_generation:
        return 409, "This question belongs to an earlier Crew run"
    asks[reminder.id] = {**pending, "answer": answer}
    crew.observation = {**observation, "desk_asks": asks, "question": None}
    reminder.status = "dismissed"
    reminder.dismissed_at = utcnow()
    if crew.is_running:
        crew.runtime_state = "waiting"
        crew.next_run_at = utcnow()  # now, not at its next mail
    session.commit()
    return None


def from_removed_agent(session, event) -> bool:
    """An update whose agent the person deleted: not shown any more. A summary Mavo wrote of
    held updates ("1 update from Hourly Email Summary") goes with the agent it summarised; Mavo's
    own updates (a one-time task's result) stay."""
    if event.crew_id and session.get(CrewInstance, event.crew_id) is None:
        return True
    key = event.deduplication_key or ""
    if key.startswith("summary:"):
        source = session.get(ReminderEvent, key.split(":", 2)[1])
        if source is not None and source.crew_id:
            agent = session.get(CrewInstance, source.crew_id)
            return agent is None or agent.status == "deleted"
        # Its source went with its agent: the agents its heading names (Mavo writes it as
        # "N updates from A, B"), and none of them is one of the person's agents now.
        heading = re.match(
            r"\d+ updates? from (.+?)(?: and \d+ more)?\s*(?:\n|$)", event.message or ""
        )
        if heading:
            named = {n.strip() for n in heading.group(1).split(",") if n.strip()}
            alive = {
                c.name for c in session.query(CrewInstance).filter(CrewInstance.status != "deleted")
            }
            return bool(named) and not (named & alive)
    return False


def plain_line(text: str, limit: int = 140) -> str:
    """A report's opening, as one line of plain text for a list: no LaTeX or markdown marks."""
    s = re.sub(r"\\(?:sub)*section\*?\{([^}]*)\}", r"\1: ", text or "")
    s = re.sub(r"\\(?:textbf|textit|emph|texttt|underline)\{([^}]*)\}", r"\1", s)
    s = re.sub(r"\\href\{[^}]*\}\{([^}]*)\}", r"\1", s)
    s = re.sub(r"\\(?:begin|end)\{[^}]*\}|\\item\b|\\\\", " ", s)
    s = re.sub(r"\\([$%&#_{}])", r"\1", s)
    from mavo.report_style import without_layout

    s = without_layout(s)  # \hfill and any other command: never shown by name
    s = re.sub(r"[*_`#>]+", "", s)
    s = re.sub(r"\s+", " ", s).strip(" :")
    return s[:limit]
