"""Learning about the person from their mail, when they turn it on: new emails are read in small
batches and a model keeps the lasting facts (people and who they are, places, work, regular
commitments, preferences) in Mavo's shared memory, the same list every agent reads and the person
can edit. What is worth keeping, and which older fact a new one replaces, the model decides; code
keeps out passwords, codes and card numbers (add_fact), and only reads mail newer than it has seen.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import Counter
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from mavo.database import CrewInstance, ModelRoute, WorkspaceSetting, utcnow
from mavo.shared_memory import add_fact, facts

logger = logging.getLogger(__name__)

KEY = "mail-learning"
SOURCE = "Your mail"
BATCH = 15  # emails per model call
PER_ROUND = 3  # calls per round, at most: a full inbox is learned over a few rounds
EVERY = 3 * 3600  # seconds between rounds
MAX_NEW = 12  # facts one batch may add
LOCK = asyncio.Lock()  # one round at a time, from the schedule or the Learn now button

SYSTEM = """You keep a short, accurate knowledge base about one person, for the assistants that
work for them. Below are facts already kept (with ids) and some of their recent emails.

Keep only what will still be true and useful in a month: who people are to them (manager, mentor,
landlord, family, recruiter at X), where they work or study and their role, places they live or
go regularly, recurring commitments, accounts and services they use, preferences they show.
Write each as one plain sentence about the person ("Priya Nair is their manager at Acme").

Never keep: passwords, codes, card or account numbers, money amounts, health details, anything
from newsletters, promotions or automated notices, one-off events that will pass, or guesses.
When a new fact corrects or updates a kept one, give that fact's id in "replaces".

Reply with ONLY one JSON object:
{"facts": [{"text": "<one sentence>", "replaces": "<id of the kept fact it updates, or null>"}]}
Give an empty list when there is nothing lasting."""


def state(session) -> dict:
    saved = session.get(WorkspaceSetting, KEY)
    return dict(saved.value or {}) if saved else {}


def save(session, **change) -> dict:
    value = {**state(session), **change}
    saved = session.get(WorkspaceSetting, KEY)
    if saved:
        saved.value = value
    else:
        session.add(WorkspaceSetting(key=KEY, value=value))
    return value


def route_for(session) -> ModelRoute | None:
    """The model the person's agents use most; with no agents, the first model they added."""
    used = Counter(
        c.route_id
        for c in session.query(CrewInstance).filter(CrewInstance.hidden.is_(False))
        if c.route_id
    )
    for route_id, _ in used.most_common():
        if route := session.get(ModelRoute, route_id):
            return route
    return session.query(ModelRoute).order_by(ModelRoute.created_at).first()


def arrived(item: dict) -> int:
    try:
        return int(item.get("internal_date") or 0)
    except (TypeError, ValueError):
        return 0


def readable(runtime) -> bool:
    pool = getattr(runtime, "google_pool", None)
    try:
        status = pool.auth.status() if pool else {}
    except Exception:  # noqa: BLE001
        return False
    return bool(status.get("signed_in")) and "gmail:read" in status.get("capabilities", [])


async def learn_round(runtime) -> dict:
    """One round: the mail newer than last time, a few batches, facts kept. Returns the state."""
    from mavo.three_stage import parse

    factory = runtime.factory
    with factory() as session:
        now = state(session)
        if not now.get("on"):
            return now
        route = route_for(session)
        if route is None:
            save(session, error="Add a model first, in Models.")
            session.commit()
            return state(session)
        route = (route.provider, route.model, route.credential_id)
    if not readable(runtime):
        with factory() as session:
            save(session, error="Connect Google and allow reading Gmail, in Resources.")
            session.commit()
            return state(session)
    since = int(now.get("since") or 0)
    try:
        items = (await runtime.google_pool.read("gmail")).get("items") or []
    except Exception as exc:  # noqa: BLE001 - said, and tried again next round
        with factory() as session:
            save(session, error=f"Could not read your mail: {str(exc)[:200]}")
            session.commit()
            return state(session)
    fresh = sorted((i for i in items if isinstance(i, dict) and arrived(i) > since), key=arrived)[
        : BATCH * PER_ROUND
    ]
    added = 0
    for start in range(0, len(fresh), BATCH):
        batch = fresh[start : start + BATCH]
        mails = []
        for item in batch:
            text = ""
            try:
                text = str((await runtime.google_pool.message_body(item["id"])).get("body") or "")
            except Exception:  # noqa: BLE001 - its subject and sender still say something
                logger.info("Could not read one email's text", exc_info=True)
            mails.append(
                {
                    k: item.get(k)
                    for k in ("sender", "from", "to", "subject", "date", "snippet")
                    if item.get(k)
                }
                | ({"text": text[:1500]} if text else {})
            )
        with factory() as session:
            kept = [{"id": f["id"], "text": f["text"]} for f in facts(session)][-200:]
        prompt = (
            "KEPT FACTS:\n"
            + json.dumps(kept, ensure_ascii=False)[:20000]
            + "\n\nEMAILS:\n"
            + json.dumps(mails, ensure_ascii=False, default=str)[:40000]
        )
        try:
            raw = await runtime.router.chat(
                route[0], route[1], [{"role": "user", "content": prompt}], SYSTEM, route[2]
            )
            found = parse(raw).get("facts") or []
        except Exception as exc:  # noqa: BLE001 - this batch is tried again next round
            with factory() as session:
                save(session, error=f"The model could not read this batch: {str(exc)[:200]}")
                session.commit()
            break
        with factory() as session:
            ids = {f["id"] for f in facts(session)}
            for fact in [f for f in found if isinstance(f, dict)][:MAX_NEW]:
                replaces = fact.get("replaces")
                if add_fact(
                    session,
                    str(fact.get("text") or ""),
                    source=SOURCE,
                    replaces=[replaces] if replaces in ids else (),
                ):
                    added += 1
            save(session, since=arrived(batch[-1]), error=None)
            session.commit()
    with factory() as session:
        value = save(
            session,
            last=utcnow().isoformat(),
            learned=int(state(session).get("learned") or 0) + added,
        )
        session.commit()
        return value


async def keep_learning(runtime) -> None:
    """Runs while Mavo runs: a round now and then, only while the person has it on."""
    while True:
        try:
            with runtime.factory() as session:
                on = state(session).get("on")
            if on and not LOCK.locked():
                async with LOCK:
                    await learn_round(runtime)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - it keeps going
            logger.warning("Learning from mail failed", exc_info=True)
        await asyncio.sleep(EVERY)


class Switch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on: bool


def view(value: dict) -> dict:
    return {
        "on": bool(value.get("on")),
        "last": value.get("last"),
        "learned": int(value.get("learned") or 0),
        "error": value.get("error"),
    }


def build_mail_learning_api(runtime) -> APIRouter:
    router = APIRouter()

    @router.get("/memory/mail")
    def status():
        with runtime.factory() as session:
            return view(state(session))

    @router.put("/memory/mail")
    def switch(payload: Switch):
        with runtime.factory() as session:
            value = save(session, on=payload.on, error=None)
            if payload.on and not value.get("since"):
                # From the last month, not the whole inbox's history.
                month = datetime.now(UTC).timestamp() - 30 * 86400
                value = save(session, since=int(month * 1000))
            session.commit()
            return view(value)

    @router.post("/memory/mail/run")
    async def run_now():
        if LOCK.locked():
            raise HTTPException(409, "Already learning.")
        async with LOCK:
            return view(await learn_round(runtime))

    return router
