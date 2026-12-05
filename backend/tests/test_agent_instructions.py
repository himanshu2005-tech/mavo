"""Agent-room prompt edits: temporary workspaces and fake providers only."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from sqlalchemy import select

from mavo.configuration import apply_pending, claim_overrides
from mavo.crew_composition import dispatch, set_composition
from mavo.database import ConfigurationEdit, CrewInstance, CrewRun, ModelRoute, TaskRun
from tests.test_crew_v2 import composition, spec
from tests.test_desk import Desk


def setup(client, auth, monkeypatch):
    desk = Desk(client, auth, monkeypatch, [])
    with desk.runtime.factory() as session:
        crew = session.get(CrewInstance, desk.crew_id)
        crew.trigger_type = "interval"
        crew.runtime_state = "waiting"
        crew.route_id = session.scalar(select(ModelRoute.id))
        set_composition(session, crew, composition(spec("reader")))
        crew.configuration_plan = {
            **crew.configuration_plan,
            "draft": {"responsibilities": "Old"},
            "recipe": {
                "title": "Old task",
                "deliver": "Old result",
                "final": "old",
                "steps": [
                    {
                        "id": "old",
                        "kind": "helper",
                        "title": "Old",
                        "instructions": "Write the old nudge",
                    }
                ],
            },
            "recipe_at": "2026-11-01T00:00:00Z",
        }
        crew.observation = {
            "desk_memory": {"thread": {"state": "Already handled"}},
            "recipe_failed_at": "2026-11-01T00:00:00Z",
        }
        session.commit()
    return desk


def save(desk, text, scope="persistent", version=0, request_id=None):
    return desk.client.put(
        f"/api/v1/crew/{desk.crew_id}/instructions",
        headers=desk.auth,
        json={
            "instructions": text,
            "scope": scope,
            "version": version,
            "request_id": request_id or str(uuid4()),
        },
    )


def info(desk):
    response = desk.client.get(f"/api/v1/crew/{desk.crew_id}/instructions", headers=desk.auth)
    response.raise_for_status()
    return response.json()


def test_future_edit_updates_role_and_workflow_without_new_grants(client, auth, monkeypatch):
    desk = setup(client, auth, monkeypatch)
    with desk.runtime.factory() as session:
        member_id = session.get(CrewInstance, desk.crew_id).agents[0].id
    response = save(desk, "Summarize important emails on each run. Ask before changing anything.")
    assert response.status_code == 200, response.text
    assert response.json()["edit"]["status"] == "applied"
    with desk.runtime.factory() as session:
        crew = session.get(CrewInstance, desk.crew_id)
        assert crew.responsibilities.startswith("Summarize important")
        assert crew.config_version == 1 and crew.agents[0].id == member_id
        assert crew.agents[0].instructions == crew.responsibilities
        assert (
            "recipe" not in crew.configuration_plan and "recipe_at" not in crew.configuration_plan
        )
        assert crew.configuration_plan["draft"]["responsibilities"] == crew.responsibilities
        assert "recipe_failed_at" not in crew.observation
        assert crew.observation["desk_memory"]["thread"]["state"] == "Already handled"
        assert crew.permissions == ["model:invoke"]
    assert info(desk)["instructions"].startswith("Summarize important")


def test_save_is_idempotent_and_stale_edits_do_not_overwrite(client, auth, monkeypatch):
    desk = setup(client, auth, monkeypatch)
    request_id = str(uuid4())
    first = save(desk, "New instructions", request_id=request_id)
    again = save(desk, "New instructions", request_id=request_id)
    assert first.status_code == again.status_code == 200
    assert first.json()["edit"]["id"] == again.json()["edit"]["id"]
    assert save(desk, "Another value", request_id=request_id).status_code == 409
    assert save(desk, "Stale value").status_code == 409
    assert info(desk)["instructions"] == "New instructions"


def test_concurrent_retry_saves_only_one_instruction_version(client, auth, monkeypatch):
    desk = setup(client, auth, monkeypatch)
    request_id = str(uuid4())
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(save, desk, "Same reviewed prompt", request_id=request_id) for _ in range(2)
        ]
        responses = [future.result(timeout=15) for future in futures]
    assert [r.status_code for r in responses] == [200, 200]
    assert len({r.json()["edit"]["id"] for r in responses}) == 1
    assert info(desk)["version"] == 1


def running(desk):
    with desk.runtime.factory() as session:
        run = CrewRun(
            crew_id=desk.crew_id,
            crew_name="Desk",
            route_name="Fixture",
            provider="ollama",
            model="m",
            prompt="Old instructions",
            status="running",
        )
        session.add(run)
        session.commit()
        return run.id


def test_next_only_edit_never_changes_active_run_or_saved_prompt(client, auth, monkeypatch):
    desk = setup(client, auth, monkeypatch)
    active_id = running(desk)
    old = info(desk)["instructions"]
    response = save(desk, "Only prepare a draft this time", scope="run")
    assert response.status_code == 200, response.text
    assert info(desk)["next_run"]["changes"]["responsibilities"] == "Only prepare a draft this time"
    with desk.runtime.factory() as session:
        crew = session.get(CrewInstance, desk.crew_id)
        edit = session.get(ConfigurationEdit, response.json()["edit"]["id"])
        assert edit.target_id is None and crew.responsibilities == old and crew.config_version == 0
        assert session.get(CrewRun, active_id).prompt == "Old instructions"
        session.get(CrewRun, active_id).status = "completed"
        session.flush()
        next_run = CrewRun(
            crew_id=crew.id,
            crew_name="Desk",
            route_name="Fixture",
            provider="ollama",
            model="m",
            prompt=old,
            status="running",
        )
        session.add(next_run)
        session.flush()
        claim_overrides(session, crew, next_run)
        assert next_run.prompt == "Only prepare a draft this time"
        assert edit.target_id == next_run.id
        session.commit()
    assert info(desk)["instructions"] == old and info(desk)["next_run"] is None


def test_future_save_waits_for_safe_boundary_then_invalidates_recipe(client, auth, monkeypatch):
    desk = setup(client, auth, monkeypatch)
    run_id = running(desk)
    response = save(desk, "Check tomorrow and prepare a calendar plan")
    assert response.status_code == 200 and response.json()["edit"]["status"] == "deferred"
    assert info(desk)["pending"]["changes"]["responsibilities"].startswith("Check tomorrow")
    with desk.runtime.factory() as session:
        run = session.get(CrewRun, run_id)
        run.status = "completed"
        session.flush()
        apply_pending(session, session.get(CrewInstance, desk.crew_id))
        session.commit()
    assert info(desk)["pending"] is None
    assert info(desk)["instructions"].startswith("Check tomorrow")


def test_run_override_bypasses_stale_recipe_and_is_claimed_once(client, auth, monkeypatch):
    desk = setup(client, auth, monkeypatch)
    response = save(desk, "Read the report and compare only these two dates", scope="run")
    assert response.status_code == 200
    scheduled = []
    monkeypatch.setattr(
        desk.runtime.task_runner, "schedule", lambda identifier: scheduled.append(identifier)
    )
    desk.runtime.recipes = True
    assert client.portal.call(dispatch, desk.runtime, desk.crew_id)
    assert len(scheduled) == 1
    with desk.runtime.factory() as session:
        run = session.get(TaskRun, scheduled[0])
        assert run.plan["steps"][0]["kind"] == "crew"
        assert run.plan["steps"][0]["params"]["run_instructions"].startswith("Read the report")
        edit = session.get(ConfigurationEdit, response.json()["edit"]["id"])
        assert edit.target_id == run.id
        crew = session.get(CrewInstance, desk.crew_id)
        assert crew.configuration_plan["recipe"]["title"] == "Old task"
        assert crew.responsibilities != "Read the report and compare only these two dates"


def test_run_now_does_not_require_a_new_mail_event(client, auth, monkeypatch):
    desk = setup(client, auth, monkeypatch)
    with desk.runtime.factory() as session:
        crew = session.get(CrewInstance, desk.crew_id)
        crew.trigger_type = "gmail_message"
        session.commit()
    assert save(desk, "Summarize now even if no new mail arrived", scope="run").status_code == 200
    response = client.post(f"/api/v1/crew/{desk.crew_id}/run-now", headers=auth)
    assert response.status_code == 200 and response.json()["pending"]

    async def no_event(*args):
        raise AssertionError("An explicit Run now must not wait for a new resource event")

    scheduled = []
    monkeypatch.setattr(desk.runtime, "prepare_event", no_event)
    monkeypatch.setattr(
        desk.runtime.task_runner, "schedule", lambda identifier: scheduled.append(identifier)
    )
    assert client.portal.call(dispatch, desk.runtime, desk.crew_id)
    assert len(scheduled) == 1
    with desk.runtime.factory() as session:
        assert "manual_run_request" not in session.get(CrewInstance, desk.crew_id).observation


def test_editor_rejects_permission_fields_unknown_crew_and_blank_prompts(client, auth, monkeypatch):
    desk = setup(client, auth, monkeypatch)
    assert client.get(f"/api/v1/crew/{desk.crew_id}/instructions").status_code == 401
    assert client.get("/api/v1/crew/missing/instructions", headers=auth).status_code == 404
    assert save(desk, "   ").status_code == 422
    assert (
        client.put(
            f"/api/v1/crew/{desk.crew_id}/instructions",
            headers=auth,
            json={
                "instructions": "Read mail",
                "scope": "persistent",
                "version": 0,
                "request_id": "safe",
                "permissions": ["google:gmail:body"],
            },
        ).status_code
        == 422
    )


def test_new_instruction_save_replaces_only_unclaimed_temporary_prompt(client, auth, monkeypatch):
    desk = setup(client, auth, monkeypatch)
    first = save(desk, "Only draft for this run", scope="run").json()
    second = save(desk, "Compare two dates next time", scope="run").json()
    assert first["edit"]["id"] != second["edit"]["id"]
    assert info(desk)["next_run"]["id"] == second["edit"]["id"]
    with desk.runtime.factory() as session:
        assert session.get(ConfigurationEdit, first["edit"]["id"]).status == "superseded"
    assert save(desk, "New permanent task").status_code == 200
    assert info(desk)["next_run"] is None


def test_latest_future_save_wins_at_safe_boundary(client, auth, monkeypatch):
    desk = setup(client, auth, monkeypatch)
    run_id = running(desk)
    first = save(desk, "First future task").json()
    second = save(desk, "Revised future task").json()
    assert info(desk)["pending"]["id"] == second["edit"]["id"]
    with desk.runtime.factory() as session:
        assert session.get(ConfigurationEdit, first["edit"]["id"]).status == "superseded"
        session.get(CrewRun, run_id).status = "completed"
        session.flush()
        apply_pending(session, session.get(CrewInstance, desk.crew_id))
        session.commit()
    assert info(desk)["instructions"] == "Revised future task"


def test_stale_recipe_compilation_cannot_restore_an_old_prompt(client, auth, monkeypatch):
    from mavo.recipes import ensure_recipe
    from mavo.task_plan import TaskPlan

    desk = setup(client, auth, monkeypatch)
    with desk.runtime.factory() as session:
        crew = session.get(CrewInstance, desk.crew_id)
        recipe = crew.configuration_plan["recipe"]
        crew.configuration_plan = {**crew.configuration_plan, "recipe_tested": True}
        crew.configuration_plan = {
            k: v for k, v in crew.configuration_plan.items() if k != "recipe"
        }
        crew.observation = {}
        session.commit()

    async def compile_old(*args):
        with desk.runtime.factory() as session:
            crew = session.get(CrewInstance, desk.crew_id)
            crew.responsibilities = "A completely different task"
            crew.config_version += 1
            session.commit()
        return TaskPlan.model_validate(recipe)

    monkeypatch.setattr("mavo.recipes.compile_recipe", compile_old)
    assert not client.portal.call(ensure_recipe, desk.runtime, desk.crew_id)
    with desk.runtime.factory() as session:
        crew = session.get(CrewInstance, desk.crew_id)
        assert crew.responsibilities == "A completely different task"
        assert "recipe" not in crew.configuration_plan
