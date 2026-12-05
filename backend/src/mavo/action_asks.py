"""When agents ask first: one plain choice per kind of action, made in setup's model step.

"Ask me first" holds each such change for the person's OK (on the alert, with Approve and Deny);
"Just do it" lets an agent make it under the access it was given. A new agent's requested
actions take these defaults, so it asks only where the person said it should. Deleting anything
always asks, whatever is chosen."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from mavo.database import WorkspaceSetting

KEY = "action-asks"
GROUPS: dict[str, tuple[str, ...]] = {
    # Anything that emails other people.
    "send": ("gmail.send", "calendar.invite"),
    # Adding or changing the person's own events and tasks.
    "calendar": (
        "calendar.create",
        "calendar.update",
        "tasks.create",
        "tasks.update",
        "tasks.complete",
    ),
    "github": ("github.create_issue", "github.comment"),
}
DEFAULTS = {"send": True, "calendar": False, "github": True}
ALWAYS_ASK = {"calendar.delete", "tasks.delete", "gmail.trash"}


def choices(session) -> dict[str, bool]:
    row = session.get(WorkspaceSetting, KEY)
    saved = dict(row.value) if row and isinstance(row.value, dict) else {}
    return {group: bool(saved.get(group, default)) for group, default in DEFAULTS.items()}


def ask_for(session, operation: str) -> bool | None:
    """Whether a new agent asks before this action, or None when it is not one of these."""
    if operation in ALWAYS_ASK:
        return True
    for group, operations in GROUPS.items():
        if operation in operations:
            return choices(session)[group]
    return None


class ActionAsks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    send: bool | None = None
    calendar: bool | None = None
    github: bool | None = None


def build_action_asks_api(factory) -> APIRouter:
    router = APIRouter()

    @router.get("/action-asks")
    def read():
        with factory() as session:
            return choices(session)

    @router.put("/action-asks")
    def write(payload: ActionAsks):
        with factory() as session:
            value = {**choices(session), **payload.model_dump(exclude_none=True)}
            row = session.get(WorkspaceSetting, KEY)
            if row:
                row.value = value
            else:
                session.add(WorkspaceSetting(key=KEY, value=value))
            session.commit()
            return choices(session)

    return router
