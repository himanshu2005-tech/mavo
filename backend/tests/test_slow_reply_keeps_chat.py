"""A reply that takes long (a design the model got wrong three times took over four minutes)
keeps its chat: its claim is renewed while it works, and a message sent meanwhile is answered
after it, never instead of it ("This planning turn expired")."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

from mavo.database import CoordinatorSession, utcnow


def test_a_reply_still_being_written_keeps_its_claim(client):
    planner = client.app.state.crew_runtime.planner
    now = utcnow()
    with planner.factory() as session:
        session.add(
            CoordinatorSession(
                id="slow", messages=[], active_request="r1", lease_until=now + timedelta(seconds=5)
            )
        )
        session.add(
            CoordinatorSession(
                id="other", messages=[], active_request="r9", lease_until=now
            )
        )
        session.commit()

    async def run():
        keeper = asyncio.create_task(
            planner.keep_claim(SimpleNamespace(session_id="slow", request_id="r1"), every=0.05)
        )
        await asyncio.sleep(0.2)
        keeper.cancel()

    asyncio.run(run())
    with planner.factory() as session:
        held = session.get(CoordinatorSession, "slow").lease_until
        held = held if held.tzinfo else held.replace(tzinfo=now.tzinfo)
        assert held > now + timedelta(seconds=200)  # renewed, not left to run out
        other = session.get(CoordinatorSession, "other").lease_until
        other = other if other.tzinfo else other.replace(tzinfo=now.tzinfo)
        assert other <= now + timedelta(seconds=1)  # another chat's claim is not touched


def test_a_message_sent_meanwhile_waits_for_the_reply_being_written(client):
    from mavo import crew_planner

    planner = client.app.state.crew_runtime.planner
    with planner.factory() as session:
        session.add(
            CoordinatorSession(
                id="busy",
                messages=[],
                active_request="first",
                lease_until=utcnow() + timedelta(seconds=220),
            )
        )
        session.commit()
    order = []

    async def run():
        async def first():
            await asyncio.sleep(0.3)
            order.append("first done")

        job = asyncio.create_task(first())
        crew_planner.ACTIVE_TURNS["first"] = job
        await planner.after_previous(
            SimpleNamespace(session_id="busy", request_id="second"), wait=0.01
        )
        order.append("second goes on")
        crew_planner.ACTIVE_TURNS.pop("first", None)

    asyncio.run(run())
    assert order == ["first done", "second goes on"]  # not cut off after `wait`
