"""In-room scope/access/schedule updates. Isolated databases and fake consent only."""

from uuid import uuid4

from sqlalchemy import select

from mavo.crew_composition import dispatch, effective_permissions
from mavo.crew_updates import suggest
from mavo.database import ActionRequest, CrewInstance, TaskRun, WorkspaceSetting
from tests.test_agent_instructions import setup
from tests.test_tasks import wait

INSTRUCTIONS = (
    "Plan tomorrow from mail, tasks and calendar, then create conflict-free calendar blocks."
)
SUGGESTION = {
    "instructions": INSTRUCTIONS,
    "capabilities": ["google:calendar:read", "google:calendar:write"],
    "operations": ["calendar.create"],
    "schedule_time": "21:20",
}


def proposal(desk, data=None):
    with desk.runtime.factory() as session:
        identifier = suggest(
            session,
            session.get(CrewInstance, desk.crew_id),
            data or SUGGESTION,
            "Add it to my calendar and run every day at 9:20 PM",
        )
        session.commit()
        return identifier


def access(desk, monkeypatch, capabilities=None):
    monkeypatch.setattr(
        desk.runtime.planner.google,
        "status",
        lambda: {
            "capabilities": capabilities
            if capabilities is not None
            else ["calendar:read", "calendar:write"]
        },
    )


def save(desk, identifier, scope="persistent", **extra):
    rule = {
        "enabled": True,
        "mode": "unrestricted",
        "folders": [],
        "domains": [],
        "apps": [],
        "recipients": [],
    }
    return desk.client.post(
        f"/api/v1/crew/{desk.crew_id}/updates/{identifier}",
        headers=desk.auth,
        json={
            "scope": scope,
            "grants": ["google:calendar:read", "google:calendar:write"],
            "actions": [{"operation": "calendar.create", "crew_id": desk.crew_id, "rule": rule}],
            **extra,
        },
    )


