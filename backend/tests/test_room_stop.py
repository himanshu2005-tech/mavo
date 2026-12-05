from mavo.database import CrewInstance, TaskRun, utcnow


def test_stop_run_releases_parent_without_repeating_request_or_stopping_schedule(client, auth):
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew = CrewInstance(
            id="stop-fixture",
            name="Planner",
            responsibilities="Plan the day using authorized information.",
            template_id="schedule",
            status="active",
            is_running=True,
            runtime_state="working",
            model="fixture",
            provider="ollama",
            permissions=[],
            trigger_type="interval",
            review_interval_minutes=30,
            observation={
                "direct_requests": [
                    {"id": "stop-me", "text": "This task"},
                    {"id": "later", "text": "Another task"},
                ]
            },
        )
        session.add(crew)
        session.flush()
        run = TaskRun(
            id="stop-this-run",
            crew_id=crew.id,
            crew_generation=crew.runtime_generation,
            title="Current work",
            status="running",
            plan={
                "steps": [
                    {
                        "id": "step",
                        "kind": "helper",
                        "title": "Current work",
                        "instructions": "Fixture",
                    }
                ],
                "final": "step",
                "trigger_context": {"user_request": {"id": "stop-me"}},
            },
            steps=[{"id": "step", "status": "running"}],
            lease_until=utcnow(),
            lease_token="old-lease",
        )
        session.add(run)
        session.commit()
    assert client.post("/api/v1/tasks/stop-this-run/stop", headers=auth).status_code == 200
    with runtime.factory() as session:
        crew = session.get(CrewInstance, "stop-fixture")
        run = session.get(TaskRun, "stop-this-run")
        assert crew.is_running and crew.runtime_state == "waiting"
        assert crew.next_run_at is not None
        assert [r["id"] for r in crew.observation["direct_requests"]] == ["later"]
        assert run.status == "stopped" and run.lease_token is None
    assert client.post("/api/v1/tasks/stop-this-run/stop", headers=auth).status_code == 409
