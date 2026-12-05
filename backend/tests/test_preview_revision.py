"""Real setup-preview/runtime path with scripted models and fake Google HTTP only."""

import json
from collections import Counter
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from mavo.database import ActionRequest, CrewInstance, utcnow
from mavo.schemas import CoordinatorDecision, CrewDraft
from tests.test_actions import action_env  # noqa: F401
from tests.test_review_gate import worker
from tests.test_tasks import setup


def test_revision_retires_only_unexecuted_effects_in_its_own_assignment(client, auth):
    runtime = setup(client, auth)
    worker(runtime)
    since = utcnow()
    expected = {}
    with runtime.factory() as session:
        for n, status in enumerate(
            ["pending", "previewed", "completed", "executing", "unknown", "rejected"]
        ):
            row = ActionRequest(
                crew_id="closer-worker",
                account_subject="local",
                operation="calendar.create",
                arguments={},
                fingerprint=f"revision-{n}",
                status=status,
                result={"applied": status == "completed"},
            )
            session.add(row)
            session.flush()
            expected[row.id] = "rejected" if status in {"pending", "previewed"} else status
        for n, values in enumerate(
            [
                {"operation": "calendar.create", "created_at": since - timedelta(days=1)},
                {"operation": "browser.read"},
                {"operation": "helper.ask"},
                {"operation": "calendar.create", "crew_id": None},
            ]
        ):
            row = ActionRequest(
                **{
                    "crew_id": "closer-worker",
                    "account_subject": "local",
                    "arguments": {},
                    "fingerprint": f"unrelated-{n}",
                    "status": "previewed",
                    **values,
                }
            )
            session.add(row)
            session.flush()
            expected[row.id] = "previewed"
        session.commit()
    runtime.task_runner.discard(
        "closer-worker", since, "Its reviewer requested a corrected proposal."
    )
    runtime.task_runner.discard(
        "closer-worker", since, "Its reviewer requested a corrected proposal."
    )
    # Idempotent retirement; historical receipts remain inspectable, never deleted/replayed.
    with runtime.factory() as session:
        for identifier, status in expected.items():
            row = session.get(ActionRequest, identifier)
            assert row.status == status
            if status == "completed":
                assert row.result == {"applied": True}