def test_compound_chat_request_is_a_durable_review_not_a_partial_schedule_save(
    client, auth, monkeypatch
):
    import json

    desk = setup(client, auth, monkeypatch)

    async def classify(*args, **kwargs):
        return json.dumps({"kind": "update", "update": SUGGESTION})

    desk.runtime.router.chat = classify
    response = client.post(
        f"/api/v1/crew/{desk.crew_id}/asks",
        headers=auth,
        json={"question": "Add my plan to the calendar and always run at 9:20 PM"},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["kind"] == "update" and result["update_id"]
    assert (
        client.get(f"/api/v1/crew/{desk.crew_id}/asks", headers=auth).json()[-1]["update_id"]
        == result["update_id"]
    )
    with desk.runtime.factory() as session:
        crew = session.get(CrewInstance, desk.crew_id)
        assert crew.responsibilities != INSTRUCTIONS and crew.schedule_time is None
        assert crew.permissions == ["model:invoke"]


def test_a_change_the_agent_cannot_write_itself_goes_to_mavo_core(client, auth, monkeypatch):
    """ "Run at 8:20 PM" ended in "I could not validate that update": a time, a model or a new
    trigger is not something an agent's own update can hold, so Mavo Core makes the change."""
    import json

    desk = setup(client, auth, monkeypatch)

    async def classify(*args, **kwargs):
        return json.dumps({"kind": "update", "update": {"schedule_time": "20:20"}})

    desk.runtime.router.chat = classify
    asked = "Not at 5:30, run at 8:20 PM and plan the next day"
    result = client.post(
        f"/api/v1/crew/{desk.crew_id}/asks", headers=auth, json={"question": asked}
    ).json()
    assert result["kind"] == "core" and result["prompt"] == asked
    with desk.runtime.factory() as session:
        assert session.get(CrewInstance, desk.crew_id).schedule_time is None  # nothing changed


def test_review_requires_google_consent_exact_grants_and_explicit_action_policy(
    client, auth, monkeypatch
):
    desk = setup(client, auth, monkeypatch)
    identifier = proposal(desk)
    access(desk, monkeypatch, ["calendar:read"])
    assert save(desk, identifier).status_code == 409
    access(desk, monkeypatch)
    assert save(desk, identifier, grants=[]).status_code == 409
    assert (
        save(
            desk,
            identifier,
            grants=["google:calendar:read", "google:calendar:write", "google:gmail:send"],
        ).status_code
        == 422
    )
    assert save(desk, identifier, actions=[]).status_code == 409
    with desk.runtime.factory() as session:
        assert session.get(CrewInstance, desk.crew_id).config_version == 0


def test_every_time_updates_real_schedule_roles_permissions_and_durable_execution(
    client, auth, monkeypatch
):
    desk = setup(client, auth, monkeypatch)
    access(desk, monkeypatch)
    identifier = proposal(desk)
    result = save(desk, identifier)
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "applied"
    assert save(desk, identifier).json()["status"] == "applied"
    scheduled = []
    monkeypatch.setattr(desk.runtime.task_runner, "schedule", scheduled.append)
    with desk.runtime.factory() as session:
        crew = session.get(CrewInstance, desk.crew_id)
        assert crew.responsibilities == INSTRUCTIONS
        assert (crew.trigger_type, crew.schedule_time, crew.review_interval_minutes) == (
            "interval",
            "21:20",
            1440,
        )
        assert crew.next_run_at is not None
        active = [a for a in crew.agents if a.status == "active"]
        assert len(active) == 2
        assert "google:calendar:write" not in effective_permissions(session, active[0])
        assert "google:calendar:write" in effective_permissions(session, active[1])
        assert "recipe" not in crew.configuration_plan
        assert crew.configuration_plan["draft"]["schedule_time"] == "21:20"
        assert not session.scalar(select(ActionRequest.id))  # Saving never executes a test write.
    assert client.portal.call(dispatch, desk.runtime, desk.crew_id)
    assert len(scheduled) == 1
    with desk.runtime.factory() as session:
        run = session.get(TaskRun, scheduled[0])
        assert len(run.plan["steps"]) == 2
        assert run.plan["steps"][1]["uses"] == [run.plan["steps"][0]["id"]]


def test_once_preserves_recurring_prompt_and_schedule_and_binds_override(client, auth, monkeypatch):
    desk = setup(client, auth, monkeypatch)
    access(desk, monkeypatch)
    assert save(desk, proposal(desk)).status_code == 200
    identifier = proposal(
        desk,
        {
            **SUGGESTION,
            "instructions": "Prepare a shorter plan for this run only.",
            "schedule_time": "10:00",
        },
    )
    result = save(desk, identifier, "run")
    assert result.status_code == 200, result.text
    with desk.runtime.factory() as session:
        crew = session.get(CrewInstance, desk.crew_id)
        assert crew.responsibilities == INSTRUCTIONS and crew.schedule_time == "21:20"
    state = client.get(f"/api/v1/crew/{desk.crew_id}/instructions", headers=auth).json()
    assert (
        state["next_run"]["changes"]["responsibilities"]
        == "Prepare a shorter plan for this run only."
    )


def test_interval_update_clears_old_daily_clock_without_duplicate_run(client, auth, monkeypatch):
    desk = setup(client, auth, monkeypatch)
    access(desk, monkeypatch)
    assert save(desk, proposal(desk)).status_code == 200
    identifier = proposal(desk, {**SUGGESTION, "schedule_time": None, "every_minutes": 10})
    result = save(desk, identifier)
    assert result.status_code == 200, result.text
    with desk.runtime.factory() as session:
        crew = session.get(CrewInstance, desk.crew_id)
        assert crew.schedule_time is None and crew.review_interval_minutes == 10
        assert crew.configuration_plan["draft"]["schedule_time"] is None
        assert not crew.daily_triggers
        assert not session.scalar(select(TaskRun.id))


def test_expired_consent_and_superseded_proposals_are_not_applied(client, auth, monkeypatch):
    desk = setup(client, auth, monkeypatch)
    access(desk, monkeypatch)
    first = proposal(desk)
    latest = proposal(desk)
    assert save(desk, first).status_code == 409
    monkeypatch.setattr(
        desk.runtime.planner.google,
        "status",
        lambda: {"capabilities": ["calendar:read", "calendar:write"], "expired": True},
    )
    assert save(desk, latest).status_code == 409
    with desk.runtime.factory() as session:
        assert session.get(CrewInstance, desk.crew_id).config_version == 0


def test_stale_unknown_and_cross_crew_requests_cannot_expand_access(client, auth, monkeypatch):
    desk = setup(client, auth, monkeypatch)
    access(desk, monkeypatch)
    identifier = proposal(desk)
    assert client.get(f"/api/v1/crew/{desk.crew_id}/updates/{identifier}").status_code == 401
    assert client.get(f"/api/v1/crew/missing/updates/{identifier}", headers=auth).status_code == 404
    assert (
        client.get(f"/api/v1/crew/{desk.crew_id}/updates/{uuid4()}", headers=auth).status_code
        == 404
    )
    assert (
        save(
            desk,
            identifier,
            actions=[
                {
                    "operation": "calendar.create",
                    "crew_id": "someone-else",
                    "rule": {"enabled": True, "mode": "unrestricted"},
                }
            ],
        ).status_code
        == 422
    )
    with desk.runtime.factory() as session:
        crew = session.get(CrewInstance, desk.crew_id)
        crew.config_version += 1
        session.commit()
    assert save(desk, identifier).status_code == 409
    with desk.runtime.factory() as session:
        assert (
            session.get(WorkspaceSetting, "crew-update:" + identifier).value["status"] == "proposed"
        )


def test_two_real_worker_steps_finish_with_fake_models_and_no_external_writes(
    client, auth, monkeypatch
):
    import json

    desk = setup(client, auth, monkeypatch)
    access(desk, monkeypatch)
    identifier = proposal(
        desk,
        {
            "instructions": "Plan from this example: gym 07:00, lunch 13:00; review the plan.",
            "capabilities": [],
            "operations": [],
        },
    )
    response = save(desk, identifier, grants=[], actions=[])
    assert response.status_code == 200, response.text
    calls = []

    async def model(*args, **kwargs):
        calls.append(1)
        return json.dumps(
            {
                "state": "wait_for_next_review",
                "summary": "Example plan checked: gym at 07:00 and lunch at 13:00. "
                "No external changes were requested or made.",
                "next_step": "Wait",
                "notification": None,
                "question": None,
                "actions": [],
            }
        )

    desk.runtime.router.chat = model
    desk.runtime.recipes = True
    assert client.portal.call(dispatch, desk.runtime, desk.crew_id)
    with desk.runtime.factory() as session:
        run_id = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == desk.crew_id))
    result = wait(client, auth, run_id)
    assert result["status"] == "done", result
    assert len(calls) == 2
    with desk.runtime.factory() as session:
        assert not session.scalar(select(ActionRequest.id))


