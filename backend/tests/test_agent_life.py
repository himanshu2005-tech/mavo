"""Agents work like people: they know when and where they are, keep a routine from their own
runs, and remember why they changed course. The model decides; code only records."""

from datetime import datetime, timedelta

from mavo.agent_life import learn_from_run, memory_of, memory_prompt, situation
from mavo.database import CrewAgent, CrewInstance, TaskRun, WorkspaceSetting, utcnow


def agent(session, **extra):
    crew = CrewInstance(
        name="Evening Brief",
        template_id="research",
        responsibilities="Summarise my inbox each evening.",
        provider="ollama",
        model="m",
        status="active",
        trigger_type="interval",
        schedule_time="21:00",
        permissions=["model:invoke"],
        configuration_plan={},
        **extra,
    )
    session.add(crew)
    session.flush()
    member = CrewAgent(crew_id=crew.id, key="reader", name="Reader", role="Reader")
    session.add(member)
    session.flush()
    return crew, member


def run_of(crew, member, steps, *, status="done", outcome="completed", events=()):
    return TaskRun(
        crew_id=crew.id,
        title="Run",
        request="x",
        status=status,
        finished_at=utcnow(),
        plan={"steps": [{"id": "s", "agent_id": member.id}]},
        steps=[
            {
                "id": "s",
                "adaptive": {
                    "mode": "agent",
                    "outcome": outcome,
                    "steps": [
                        {"id": str(n), "title": t, "tool": tool, "status": "done"}
                        for n, (t, tool) in enumerate(steps)
                    ],
                    "events": list(events),
                },
            }
        ],
    )


READ = [("Read new mail", "observe"), ("Write the brief", "report")]


def test_it_knows_the_day_time_schedule_and_place_only_when_allowed(client):
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        at = datetime.now().astimezone().replace(hour=21, minute=5)
        crew, _ = agent(session, last_run_at=at)  # this run's own start
        three_hours_ago = utcnow() - timedelta(hours=3)
        session.add(
            TaskRun(
                crew_id=crew.id,
                title="Run",
                request="x",
                status="done",
                plan={"steps": []},
                steps=[],
                finished_at=three_hours_ago,
            )
        )
        session.add(
            WorkspaceSetting(
                key="weather-location",
                value={
                    "name": "Pune",
                    "region": "Maharashtra",
                    "country": "India",
                    "latitude": 18.52,
                    "longitude": 73.85,
                    "source": "manual",
                },
            )
        )
        session.commit()
        said = situation(session, crew, at)
        assert f"{at:%A, %d %B %Y}" in said and "21:05 (night)" in said
        assert "every day at 21:00" in said
        assert "3 hours ago" in situation(session, crew)  # its last finished run
        assert "Pune" not in said  # no location or weather access: no place
        session.add(
            WorkspaceSetting(
                key="default-resource-access", value={"weather": False, "location": True}
            )
        )
        session.commit()
        said = situation(session, crew, at)
        assert "Pune, Maharashtra, India" in said
        assert "18.52" not in said  # never coordinates


def test_a_finished_run_becomes_its_routine_and_repeats_count(client):
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew, member = agent(session)
        for _ in range(2):
            run = run_of(crew, member, READ)
            session.add(run)
            session.flush()
            learn_from_run(session, run)
        session.flush()
        routine, lessons = memory_of(session, run.id, "s")
        assert [s["title"] for s in routine["steps"]] == ["Read new mail", "Write the brief"]
        assert routine["runs"] == 2 and lessons == []
        text = memory_prompt(routine, lessons)
        assert "YOUR ROUTINE" in text and "last 2 successful runs" in text


def test_changing_course_is_a_lesson_and_a_failed_run_sets_no_routine(client):
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew, member = agent(session)
        first = run_of(crew, member, READ)
        session.add(first)
        session.flush()
        learn_from_run(session, first)
        failed = run_of(
            crew,
            member,
            [("Read new mail", "observe")],
            status="failed",
            outcome="blocked",
            events=[
                {"kind": "replan", "revision": 1, "reason": "Plan the brief"},
                {"kind": "replan", "revision": 2, "reason": "Gmail was down; used the sample"},
            ],
        )
        session.add(failed)
        session.flush()
        learn_from_run(session, failed)
        routine, lessons = memory_of(session, failed.id, "s")
        assert len(routine["steps"]) == 2  # unchanged by a failure
        assert len(lessons) == 1 and "Gmail was down" in lessons[0]


def test_a_changed_job_tells_it_to_recheck_its_routine(client):
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew, member = agent(session)
        run = run_of(crew, member, READ)
        session.add(run)
        session.flush()
        learn_from_run(session, run)
        crew.responsibilities = "Summarise my inbox and my calendar each evening."
        session.flush()
        routine, _ = memory_of(session, run.id, "s")
        assert "changed your job" in memory_prompt(routine, [])


