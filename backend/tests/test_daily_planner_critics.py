"""Idea -> validated design -> reader/writer/critic -> verified simulated writes."""

import json
import runpy
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from mavo.coordinator_contract import PlannerContext, coordinator_prompt, parse_decision
from mavo.crew_composition import AgentSpec, dispatch, set_composition
from mavo.database import ActionRequest, CrewInstance, TaskRun, utcnow
from mavo.task_plan import TaskPlan
from tests.test_actions import action_env  # noqa: F401
from tests.test_crew_v2 import composition, seed, spec
from tests.test_publisher_gateway import payload, serving
from tests.test_tasks import wait


def design(*, malformed=False):
    agents = [
        spec("reader", capabilities=["google:gmail:read", "google:calendar:read"]),
        spec(
            "planner",
            capabilities=["google:calendar:write", "google:tasks:write"],
            actions=["calendar.create", "tasks.create"],
            depends_on=["reader"],
            reviews="reader" if malformed else None,
        ),
    ]
    if not malformed:
        agents.append(spec("critic", depends_on=["planner"], reviews="planner"))
    return {
        "reply": "Review this daily planning team and its access.",
        "crew_proposal": {
            "name": "Daily Rhythm Planner",
            "template_id": "schedule",
            "responsibilities": "At 11 AM, read mail, calendar and tasks, prioritize health, "
            "plan the remaining day and save appropriate calendar blocks and tasks.",
            "trigger_type": "interval",
            "schedule_time": "11:00",
            "review_interval_minutes": 1440,
            "composition": {"agents": agents},
        },
    }


@pytest.mark.parametrize(
    "operation", ["calendar.create", "tasks.create", "gmail.send", "terminal.run"]
)
def test_a_producer_cannot_be_misconfigured_as_its_inputs_critic(operation):
    with pytest.raises(ValidationError, match="separate read-only critic AFTER"):
        AgentSpec.model_validate(
            spec("planner", depends_on=["reader"], reviews="reader", actions=[operation])
        )
    # Even a latent write grant is not appropriate for a review-only role.
    with pytest.raises(ValidationError, match="both produces changes"):
        AgentSpec.model_validate(
            spec(
                "critic",
                depends_on=["planner"],
                reviews="planner",
                capabilities=["google:tasks:write"],
            )
        )


def test_core_repairs_the_actual_wrong_review_edge_before_returning_a_draft(tmp_path):
    with pytest.raises(ValidationError, match="remove its reviews"):
        parse_decision(json.dumps(design(malformed=True)))
    client, calls = serving(tmp_path, [json.dumps(design(malformed=True)), json.dumps(design())])
    request = payload()
    request["messages"] = [
        {
            "role": "user",
            "content": "Every day at 11 AM, check my emails, "
            "calendar and interests, plan my day with health first, "
            "and save it to Calendar and Tasks.",
        }
    ]
    with client:
        response = client.post(
            "/v1/core/turn", headers={"Authorization": "Bearer account-a"}, json=request
        )
    assert response.status_code == 200, response.text
    assert len(calls) == 2  # deterministic schema repair; no extra live inference
    agents = response.json()["decision"]["crew_proposal"]["composition"]["agents"]
    assert [(a["key"], a["reviews"]) for a in agents] == [
        ("reader", None),
        ("planner", None),
        ("critic", "planner"),
    ]
    prompt = coordinator_prompt(PlannerContext(local_time="2026-11-18T11:00:00+05:30"))
    assert "REVIEWS IS NOT A HANDOFF" in prompt and "Never backdate" in prompt


