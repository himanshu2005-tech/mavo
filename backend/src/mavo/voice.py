"""How Mavo sounds when it reads an alert aloud: the person's choices, kept here so the desktop
alert and the app agree. Which of Windows' own voices (its newer "Natural" ones when the computer
has them), how loud and how fast, and whether new alerts are read aloud on their own.

The speaking itself is Windows' (the app's speech synthesis): nothing is downloaded and no voice
model of anyone else's is shipped, so there is nothing to license.
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from mavo.database import WorkspaceSetting

KEY = "voice"


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    voice: str | None = Field(default=None, max_length=160)  # a Windows voice's name; "" = best
    volume: float | None = Field(default=None, ge=0.1, le=1.0)
    speed: float | None = Field(default=None, ge=0.6, le=1.6)
    auto: bool | None = None


def state(session) -> dict:
    saved = session.get(WorkspaceSetting, KEY)
    kept = dict(saved.value or {}) if saved else {}
    value = {"voice": "", "volume": 1.0, "speed": 1.0, "auto": False}
    value.update({k: kept[k] for k in value if k in kept})
    value["volume"] = min(1.0, float(value["volume"]))  # Windows' voice is never louder than full
    return value


def build_voice_api(factory) -> APIRouter:
    router = APIRouter()

    @router.get("/voice")
    def status():
        with factory() as session:
            return state(session)

    @router.put("/voice")
    def pick(payload: Choice):
        with factory() as session:
            value = {**state(session), **payload.model_dump(exclude_none=True)}
            saved = session.get(WorkspaceSetting, KEY)
            if saved:
                saved.value = value
            else:
                session.add(WorkspaceSetting(key=KEY, value=value))
            session.commit()
            return state(session)

    return router