@pytest.mark.parametrize("planning", ["legacy", "adaptive"])
def test_first_run_repairs_twelve_preview_actions_without_showing_superseded_ones(
    action_env, monkeypatch, planning
):
    client, auth, engine, state = action_env
    runtime = client.app.state.crew_runtime
    runtime.google_pool.read = AsyncMock(return_value={"items": []})
    route = client.post(
        "/api/v1/routes",
        headers=auth,
        json={
            "name": "Fixture",
            "provider": "ollama",
            "model": "fixture",
        },
    ).json()
    draft = CrewDraft.model_validate(
        {
            "template_id": "schedule",
            "name": "Daily Balance Planner",
            "responsibilities": "At 11:50, plan meals, breaks and work; "
            "save calendar blocks and tasks.",
            "trigger_type": "interval",
            "schedule_time": "11:50",
            "review_interval_minutes": 1440,
            "route_id": route["id"],
            "composition": {
                "agents": [
                    {
                        "key": "planner",
                        "planning_mode": "legacy",
                        "name": "Planner",
                        "role": "Plan the day",
                        "instructions": "Propose six calendar blocks and six tasks; "
                        "correct the full set after review.",
                        "capabilities": [
                            "google:calendar:read",
                            "google:calendar:write",
                            "google:tasks:write",
                        ],
                        "actions": ["calendar.create", "tasks.create"],
                        "completion_criteria": "A complete daily plan without duplicate items.",
                    },
                    {
                        "key": "critic",
                        "planning_mode": "legacy",
                        "name": "Critic",
                        "role": "Check the plan",
                        "instructions": "Check the complete active proposal set before execution.",
                        "depends_on": ["planner"],
                        "reviews": "planner",
                        "capabilities": ["model:invoke"],
                        "completion_criteria": "Pass the corrected plan or give exact corrections.",
                    },
                ]
            },
        }
    )
    with runtime.factory() as session:
        crew = runtime.planner.apply_plan(
            session, CoordinatorDecision(reply="Review", crew_proposal=draft), None
        )
        crew_id = crew.id
        session.commit()
        base_version = crew.config_version
    turns, active_counts = Counter(), []
    day = (utcnow() + timedelta(days=3)).replace(hour=8, minute=0, second=0, microsecond=0)

    async def chat(provider, model, messages, system=None, credential_id=None):
        assert not state["writes"]
        if "REVIEW OUTCOME" in (system or ""):
            turns["critic"] += 1
            with runtime.factory() as session:
                active = session.scalars(
                    select(ActionRequest).where(
                        ActionRequest.status == "previewed",
                        ActionRequest.operation.in_(["calendar.create", "tasks.create"]),
                    )
                ).all()
                retired = session.scalars(
                    select(ActionRequest.id).where(
                        ActionRequest.status == "rejected",
                    )
                ).all()
                active_counts.append(len(active))
                if turns["critic"] == 2:
                    assert len(retired) == 12
                    assert len(active) == 12  # old bug: 24 validated previews, not 12
                    assert all("original" not in a.arguments.get("description", "") for a in active)
            checkpoint = {
                "state": "wait_for_next_review",
                "summary": "Move each block 15 minutes later and shorten it to 30 minutes."
                if turns["critic"] == 1
                else "The revised set is complete and has no duplicates.",
                "review_verdict": "fix" if turns["critic"] == 1 else "pass",
            }
            if planning == "adaptive":
                checkpoint["strategy"] = {
                    "reason": "Review the proposed plan",
                    "steps": [{"id": "report", "title": "Check the changes", "tool": "report"}],
                }
            return json.dumps(checkpoint)
        turns["planner"] += 1
        revised = turns["planner"] > 1
        actions = []
        for n in range(6):
            start = day + timedelta(minutes=90 * n + (15 if revised else 0))
            actions.append(
                {
                    "operation": "calendar.create",
                    "arguments": {
                        "summary": f"Daily block {n}",
                        "start": start.isoformat(),
                        "end": (start + timedelta(minutes=30 if revised else 45)).isoformat(),
                        "description": "corrected" if revised else "original",
                    },
                }
            )
            # Half the tasks are unchanged in the corrected set: they still need a fresh
            # proposal after replacement, not a poisoned idempotency receipt.
            actions.append(
                {
                    "operation": "tasks.create",
                    "arguments": {
                        "title": f"Preparation task {n}",
                        "notes": "Keep this task"
                        if n % 2
                        else "corrected"
                        if revised
                        else "original",
                    },
                }
            )
        checkpoint = {
            "state": "wait_for_next_review",
            "summary": "Six calendar blocks and six tasks proposed; nothing applied.",
            "actions": actions,
        }
        if planning == "adaptive":
            checkpoint["strategy"] = {
                "reason": "Prepare the remaining daily plan",
                "steps": [
                    {
                        "id": f"a{n}",
                        "title": a["operation"],
                        "tool": a["operation"],
                        "depends_on": [f"a{n - 1}"] if n else [],
                    }
                    for n, a in enumerate(actions)
                ],
            }
            for n, action in enumerate(actions):
                action["plan_step"] = f"a{n}"
        return json.dumps(checkpoint)

    monkeypatch.setattr(runtime.router, "chat", chat)
    response = client.post(
        f"/api/v1/crew/{crew_id}/access",
        headers=auth,
        json={
            "capabilities": ["calendar:read", "calendar:write", "tasks:write"],
            **({"planning_mode": "adaptive"} if planning == "adaptive" else {}),
            "actions": {
                op: {"enabled": True, "mode": "unrestricted"}
                for op in ["calendar.create", "tasks.create"]
            },
        },
    )
    assert response.status_code == 200, response.text
    saved = response.json()
    if planning == "adaptive":
        assert all(
            a["planning_mode"] == "adaptive"
            for a in saved["configuration_plan"]["composition"]["agents"]
        )
    record = saved["configuration_plan"]["first_run"]
    assert record["status"] == "passed", record
    assert record["previewed_action_count"] == len(record["proposed_actions"]) == 12
    assert turns == {"planner": 2, "critic": 2} and active_counts == [12, 12]
    assert not state["writes"] and not saved["is_running"]
    assert saved["schedule_time"] == "11:50"
    with runtime.factory() as session:
        assert session.get(CrewInstance, crew_id) is not None
        if planning == "adaptive":
            assert session.get(CrewInstance, crew_id).config_version == base_version + 1
        # Private setup adapters and their rejected previews are cleaned up, not user data.
        assert session.query(ActionRequest).count() == 0