def test_legacy_design_repair_is_versioned_and_preserves_grants_ids_schedule_and_budget(action_env):
    client, auth, engine, state = action_env
    runtime = client.app.state.crew_runtime
    repair = runpy.run_path(str(Path(__file__).parents[2] / "scripts/repair-review-design.py"))[
        "corrected"
    ]
    old = design(malformed=True)["crew_proposal"]["composition"]
    old["limits"] = {"max_agents": 2, "model_calls": 10}
    before = json.dumps(old, sort_keys=True)
    team, fixed = repair(old)
    assert json.dumps(old, sort_keys=True) == before  # no in-place mutation of the saved design
    assert fixed == ["planner"] and team["limits"]["model_calls"] == 10
    assert team["agents"][-1]["capabilities"] == ["model:invoke"]
    with runtime.factory() as session:
        crew = seed(session)
        crew.schedule_time = "11:00"
        crew.review_interval_minutes = 1440
        crew.permissions = [*crew.permissions, "google:calendar:write", "google:tasks:write"]
        safe = json.loads(json.dumps(old))
        safe["agents"][1]["reviews"] = None
        set_composition(session, crew, safe)
        identities = {a.key: a.id for a in crew.agents}
        writer = next(a for a in crew.agents if a.key == "planner")
        writer.definition = {**writer.definition, "reviews": "reader"}
        # Store the malformed legacy design without going through new-design validation.
        crew.configuration_plan = {"composition": old}
        crew_id, grants = crew.id, list(crew.permissions)
        session.commit()
    response = client.post(
        "/api/v1/configuration/proposals",
        headers=auth,
        json={
            "crew_id": crew_id,
            "scope": "persistent",
            "changes": {"composition": team},
        },
    )
    assert response.status_code == 200, response.text
    applied = client.post(f"/api/v1/configuration/{response.json()['id']}/apply", headers=auth)
    assert applied.status_code == 200 and applied.json()["status"] == "applied", applied.text
    with runtime.factory() as session:
        saved = session.get(CrewInstance, crew_id)
        assert saved.config_version == 1 and saved.permissions == grants
        assert saved.schedule_time == "11:00" and saved.review_interval_minutes == 1440
        assert saved.configuration_plan["composition"]["agents"][1]["reviews"] is None
        assert all(
            next(a.id for a in saved.agents if a.key == key) == identifier
            for key, identifier in identities.items()
        )
    assert state["writes"] == []


def test_a_resumed_malformed_review_role_cannot_invoke_the_model_or_tools(action_env, monkeypatch):
    client, auth, engine, state = action_env
    runtime = client.app.state.crew_runtime
    model = AsyncMock(side_effect=AssertionError("Invalid review must not invoke a model"))
    monkeypatch.setattr(runtime.router, "chat", model)
    with runtime.factory() as session:
        crew = seed(session)
        set_composition(
            session, crew, composition(spec("reader"), spec("planner", actions=["calendar.create"]))
        )
        member = next(a for a in crew.agents if a.key == "planner")
        member.definition = {**member.definition, "reviews": "reader", "depends_on": ["reader"]}
        crew_id, member_id = crew.id, member.id
        session.commit()
    plan = TaskPlan(
        title="Legacy run",
        deliver="Save plan",
        steps=[
            {
                "id": "planner",
                "kind": "crew",
                "crew_id": crew_id,
                "agent_id": member_id,
                "title": "Planner",
                "instructions": "Save the plan",
                "actions": ["calendar.create"],
                "params": {"review_target": "reader"},
            }
        ],
    )
    with pytest.raises(ValidationError, match="separate read-only critic AFTER"):
        client.portal.call(runtime.task_runner._perform, "legacy-run", plan, plan.steps[0], {})
    model.assert_not_called()
    assert state["writes"] == []


