"""Account writes in persistent assignments; all Google/model traffic is simulated."""

import json
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from mavo.crew_composition import dispatch, set_composition
from mavo.database import ActionRequest, CrewInstance, TaskRun, utcnow
from mavo.google_actions import ActionPolicyError
from mavo.task_plan import TaskPlan, TaskStep
from tests.test_actions import action_env  # noqa: F401
from tests.test_crew_v2 import composition, seed, spec
from tests.test_tasks import wait


@pytest.mark.parametrize(
    "operation",
    ["calendar.create", "calendar.update", "tasks.create", "tasks.update", "gmail.send"],
)
def test_persistent_account_actions_and_instructions_survive_plan_reloads(operation):
    data = {
        "id": "writer",
        "kind": "crew",
        "crew_id": "saved-crew",
        "title": "Writer",
        "instructions": "Perform the authorized account operation.",
        "actions": [operation],
    }
    plan = TaskPlan(title="Account job", deliver="Verified changes", steps=[data])
    for _ in range(4):
        plan = TaskPlan.model_validate_json(plan.model_dump_json())
        assert plan.steps[0].actions == [operation]
        assert plan.steps[0].instructions == data["instructions"]


@pytest.mark.parametrize("kind,crew_id", [("agent", None), ("helper", None), ("crew", None)])
def test_temporary_or_unassigned_workers_do_not_gain_account_write_tools(kind, crew_id):
    step = TaskStep.model_validate(
        {
            "id": "writer",
            "kind": kind,
            "crew_id": crew_id,
            "title": "Writer",
            "instructions": "Prepare a calendar entry.",
            "actions": ["calendar.create"],
        }
    )
    assert step.actions == []
    # It writes out what to add; Mavo's own step adds it, through the usual review.
    assert "never say it was done" in step.instructions
    assert step.params.get("hand_on") == ["calendar.create"]


@pytest.mark.parametrize("review", ["pass", "fix", "revoke"])
def test_calendar_assignment_uses_saved_access_and_review_without_a_followup(
    action_env, monkeypatch, review
):
    client, auth, engine, state = action_env
    runtime = client.app.state.crew_runtime
    runtime.google_pool.read = AsyncMock(return_value={"items": []})
    start = (utcnow() + timedelta(days=2)).replace(minute=0, second=0, microsecond=0)
    event = {
        "summary": "Focus session",
        "start": start.isoformat(),
        "end": (start + timedelta(hours=1)).isoformat(),
    }
    reviews = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        # This is the contradictory instruction the old TaskStep normalizer injected,
        # not a restriction chosen by the user or by provider consent.
        text = (system or "") + json.dumps(messages)
        assert "ready to copy" not in text
        assert "You cannot add to or change the person's accounts" not in text
        if "REVIEW OUTCOME" in (system or ""):
            assert state["writes"] == []  # never execute before the review passes
            reviews.append(review)
            if review == "revoke":
                with runtime.factory() as session:
                    crew = session.get(CrewInstance, crew_id)
                    crew.permissions = ["model:invoke"]
                    session.commit()
            return json.dumps(
                {
                    "state": "wait_for_next_review",
                    "summary": "Split the block." if review == "fix" else "Checked proposal.",
                    "review_verdict": "fix" if review == "fix" else "pass",
                }
            )
        assert '"calendar.create"' in (system or "")
        return json.dumps(
            {
                "state": "wait_for_next_review",
                "summary": "One calendar block proposed for review.",
                "actions": [{"operation": "calendar.create", "arguments": event}],
            }
        )

    monkeypatch.setattr(runtime.router, "chat", chat)
    with runtime.factory() as session:
        crew = seed(session)
        crew.template_id = "schedule"
        crew.permissions = ["model:invoke", "google:calendar:write"]
        set_composition(
            session,
            crew,
            composition(
                spec("writer", capabilities=["google:calendar:write"], actions=["calendar.create"]),
                spec("review", depends_on=["writer"], reviews="writer"),
            ),
        )
        runtime.actions.rules.inherit_requested(session, crew, ["calendar.create"])
        crew_id = crew.id
        session.commit()
    assert client.portal.call(dispatch, runtime, crew_id)
    with runtime.factory() as session:
        run_id = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == crew_id))
    run = wait(client, auth, run_id)
    assert reviews, run
    with runtime.factory() as session:
        actions = session.scalars(
            select(ActionRequest).where(ActionRequest.operation == "calendar.create")
        ).all()
        if review == "pass":
            assert run["status"] == "done", run
            assert len(actions) == len(state["writes"]) == 1, (
                run["result"],
                [(a.status, a.error) for a in actions],
            )
            assert actions[0].status == "completed"
            assert actions[0].approved_by == "review"
            assert "Done: Create event" in run["result"]
            # After the assignment ends it cannot be replayed, including by an old reviewer.
            with pytest.raises(ActionPolicyError, match="no longer active"):
                client.portal.call(engine.maybe_execute, actions[0].id)
            assert len(state["writes"]) == 1
        else:
            assert state["writes"] == [], run
            assert all(a.status != "completed" for a in actions)
            assert run["status"] != "done", run
            if review == "fix":
                assert len(reviews) == 2  # one bounded revision, not an endless review loop
                assert run["status"] == "failed" and "Review did not pass" in run["error"]
                assert "Not saved" in run["result"]
