"""A model whose account ran out of credit is set aside while another can do the work."""

import asyncio

import pytest

from mavo.database import ModelRoute
from mavo.model_router import ModelProviderError


def test_a_model_out_of_credit_is_set_aside_for_work_but_not_when_it_is_the_only_one(client, auth):
    runtime = client.app.state.crew_runtime
    planner, router = runtime.planner, runtime.router
    with runtime.factory() as session:
        session.add(ModelRoute(id="air", name="AIRouter", provider="airouter", model="m", credential_id="route-air"))
        session.add(ModelRoute(id="cc", name="OpenAI", provider="openai", model="gpt", credential_id="route-cc"))
        session.commit()
    planner.credentials.set("route-air", "sk-test")
    planner.credentials.set("route-cc", "sk-test")

    async def broke(*args, **kwargs):
        raise ModelProviderError("AIRouter could not complete the request (402): Insufficient credits.")

    router._chat = broke
    with pytest.raises(ModelProviderError):
        asyncio.run(router.chat("airouter", "m", [{"role": "user", "content": "hi"}], "s", "route-air"))
    assert router.out_of_credit("airouter", "route-air")
    assert not router.out_of_credit("openai", "route-cc")
    with runtime.factory() as session:
        assert [r.id for r in planner.working_routes(session)] == ["cc"]
        assert {r.id for r in planner.agent_routes(session)} == {"air", "cc"}  # still choosable
    # A task's steps go to the model that still has credit.
    assert [m.id for m in runtime.task_runner.models()] == ["cc"]
    # Every model out of credit: they are all still tried, rather than none.
    router.spent["route-cc"] = router.spent["route-air"]
    with runtime.factory() as session:
        assert {r.id for r in planner.working_routes(session)} == {"air", "cc"}


def test_other_failures_do_not_set_a_model_aside(client):
    router = client.app.state.crew_runtime.router

    async def busy(*args, **kwargs):
        raise ModelProviderError("AIRouter could not complete the request (503)")

    router._chat = busy
    with pytest.raises(ModelProviderError):
        asyncio.run(router.chat("airouter", "m", [{"role": "user", "content": "hi"}], "s", "route-x"))
    assert not router.out_of_credit("airouter", "route-x")