@pytest.mark.parametrize("outcome", ["pass", "repair", "reject"])
def test_daily_plan_is_built_then_reviewed_and_only_passed_changes_are_written(
    action_env, monkeypatch, outcome
):
    client, auth, engine, state = action_env
    runtime = client.app.state.crew_runtime
    runtime.google_pool.read = AsyncMock(return_value={"items": []})
    start = (utcnow() + timedelta(days=2)).replace(hour=12, minute=30, second=0, microsecond=0)
    counts = Counter()
    proposals = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        text = json.dumps(messages)
        if "You are the PRESENTER" in (system or ""):
            # The report the person reads is written last, from what the agents did: after the
            # reviewed plan was written (or refused), never in place of the planner or critic.
            counts["presenter"] = counts.get("presenter", 0) + 1
            assert counts["critic"] >= 1 and "WHAT THE AGENTS FOUND" in text
            return messages[-1]["content"].split("WHAT THE AGENTS FOUND:\n", 1)[-1]
        if "REVIEW OUTCOME" in (system or ""):
            counts["critic"] += 1
            assert state["writes"] == []
            assert "PRE-EXECUTION review" in text
            assert "Plan meals in free time" in text
            assert "APPLICATION ACTION RECORDS" in text
            assert "Lunch break" in text and "Prepare tomorrow's lunch" in text
            fix = outcome == "reject" or (outcome == "repair" and counts["critic"] == 1)
            return json.dumps(
                {
                    "state": "wait_for_next_review",
                    "summary": "CORRECTION_MARKER: use a 30-minute lunch block."
                    if fix
                    else "Plan checked.",
                    "review_verdict": "fix" if fix else "pass",
                }
            )
        if "Role: Gather" in (system or ""):
            counts["reader"] += 1
            # Long enough to reproduce the former combined 3900-character truncation.
            return json.dumps(
                {
                    "state": "wait_for_next_review",
                    "summary": "Calendar commitments remain fixed. "
                    + "Source context. " * 300
                    + "SOURCE_TAIL_MARKER: lunch gap starts at 12:30, health first.",
                }
            )
        counts["planner"] += 1
        assert "SOURCE_TAIL_MARKER" in text  # full bounded handoff reached the writer
        if counts["planner"] > 1:
            assert "CORRECTION_MARKER" in text  # correction survived after the long handoff
        minutes = 30 if counts["planner"] > 1 else 45
        actions = [
            {
                "operation": "calendar.create",
                "arguments": {
                    "summary": "Lunch break",
                    "start": start.isoformat(),
                    "end": (start + timedelta(minutes=minutes)).isoformat(),
                },
            },
            {"operation": "tasks.create", "arguments": {"title": "Prepare tomorrow's lunch"}},
        ]
        proposals.append(actions)
        return json.dumps(
            {
                "state": "wait_for_next_review",
                "summary": "Plan meals in free time; preserve commitments and make "
                "one preparation task. "
                "Changes are proposed, not executed yet. " + "Plan explanation. " * 390,
                "actions": actions,
            }
        )

    monkeypatch.setattr(runtime.router, "chat", chat)
    with runtime.factory() as session:
        crew = seed(session)
        crew.name, crew.template_id = "Daily Rhythm Planner", "schedule"
        crew.responsibilities = "Plan the remaining day with health first; preserve commitments."
        crew.schedule_time, crew.review_interval_minutes = "11:00", 1440
        crew.permissions = ["model:invoke", "google:calendar:write", "google:tasks:write"]
        set_composition(
            session,
            crew,
            composition(
                {
                    **spec("reader"),
                    "role": "Gather",
                    "instructions": "Gather the daily constraints.",
                },
                {
                    **spec(
                        "planner",
                        depends_on=["reader"],
                        actions=["calendar.create", "tasks.create"],
                    ),
                    "instructions": "Build and save the day plan using the reader's constraints.",
                },
                spec("critic", depends_on=["planner"], reviews="planner"),
            ),
        )
        runtime.actions.rules.inherit_requested(session, crew, ["calendar.create", "tasks.create"])
        crew_id = crew.id
        session.commit()
    assert client.portal.call(dispatch, runtime, crew_id)
    with runtime.factory() as session:
        run_id = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == crew_id))
    run = wait(client, auth, run_id)
    assert counts["reader"] == 1, run
    assert counts["planner"] == counts["critic"] == (1 if outcome == "pass" else 2), run
    with runtime.factory() as session:
        saved = session.get(CrewInstance, crew_id)
        assert saved.schedule_time == "11:00" and saved.review_interval_minutes == 1440
        actions = session.scalars(select(ActionRequest)).all()
        completed = [a for a in actions if a.status == "completed"]
        if outcome == "reject":
            assert run["status"] == "failed" and "Review did not pass" in run["error"]
            assert not completed and not state["writes"]
            assert "Not saved" in run["result"] and saved.checkpoint is None
            assert next(s for s in run["steps"] if s["id"] == "critic")["status"] == "failed"
        else:
            assert run["status"] == "done", run
            assert len(completed) == len(state["writes"]) == 2
            assert {a.operation for a in completed} == {"calendar.create", "tasks.create"}
            assert all(a.approved_by == "review" for a in completed)
            event = next(a for a in completed if a.operation == "calendar.create")
            expected = proposals[-1][0]["arguments"]
            assert event.arguments["summary"] == expected["summary"]
            for field in ("start", "end"):
                assert datetime.fromisoformat(event.arguments[field]) == datetime.fromisoformat(
                    expected[field]
                )
            if outcome == "repair":
                assert len([a for a in actions if a.status == "rejected"]) == 2
