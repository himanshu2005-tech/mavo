"""Looking at a picture of a page (sight.py, ModelRouter.see/can_see): which models are sent a
picture, what is sent, and that each look counts against the agent's daily AI calls."""

import asyncio
import json

import httpx

from mavo.credentials import MemoryCredentialStore
from mavo.model_router import ModelRouter


class NoOllama:
    pass


def router(handler):
    store = MemoryCredentialStore()
    store.set("airouter", "key-1")
    return ModelRouter(NoOllama(), store, httpx.MockTransport(handler))


def test_only_a_model_its_provider_lists_as_seeing_is_sent_a_picture():
    asked = []

    def handler(request):
        asked.append(request.url.path)
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "minimax/minimax-m3.1-flash", "tags": ["vision", "tool-use"]},
                    {"id": "minimax/minimax-m2.5", "tags": ["reasoning"]},
                ]
            },
        )

    r = router(handler)

    async def check():
        assert await r.can_see("airouter", "minimax/minimax-m3.1-flash")
        assert not await r.can_see("airouter", "minimax/minimax-m2.5")
        assert not await r.can_see("ollama", "llava")
        assert await r.can_see("anthropic", "claude-haiku-5-5")

    asyncio.run(check())
    assert asked == ["/v1/models"], "the list is asked once, then remembered"


def test_a_look_sends_one_picture_and_one_question_and_returns_words():
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "March, 42."}}]})

    r = router(handler)
    answer = asyncio.run(
        r.see("airouter", "minimax/minimax-m3.1-flash", b"\xff\xd8pic", "Tallest bar?", "SEE")
    )
    assert answer == "March, 42."
    (body,) = sent
    system, user = body["messages"]
    assert system == {"role": "system", "content": "SEE"}
    assert user["content"][0] == {"type": "text", "text": "Tallest bar?"}
    assert user["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,/9h")
    assert body["max_tokens"] <= 1500


def test_each_look_is_one_of_the_agents_daily_ai_calls(tmp_path):
    from mavo.database import Base, CrewInstance, ModelRoute, build_session_factory
    from mavo.sight import Sight

    factory = build_session_factory(f"sqlite:///{tmp_path / 'm.db'}")
    Base.metadata.create_all(factory.kw["bind"])
    with factory() as session:
        route = ModelRoute(name="r", provider="airouter", model="m", credential_id="airouter")
        session.add(route)
        session.flush()
        crew = CrewInstance(
            name="Scout",
            template_id="schedule",
            status="active",
            responsibilities="Watch jobs",
            provider="airouter",
            model="m",
            route_id=route.id,
            daily_calls_used=0,
        )
        session.add(crew)
        session.commit()
        crew_id = crew.id

    class Router:
        async def see(self, *args):
            return "seen"

    sight = Sight(factory, Router())
    assert asyncio.run(sight.look(crew_id, b"x", "What?"))["answer"] == "seen"
    with factory() as session:
        crew = session.get(CrewInstance, crew_id)
        assert crew.daily_calls_used == 1
        crew.daily_calls_used = 10_000
        session.commit()
    try:
        asyncio.run(sight.look(crew_id, b"x", "What?"))
        raise AssertionError("a look past the daily limit must be refused")
    except ValueError as exc:
        assert "daily limit" in str(exc)
