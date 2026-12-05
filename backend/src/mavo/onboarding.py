"""First-use setup: the models (Mavo Core and agents), optional connections (Google, GitHub,
Mavo News), when agents ask first about what was connected, then a few questions about the
person.

There is no account: setup belongs to this computer's workspace. Completing setup never grants
resource or action access."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from mavo.schemas import KEYLESS
from mavo.database import CrewInstance, ModelRoute, WorkspaceSetting, utcnow

# "act" (how agents act) comes after "connect": it asks about email and GitHub only once they
# are connected; asked before, it was about accounts the person had not connected yet.
# "welcome" first: setup opened straight on choosing an AI model, before saying what Mavo is.
STEPS = ("welcome", "providers", "connect", "act", "about", "complete")
# Steps from older setups -> the current step that took their place.
OLDER = {"resources": "connect", "workplace": "about"}
SETUP_KEY = "onboarding-local"


class AboutYou(BaseModel):
    """Setup's few questions about the person, kept as facts every agent and Mavo Core use, so
    they speak and act for this person: their name, what they do, where they are, how they like
    to be spoken to, and when they work. Only the name is needed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(default="", max_length=80)
    role: str = Field(default="", max_length=120)
    place: str = Field(default="", max_length=120)
    tone: str = Field(default="", max_length=120)
    hours: str = Field(default="", max_length=200)
    language: str = Field(default="", max_length=60)
    want: str = Field(default="", max_length=2000)  # older setups asked this; still kept
    revision: int = Field(ge=0)


# Each answer as a fact "My … is …", so a changed answer replaces the old one (shared_memory).
FACTS = {
    "name": "My name is {}",
    "role": "My role is {}",
    "place": "My city is {}",
    "tone": "My preferred way to be spoken to is {}",
    "hours": "My working hours are {}",
    "language": "My preferred language is {}",
}


class SetupAction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["next", "back"]
    revision: int = Field(ge=0)


def initial():
    return {"version": 2, "step": "welcome", "revision": 0, "completed_at": None}


def load(session):
    """The saved setup, with steps from older versions (welcome, accounts, workplace) mapped
    onto the current ones."""
    row = session.get(WorkspaceSetting, SETUP_KEY)
    state = dict(row.value) if row else initial()
    if state.get("step") in OLDER:
        state["step"] = OLDER[state["step"]]
    elif state.get("step") not in STEPS:
        state["step"] = "providers"
    state["version"] = 2
    return row, state


def usable(route, credentials) -> bool:
    return route.provider in KEYLESS or bool(
        route.credential_id and credentials.get(route.credential_id)
    )


def has_model(session, credentials) -> bool:
    """A model Mavo can use: local, or with its key saved."""
    return any(usable(route, credentials) for route in session.scalars(select(ModelRoute)))


def has_core(session, credentials) -> bool:
    """A model chosen for Mavo Core (Settings → Mavo Core), local or with its key saved."""
    setting = session.get(WorkspaceSetting, "planning-route")
    route_id = (setting.value or {}).get("route_id") if setting else None
    route = session.get(ModelRoute, route_id) if route_id else None
    return route is not None and usable(route, credentials)


def has_agents(session) -> bool:
    return bool(session.scalar(select(CrewInstance.id).where(CrewInstance.hidden.is_(False))))


def missing(session, credentials, state) -> list[str]:
    """What Mavo still needs before the chat and agents: a model for Mavo Core, and who the
    person is (their name, from setup; or agents they already have)."""
    gaps = []
    if not has_core(session, credentials):
        gaps.append("providers")
    about = state.get("about") or {}
    if not (about.get("name") or about.get("want") or has_agents(session)):
        gaps.append("about")
    return gaps


def save(session, row, state):
    if row:
        row.value = state
    else:
        session.add(WorkspaceSetting(key=SETUP_KEY, value=state))
    session.commit()


def build_onboarding_api(get_session, credentials):
    router = APIRouter()

    @router.get("/onboarding")
    def status(session=Depends(get_session)):
        """Where the person is, from what Mavo has, not only a saved step: with all it needs
        they see the chat and agents; with something gone (Start over, a removed model key)
        they are back in setup, at the first thing missing."""
        row, state = load(session)
        gaps = missing(session, credentials, state)
        if not gaps and state["step"] != "complete" and has_agents(session):
            state.update(
                step="complete",
                completed_at=state.get("completed_at") or utcnow().isoformat(),
                revision=state["revision"] + 1,
            )
        elif gaps and state["step"] == "complete":
            state.update(step=gaps[0], completed_at=None, revision=state["revision"] + 1)
        else:
            return {**state, "missing": gaps}
        save(session, row, state)
        return {**state, "missing": gaps}

    @router.put("/onboarding/about")
    def about(payload: AboutYou, session=Depends(get_session)):
        """Kept for setup and as facts every agent may use."""
        from mavo.shared_memory import add_fact

        row, state = load(session)
        if state["revision"] != payload.revision or state["step"] != "about":
            raise HTTPException(409, "Setup changed. Reload setup to continue.")
        for field, fact in FACTS.items():
            if value := getattr(payload, field):
                add_fact(session, fact.format(value), source="Setup")
        state["about"] = payload.model_dump(exclude={"revision"})
        save(session, row, state)
        return {**state, "missing": missing(session, credentials, state)}

    @router.put("/onboarding")
    def advance(payload: SetupAction, session=Depends(get_session)):
        row, state = load(session)
        if state["revision"] != payload.revision:
            raise HTTPException(409, "Setup changed in another window. Reload setup to continue.")
        if state["step"] == "complete":
            raise HTTPException(409, "Setup is already complete. Use Settings to make changes.")
        index = STEPS.index(state["step"])
        if payload.action == "back":
            if index == 0:
                raise HTTPException(400, "You are already at the first step.")
            target = STEPS[index - 1]
        else:
            if state["step"] == "providers" and not has_core(session, credentials):
                raise HTTPException(409, "Choose a model for Mavo Core, with its key, first.")
            target = STEPS[index + 1]
            if target == "complete":
                gaps = missing(session, credentials, state)
                if gaps:
                    raise HTTPException(
                        409,
                        "Choose a model for Mavo Core first."
                        if "providers" in gaps
                        else "Add your name to finish.",
                    )
        state.update(step=target, revision=state["revision"] + 1)
        if target == "complete":
            state["completed_at"] = utcnow().isoformat()
        try:
            if row:
                result = session.execute(
                    update(WorkspaceSetting)
                    .where(
                        WorkspaceSetting.key == SETUP_KEY,
                        WorkspaceSetting.value["revision"].as_integer() == payload.revision,
                    )
                    .values(value=state)
                )
                if result.rowcount != 1:
                    raise HTTPException(409, "Setup changed. Reload setup to continue.")
            else:
                session.add(WorkspaceSetting(key=SETUP_KEY, value=state))
            session.commit()
        except IntegrityError:
            session.rollback()
            raise HTTPException(409, "Setup changed. Reload setup to continue.") from None
        return {**state, "missing": missing(session, credentials, state)}

    return router
