"""Human-style scenario through real APIs/runtime; only model responses are simulated."""

import json
from unittest.mock import AsyncMock

from sqlalchemy import select

from mavo.crew_composition import dispatch
from mavo.database import Conversation, CrewInstance, TaskRun
from mavo.schemas import CoordinatorDecision
from tests.test_crew_v2 import composition, spec
from tests.test_planner import planning, turn  # noqa: F401
from tests.test_tasks import wait


def test_agent_chat_refines_and_runs_without_mavo_core(planning):
    client, auth, runtime, coordinator = planning
    route = client.post(
        "/api/v1/routes",
        headers=auth,
        json={"name": "Sample connection", "provider": "ollama", "model": "fixture"},
    ).json()
    original = (
        "When asked, give one friendly sentence encouraging a small step at work. "
        "No tools or notifications."
    )
    team = composition(
        {**spec("writer", capabilities=["model:invoke"]), "instructions": original},
        spec("reviewer", depends_on=["writer"], capabilities=["model:invoke"]),
    )
    coordinator.decision = CoordinatorDecision.model_validate(
        {
            "reply": "Review this Crew.",
            "crew_proposal": {
                "name": "Conversation Sandbox",
                "template_id": "project",
                "responsibilities": original,
                "trigger_type": "manual",
                "route_id": route["id"],
                "composition": team.model_dump(),
            },
        }
    )
    source = client.post("/api/v1/core/conversations", headers=auth).json()
    created = turn(
        planning,
        "Make an encouragement Crew for work.",
        session_id=source["session_id"],
        conversation_id=source["id"],
    )
    identifier = created["draft_id"]
    activated = client.post(
        f"/api/v1/crew/{identifier}/access",
        headers=auth,
        json={"route_id": route["id"], "skip_test": True},
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["status"] == "active"
    # The chat that made it is kept while it exists; the agent never depends on it.
    assert client.delete(f"/api/v1/conversations/{source['id']}", headers=auth).status_code == 409
    with runtime.factory() as session:
        assert session.get(Conversation, source["id"]) is not None
        assert session.get(CrewInstance, identifier).responsibilities == original
    coordinator.complete = AsyncMock(
        side_effect=AssertionError("No return to Mavo Core after creation")
    )

    async def classify(*args, **kwargs):
        return json.dumps(
            {
                "kind": "preference",
                "rule": "Use exactly two short bullet points, no heading and no sign-off.",
            }
        )

    runtime.router.chat = classify
    asked = client.post(
        f"/api/v1/crew/{identifier}/asks",
        headers=auth,
        json={"question": "Make it two short bullet points instead, no heading or sign-off."},
    )
    assert asked.status_code == 200, asked.text
    item = asked.json()
    assert item["kind"] == "update"
    review = client.get(f"/api/v1/crew/{identifier}/updates/{item['update_id']}", headers=auth)
    assert review.status_code == 200
    assert not review.json()["actions"] and not review.json()["required"]
    applied = client.post(
        f"/api/v1/crew/{identifier}/updates/{item['update_id']}",
        headers=auth,
        json={"scope": "persistent", "grants": [], "actions": []},
    )
    assert applied.status_code == 200, applied.text
    prompts = []

    async def work(provider, model, messages, system=None, credential_id=None):
        prompts.append(str(messages))
        return json.dumps(
            {
                "state": "wait_for_next_review",
                "summary": "- Choose one useful task.\n- Spend five focused minutes on it.",
                "actions": [],
                "notification": None,
                "question": None,
            }
        )

    runtime.router.chat = work
    runtime.recipes = True
    requested = client.post(f"/api/v1/crew/{identifier}/run-now", headers=auth)
    assert requested.status_code == 200 and requested.json()["pending"]
    assert client.portal.call(dispatch, runtime, identifier)
    with runtime.factory() as session:
        task = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == identifier))
    result = wait(client, auth, task)
    assert result["status"] == "done", [
        (s.get("status"), s.get("error"), s.get("output"), s.get("question"))
        for s in result["steps"]
    ]
    assert result["result"].startswith("- Choose one useful task.")
    assert len(prompts) == 2 and all("two short bullet points" in p for p in prompts)
    coordinator.complete.assert_not_called()

    # A separate later edit can be one-time, without changing the saved behaviour.
    async def temporary(*args, **kwargs):
        return json.dumps(
            {
                "kind": "update",
                "update": {
                    "instructions": "For this run give exactly one gentle question, no list.",
                    "capabilities": [],
                    "operations": [],
                },
            }
        )

    runtime.router.chat = temporary
    followup = client.post(
        f"/api/v1/crew/{identifier}/asks",
        headers=auth,
        json={"question": "Just next time, ask me one gentle question instead."},
    ).json()
    one = client.post(
        f"/api/v1/crew/{identifier}/updates/{followup['update_id']}",
        headers=auth,
        json={"scope": "run", "grants": [], "actions": []},
    )
    assert one.status_code == 200, one.text
    instructions = client.get(f"/api/v1/crew/{identifier}/instructions", headers=auth).json()
    assert "two short bullet points" in instructions["instructions"]
    assert instructions["next_run"]["changes"]["responsibilities"].startswith("For this run")
    coordinator.complete.assert_not_called()
