"""A run started by one new email is about that email only, and a team whose reader looked
things up in the agent loop does not break its next teammate."""

import asyncio
from types import SimpleNamespace

from mavo.action_loop import ActionLoop


def test_a_teammate_is_told_the_email_that_started_the_run_and_only_that():
    loop = SimpleNamespace(
        plan=SimpleNamespace(
            trigger_context={
                "events": [
                    {"id": "1a2780ad", "subject": "Interview on Friday", "sender": "hr@x.com"}
                ]
            }
        ),
        runner=None,
    )

    async def no_bodies(*_):
        return {}

    import mavo.three_stage as three_stage

    real, three_stage.bodies_of = three_stage.bodies_of, no_bodies
    try:
        said = asyncio.run(ActionLoop.what_woke_it(loop, "gmail_message", "w"))
    finally:
        three_stage.bodies_of = real
    assert "WHAT STARTED THIS RUN: 1 new email" in said
    assert "Interview on Friday" in said and "handle it and nothing else" in said
    assert "Do not search" in said
    loop.plan.trigger_context = {"resource": "user_request", "events": []}
    assert asyncio.run(ActionLoop.what_woke_it(loop, "gmail_message", "w")) == ""


def test_what_a_loop_teammate_read_is_kept_by_app_and_shared_without_breaking():
    """The reader's searches were kept as a flat list; the next teammate's briefing expected
    them by app and failed every run with "'list' object has no attribute 'items'"."""
    changed = {}
    loop = SimpleNamespace(
        facts={},
        run_id="r",
        step=SimpleNamespace(id="scout"),
        runner=SimpleNamespace(change=lambda run, step, **kw: changed.update(kw)),
    )
    ActionLoop.remember(
        loop, "gmail", {"items": [{"id": "m1", "sender": "hr@x.com", "subject": "Interview"}]}
    )
    ActionLoop.remember(loop, "calendar", {"items": [{"id": "e1", "start": "10:00"}]})
    assert changed["facts"] == {
        "gmail": [{"id": "m1", "sender": "hr@x.com", "subject": "Interview"}],
        "calendar": [{"id": "e1", "start": "10:00"}],
    }


def test_an_older_run_saved_as_a_list_does_not_break_the_next_teammate(client):
    from mavo.database import CrewInstance, TaskRun

    runtime = client.app.state.crew_runtime
    runner = runtime.task_runner
    with runner.factory() as session:
        crew = session.query(CrewInstance).first()
        run = TaskRun(
            crew_id=crew.id if crew else None,
            title="t",
            plan={},
            steps=[
                {"id": "scout", "facts": [{"id": "m1", "sender": "hr@x.com"}]},
                {"id": "older", "facts": {"gmail": [{"id": "m2", "sender": "a@b.com"}]}},
            ],
        )
        session.add(run)
        session.commit()
        run_id = run.id
    said = runner.run_knowledge(run_id, {"gmail"})
    assert "a@b.com" in said  # the grouped one is shared; the old list is skipped, no crash
