"""A browser reader's reviewer consumes evidence, not a second browsing assignment."""

import json

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from mavo.crew_composition import dispatch, set_composition
from mavo.crew_workers import WorkCheckpoint, parse_checkpoint, scope_checkpoint_schema
from mavo.database import TaskRun
from mavo.model_router import WORKER_SCHEMA
from tests.test_actions import action_env  # noqa: F401
from tests.test_crew_v2 import composition, seed, spec
from tests.test_tasks import wait


@pytest.mark.parametrize(
    "field,value",
    [
        ("actions", [{"operation": "browser.read", "arguments": {}}]),
        ("actions", [{"operation": "invented_browser", "arguments": {}}]),
        ("lookups", [{"source": "route", "query": "Placements"}]),
        ("weather_requests", [{"here": True}]),
    ],
)
def test_review_cannot_turn_research_requests_into_a_pass(field, value):
    raw = json.dumps(
        {"state": "continue", "summary": "VERDICT: pass", "review_verdict": "pass", field: value}
    )
    with pytest.raises((ValueError, ValidationError)):
        parse_checkpoint(raw, {}, review_only=True)
    repaired = parse_checkpoint(raw, {}, repaired=True, review_only=True)
    assert repaired.review_verdict == "fix"
    assert not repaired.actions and not repaired.lookups and not repaired.weather_requests
    assert repaired.notification is None


def test_schema_only_advertises_granted_operations_and_prunes_unused_tool_definitions():
    reader = scope_checkpoint_schema(WorkCheckpoint.model_json_schema(), {"browser.read"})
    assert reader["$defs"]["PlannedAction"]["properties"]["operation"]["enum"] == ["browser.read"]
    reviewer = scope_checkpoint_schema(WorkCheckpoint.model_json_schema(), set(), review_only=True)
    assert (
        not {"actions", "lookups", "weather_requests", "notification", "strategy"}
        & reviewer["properties"].keys()
    )
    assert "PlannedAction" not in reviewer["$defs"]
    assert "Lookup" not in reviewer["$defs"]
    # A fresh schema has not inherited another role's restrictions.
    assert (
        "browser.open"
        in WorkCheckpoint.model_json_schema()["$defs"]["PlannedAction"]["properties"]["operation"][
            "enum"
        ]
    )


def test_portal_report_survives_a_reviewers_mistaken_browser_request(action_env, monkeypatch):
    client, auth, engine, _ = action_env
    runtime = client.app.state.crew_runtime
    tools, calls = [], {"scout": 0, "review": 0}
    for operation in ("browser.open", "browser.read"):
        response = client.put(
            "/api/v1/action-policies",
            headers=auth,
            json={
                "operation": operation,
                "rule": {"enabled": True, "mode": "unrestricted"},
            },
        )
        assert response.status_code == 200

    async def browser(operation, args, rule, owner, scope_guard=None, **kwargs):
        tools.append(operation)
        return {
            "url": "https://example.com/jobs",
            "title": "Jobs",
            "view": "AI Intern at Example — Open For Applications; apply by 30 November",
        }

    async def chat(provider, model, messages, system=None, credential_id=None):
        if "REVIEW OUTCOME" in system:
            calls["review"] += 1
            schema = WORKER_SCHEMA.get()
            assert "actions" not in schema["properties"]
            assert "lookups" not in schema["properties"]
            assert "OPEN DATA (free public services" not in system
            if calls["review"] == 1:
                return json.dumps(
                    {
                        "state": "continue",
                        "summary": "Read again",
                        "actions": [{"operation": "browser.read", "arguments": {}}],
                    }
                )
            return json.dumps(
                {
                    "state": "wait_for_next_review",
                    "summary": "The supplied row supports this report.",
                    "review_verdict": "pass",
                }
            )
        calls["scout"] += 1
        if calls["scout"] == 1:
            return json.dumps(
                {
                    "state": "continue",
                    "summary": "Read the source",
                    "actions": [
                        {
                            "operation": "browser.open",
                            "arguments": {"url": "https://example.com/jobs"},
                        }
                    ],
                }
            )
        return json.dumps(
            {
                "state": "wait_for_next_review",
                "summary": "AI Intern at Example is open; apply by 30 November. Current page only.",
            }
        )

    monkeypatch.setattr(engine.desktop, "browser", browser)
    monkeypatch.setattr(runtime.router, "chat", chat)
    with runtime.factory() as session:
        crew = seed(session)
        crew.permissions = [
            *crew.permissions,
            "notifications:show",
            "action:browser.open",
            "action:browser.read",
        ]
        set_composition(
            session,
            crew,
            composition(
                spec("scout", actions=["browser.open", "browser.read"], planning_mode="adaptive"),
                spec("review", depends_on=["scout"], reviews="scout", planning_mode="adaptive"),
            ),
        )
        runtime.actions.rules.inherit_requested(session, crew, ["browser.open", "browser.read"])
        crew_id = crew.id
        session.commit()
    client.portal.call(dispatch, runtime, crew_id)
    with runtime.factory() as session:
        run_id = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == crew_id))
    result = wait(client, auth, run_id)
    assert result["status"] == "done", json.dumps(
        {
            "error": result.get("error"),
            "result": result.get("result"),
            "steps": [
                {k: s.get(k) for k in ("id", "status", "error", "result")}
                for s in result.get("steps", [])
            ],
            "calls": calls,
        }
    )
    assert "AI Intern" in result["result"]
    assert calls == {"scout": 2, "review": 2}
    assert tools == ["browser.open", "browser.read"]  # no reviewer lookup or replay