OTHER = [
    ("Read new mail", "observe"),
    ("Check the calendar", "calendar.read"),
    ("Write the brief", "report"),
]


def learn(session, crew, member, steps, **kw):
    run = run_of(crew, member, steps, **kw)
    session.add(run)
    session.flush()
    learn_from_run(session, run)
    session.flush()
    return memory_of(session, run.id, "s")


def titles(routine):
    return [s["title"] for s in routine["steps"]]


def test_one_odd_day_never_rewrites_the_routine_but_a_way_that_works_twice_does(client):
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew, member = agent(session)
        learn(session, crew, member, READ)
        routine, _ = learn(session, crew, member, OTHER)
        assert titles(routine) == ["Read new mail", "Write the brief"]  # one odd day
        routine, _ = learn(session, crew, member, OTHER)
        assert titles(routine) == ["Read new mail", "Check the calendar", "Write the brief"]
        assert routine["runs"] == 2 and routine["replaced"] == ["Read new mail", "Write the brief"]


def test_after_its_routine_failed_a_way_that_works_is_taken_at_once(client):
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew, member = agent(session)
        learn(session, crew, member, READ)
        routine, _ = learn(session, crew, member, READ, status="failed", outcome="blocked")
        assert routine["failed_last"] and "FAILED" in memory_prompt(routine, [])
        routine, _ = learn(session, crew, member, OTHER)
        assert titles(routine)[1] == "Check the calendar" and not routine.get("failed_last")


def test_it_knows_what_a_normal_run_looks_like_but_not_what_it_said(client):
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew, member = agent(session)
        worker = CrewInstance(
            name="_w",
            template_id="research",
            responsibilities="x",
            provider="ollama",
            model="m",
            status="active",
            hidden=True,
            permissions=[],
            configuration_plan={},
            observation={
                "source_receipts": {
                    "snapshots": {"feeds:bbc-tech": {"items": [{"title": "Secret headline"}] * 7}}
                }
            },
        )
        session.add(worker)
        session.flush()
        member.worker_id = worker.id
        session.flush()
        run = run_of(crew, member, READ)
        run.steps[0]["output"] = "## Tech\n- one\n- two\n## India\n- three"
        session.add(run)
        session.flush()
        learn_from_run(session, run)
        routine, _ = memory_of(session, run.id, "s")
        shape = routine["shapes"][-1]
        assert shape["sources"] == {"feeds:bbc-tech": 7}
        assert shape["sections"] == 2 and shape["items"] == 3
        text = memory_prompt(routine, [])
        assert "A NORMAL RUN" in text and "feeds:bbc-tech ~7" in text
        assert "Secret headline" not in str(crew.configuration_plan)


def test_an_agent_that_acts_learns_its_routine_from_a_test_that_only_previewed(client):
    """Live, an interview scheduler's passing test left it no routine: its actions were shown,
    not made, and only "completed" counted."""
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew, member = agent(session)
        routine, _ = learn(session, crew, member, OTHER, outcome="previewed")
        assert titles(routine)[1] == "Check the calendar"


def test_its_own_failure_is_a_lesson_but_an_outside_one_is_not(client):
    """No test needed to learn: a run that failed tells the next one what went wrong. The AI
    service or Google being down is not its mistake."""
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew, member = agent(session)
        run = run_of(crew, member, READ, status="failed", outcome="blocked")
        run.error = "It booked a time already taken on the calendar"
        session.add(run)
        session.flush()
        learn_from_run(session, run)
        _, lessons = memory_of(session, run.id, "s")
        assert any("already taken" in x for x in lessons)
        outside = run_of(crew, member, READ, status="failed", outcome="blocked")
        outside.error = "AIRouter could not complete the request (503)"
        outside.steps[0]["outside"] = True
        session.add(outside)
        session.flush()
        learn_from_run(session, outside)
        _, lessons = memory_of(session, outside.id, "s")
        assert not any("503" in x for x in lessons)


def test_a_change_the_person_turned_down_is_a_lesson_for_next_time(client):
    from types import SimpleNamespace

    from mavo.agent_life import turned_down

    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew, member = agent(session)
        worker = CrewInstance(
            name="_w2",
            template_id="research",
            responsibilities="x",
            provider="ollama",
            model="m",
            status="active",
            hidden=True,
            permissions=[],
            configuration_plan={},
        )
        session.add(worker)
        session.flush()
        member.worker_id = worker.id
        session.flush()
        row = SimpleNamespace(
            crew_id=worker.id,
            operation="gmail.send",
            target_summary="Email to ravi@example.com: 'Moving our call'",
        )
        turned_down(session, row)
        turned_down(session, row)  # said once
        lessons = crew.configuration_plan["lessons"]["reader"]
        assert len(lessons) == 1 and "turned down" in lessons[0] and "ravi@" in lessons[0]
        assert "turned down" in memory_prompt(None, lessons)