def test_unconfirmed_update_survives_chat_expiry_and_is_removed_with_crew(
    client, auth, monkeypatch
):
    from datetime import timedelta

    from mavo.chat_retention import expire_chats
    from mavo.database import utcnow

    desk = setup(client, auth, monkeypatch)
    identifier = proposal(desk)
    old = (utcnow() - timedelta(days=2)).isoformat()
    with desk.runtime.factory() as session:
        session.add(
            WorkspaceSetting(
                key="asks:" + desk.crew_id,
                value={
                    "items": [
                        {
                            "id": "pending-update",
                            "kind": "update",
                            "update_id": identifier,
                            "at": old,
                            "pending": False,
                        }
                    ]
                },
            )
        )
        session.commit()
    with desk.runtime.factory() as session:
        expire_chats(session)
        session.commit()
        assert session.get(WorkspaceSetting, "asks:" + desk.crew_id).value["items"]
    response = client.delete(f"/api/v1/crew/{desk.crew_id}", headers=auth)
    assert response.status_code == 204, response.text
    with desk.runtime.factory() as session:
        assert session.get(WorkspaceSetting, "crew-update:" + identifier) is None


def test_a_change_to_what_the_agent_does_is_redesigned_by_mavo_core(client, auth, monkeypatch):
    """ "Also send my name and résumé when a mail asks for them" changes what the agent does:
    the model sends it to Mavo Core, which redesigns the agent whole, never patched in place."""
    import json

    desk = setup(client, auth, monkeypatch)

    async def classify(*args, **kwargs):
        return json.dumps({"kind": "core"})

    desk.runtime.router.chat = classify
    asked = "Also if a mail asks for my name and resume, send them with a reply"
    result = client.post(
        f"/api/v1/crew/{desk.crew_id}/asks", headers=auth, json={"question": asked}
    ).json()
    assert result["kind"] == "core" and result["prompt"] == asked


def test_an_update_the_team_cannot_hold_goes_to_mavo_core_not_an_error(client, auth, monkeypatch):
    """A send given to a team whose last member only reviews failed with a raw validation
    error in the chat. Mavo Core redesigns it instead, and nothing is half saved."""
    import json

    import mavo.crew_updates as crew_updates

    desk = setup(client, auth, monkeypatch)

    async def classify(*args, **kwargs):
        return json.dumps({"kind": "update", "update": SUGGESTION})

    def cannot_hold(*args, **kwargs):
        raise ValueError("Agent 'delivery_reviewer' both produces changes and reviews")

    desk.runtime.router.chat = classify
    monkeypatch.setattr(crew_updates, "suggest", cannot_hold)
    with desk.runtime.factory() as session:
        before = session.get(CrewInstance, desk.crew_id).responsibilities
    asked = "Also send my resume when someone asks for it"
    response = client.post(
        f"/api/v1/crew/{desk.crew_id}/asks", headers=auth, json={"question": asked}
    )
    assert response.status_code == 200, response.text
    assert response.json()["kind"] == "core" and response.json()["prompt"] == asked
    assert "validation" not in response.text
    with desk.runtime.factory() as session:
        assert session.get(CrewInstance, desk.crew_id).responsibilities == before
