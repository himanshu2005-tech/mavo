"""Adaptive strategies: real persistence, fake models/providers, no account or credit use."""

import copy
import json

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from mavo.adaptive import MAX_DECISIONS, AdaptiveState, Decision, Finish, Strategy, direct_plan
from mavo.database import CrewInstance, GoogleAccount, TaskRun
from tests.test_actions import action_env  # noqa: F401 - shared pytest fixture
from tests.test_desk import Desk, at, mail
from tests.test_desk_cases import done, scripted


def strategy(*tools, reason="Inspect the task"):
    return Strategy(
        reason=reason,
        steps=[
            {"id": f"s{i}", "title": tool, "tool": tool, "depends_on": [f"s{i - 1}"] if i else []}
            for i, tool in enumerate(tools)
        ],
    )


def test_completed_page_read_allows_bounded_focused_rereads_without_advancing_dependencies():
    state = AdaptiveState()
    state.revise(strategy("browser.read", "browser.click"), {"browser.read", "browser.click"})
    call = Decision(tool="browser.read", args={})
    step, key = state.begin(call, readonly=True)
    state.result(call, step, key, "done")
    focused = Decision(tool="browser.read", args={"find": "Open jobs"})
    for _ in range(3):
        selected, _ = state.begin(focused, readonly=True)
        assert selected is None
    assert state.value["steps"][1]["status"] == "waiting"
    with pytest.raises(ValueError, match="Repeated identical reads"):
        state.begin(focused, readonly=True)


@pytest.mark.parametrize(
    "steps",
    [
        [{"id": "a", "title": "A", "tool": "gmail.search", "depends_on": ["missing"]}],
        [
            {"id": "a", "title": "A", "tool": "gmail.search", "depends_on": ["b"]},
            {"id": "b", "title": "B", "tool": "gmail.get", "depends_on": ["a"]},
        ],
    ],
)
def test_graph_rejects_missing_dependencies_and_cycles(steps):
    with pytest.raises(ValidationError):
        Strategy(reason="Plan", steps=steps)


def test_model_cannot_grant_permissions_or_mark_its_own_steps_completed():
    state = AdaptiveState()
    with pytest.raises(ValueError, match="unavailable"):
        state.revise(strategy("terminal.run"), {"gmail.search"})
    with pytest.raises(ValidationError):
        Decision.model_validate({"tool": "done", "args": {}, "grant_permissions": ["all"]})
    with pytest.raises(ValidationError):
        Strategy.model_validate(
            {
                "reason": "Read",
                "steps": [{"id": "a", "title": "A", "tool": "gmail.search", "status": "done"}],
            }
        )


def test_outcomes_satisfy_dependencies_not_the_models_claims():
    state = AdaptiveState()
    state.revise(strategy("gmail.search", "gmail.get"), {"gmail.search", "gmail.get"})
    with pytest.raises(ValueError, match="ready"):
        state.begin(Decision(tool="gmail.get"))
    call = Decision(tool="gmail.search")
    selected, key = state.begin(call, readonly=True)
    state.result(call, selected, key, "refused")
    with pytest.raises(ValueError, match="unfinished"):
        state.finish({"summary": "All done"}, has_evidence=True)
    selected, key = state.begin(call, readonly=True)
    state.result(call, selected, key, "done")
    assert state.select(Decision(tool="gmail.get"))["id"] == "s1"


def test_read_retry_revision_and_decision_bounds_survive_restart():
    state = AdaptiveState()
    for _ in range(3):
        state.begin(Decision(tool="gmail.search", args={"query": "same"}), readonly=True)
    restored = AdaptiveState(json.loads(json.dumps(state.value)))
    with pytest.raises(ValueError, match="identical reads"):
        restored.begin(Decision(tool="gmail.search", args={"query": "same"}), readonly=True)
    for _ in range(6):
        restored.revise(strategy("gmail.search"), {"gmail.search"})
    # Replanning with nothing done in between is a loop; replanning between work never is.
    with pytest.raises(ValueError, match="Keep the current plan"):
        restored.revise(strategy("gmail.search"), {"gmail.search"})
    restored.value["decisions"] = MAX_DECISIONS
    with pytest.raises(ValueError, match="decision ceiling"):
        restored.count()


def test_pending_writes_and_unsupported_absence_cannot_be_complete():
    state = AdaptiveState()
    state.value["writes"] = {"receipt": "waiting"}
    with pytest.raises(ValueError, match="approval"):
        state.finish({"summary": "Everything sent"}, has_evidence=True)
    with pytest.raises(ValueError, match="read evidence"):
        AdaptiveState().finish({"summary": "No tickets", "status": "no_match"}, has_evidence=False)
    with pytest.raises(ValidationError):
        Finish(summary="")


def test_request_plan_does_not_change_saved_routine_or_force_unnecessary_reads():
    base = {"title": "Morning", "steps": [{"id": "mail", "kind": "read", "source": "gmail"}]}
    original = copy.deepcopy(base)
    plan = direct_plan(base, {"id": "r", "text": "Find an old ticket"})
    assert base == original
    assert (
        len(plan.steps) == 1
        and plan.steps[0].automation == "agent.desk"
        and plan.steps[0].uses == []
    )


def seed_reads(desk, monkeypatch):
    caps = ["gmail:read", "gmail:body", "calendar:read"]
    with desk.runtime.factory() as session:
        session.add(
            GoogleAccount(
                id="google", subject="fixture", email="fixture@example.test", name="Fixture"
            )
        )
        crew = session.get(CrewInstance, desk.crew_id)
        crew.permissions = [*crew.permissions, *[f"google:{c}" for c in caps]]
        session.commit()
    monkeypatch.setattr(
        desk.runtime.google_pool.auth, "status", lambda: {"signed_in": True, "capabilities": caps}
    )


def test_long_saved_responsibility_cannot_hide_the_current_request(client, auth, monkeypatch):
    desk = Desk(client, auth, monkeypatch, [], sources=())
    with desk.runtime.factory() as session:
        session.get(CrewInstance, desk.crew_id).responsibilities = "Saved routine. " * 400
        session.commit()
    desk.run(
        lambda _: {"tool": "ask_you", "args": {"question": "Which ticket?"}},
        direct="Find the specific ticket from yesterday",
        adaptive=True,
    )
    assert (
        "FOR THIS RUN ONLY, THE PERSON REQUESTED: Find the specific ticket from yesterday"
        in desk.prompts[0]
    )


def latest(desk):
    with desk.runtime.factory() as session:
        run = session.scalars(
            select(TaskRun)
            .where(TaskRun.crew_id == desk.crew_id)
            .order_by(TaskRun.created_at.desc())
        ).first()
        return run.status, copy.deepcopy(run.steps), run.id


def test_adapts_failed_search_reads_ticket_and_returns_one_answer(client, auth, monkeypatch):
    from tests.test_google_lookups import message

    desk = Desk(client, auth, monkeypatch, [], sources=())
    seed_reads(desk, monkeypatch)
    queries = []

    async def get(service, path, params=None, capability="read"):
        if path.endswith("/messages"):
            queries.append(params["q"])
            return {"messages": [{"id": "m1"}]} if params["q"] == "ticket" else {}
        return message()

    monkeypatch.setattr(desk.runtime.google_pool, "get", get)
    result = desk.run(
        scripted(
            {
                "tool": "gmail.search",
                "args": {"query": "exact-sender"},
                "strategy": strategy("gmail.search", "gmail.get").model_dump(),
            },
            {
                "tool": "gmail.search",
                "args": {"query": "ticket"},
                "strategy": strategy(
                    "gmail.search", "gmail.get", reason="No exact match; broaden the search"
                ).model_dump(),
            },
            {"tool": "gmail.get", "args": {"message_id": "m1", "include_body": True}},
            done("Found the ticket: departure at 18:00. No changes made."),
        ),
        direct="Find my ticket",
        adaptive=True,
    )
    assert "departure at 18:00" in result and queries == ["exact-sender", "ticket"]
    status, steps, _ = latest(desk)
    state = steps[-1]["adaptive"]
    assert status == "done" and state["revision"] == 2 and len(desk.prompts) == 4
    assert all(s["status"] == "done" for s in state["steps"])
    assert state["verification"] == "model_reported"


def test_identical_read_loop_stops_without_repeating_network_requests(client, auth, monkeypatch):
    desk = Desk(client, auth, monkeypatch, [], sources=())
    seed_reads(desk, monkeypatch)
    calls = []

    async def get(*args, **kwargs):
        calls.append(args)
        return {}

    monkeypatch.setattr(desk.runtime.google_pool, "get", get)
    result = desk.run(
        lambda _: {"tool": "gmail.search", "args": {"query": "same"}},
        direct="Find ticket",
        adaptive=True,
    )
    assert "invalid response three times" in result and len(calls) == 3
    assert latest(desk)[0] == "failed" and not desk.memory().get("desk_handled")


def test_checked_clock_time_does_not_authorize_another_date(client, auth, monkeypatch):
    desk = Desk(client, auth, monkeypatch, ["calendar.create"])
    desk.mails = [mail(1, "A <a@example.test>", "Meeting", "Meet at 3:30?")]
    result = desk.run(
        scripted(
            {
                "tool": "find_free_times",
                "args": {"offered": [{"start": at(15, 30), "end": at(16)}]},
            },
            {
                "tool": "calendar.create",
                "args": {"summary": "Meeting", "start": at(15, 30, days=8), "end": at(16, days=8)},
            },
            done("Could not book the unchecked date."),
        )
    )
    assert desk.made == [] and "Could not book" in result


def test_cancellation_prevents_another_dispatch(client, auth, monkeypatch):
    desk = Desk(client, auth, monkeypatch, [], sources=())
    original = desk.runtime.task_runner.change

    def change(run_id, *args, **kwargs):
        original(run_id, *args, **kwargs)
        if kwargs.get("adaptive", {}).get("decisions", 0) >= 1:
            with desk.runtime.factory() as session:
                session.get(TaskRun, run_id).status = "stopped"
                session.commit()

    monkeypatch.setattr(desk.runtime.task_runner, "change", change)
    desk.run(
        lambda _: {"tool": "remember", "args": {"note": "Check"}}, direct="Review", adaptive=True
    )
    assert len(desk.prompts) == 1 and latest(desk)[0] == "stopped"


def test_revoked_read_scope_stops_before_another_model_request(client, auth, monkeypatch):
    desk = Desk(client, auth, monkeypatch, [], sources=())
    seed_reads(desk, monkeypatch)

    async def get(*_args, **_kwargs):
        with desk.runtime.factory() as session:
            session.get(CrewInstance, desk.crew_id).permissions = ["model:invoke"]
            session.commit()
        return {}

    monkeypatch.setattr(desk.runtime.google_pool, "get", get)
    desk.run(
        lambda _: {"tool": "gmail.search", "args": {"query": "ticket"}},
        direct="Find ticket",
        adaptive=True,
    )
    assert len(desk.prompts) == 1 and latest(desk)[0] == "needs_you"


def test_completed_write_is_not_duplicated_after_a_crash_before_checkpoint(action_env, monkeypatch):
    from mavo.google_actions import GoogleActions
    from mavo.tasks import TaskRunner

    client, auth, engine, state = action_env
    desk = Desk(client, auth, monkeypatch, ["tasks.create"], sources=())
    with desk.runtime.factory() as session:
        session.get(CrewInstance, desk.crew_id).permissions = ["model:invoke", "google:tasks:write"]
        session.commit()
    granted = client.put(
        "/api/v1/action-policies",
        headers=auth,
        json={
            "operation": "tasks.create",
            "crew_id": desk.crew_id,
            "rule": {"enabled": True, "mode": "unrestricted"},
        },
    )
    assert granted.status_code == 200, granted.text
    monkeypatch.setattr(engine, "propose", GoogleActions.propose.__get__(engine))
    actual = GoogleActions.maybe_execute.__get__(engine)

    async def crash(action_id):
        await actual(action_id)
        raise RuntimeError("Simulated crash after the provider committed")

    monkeypatch.setattr(engine, "maybe_execute", crash)
    create = {"tool": "tasks.create", "args": {"title": "Pack passport"}}
    assert (
        "crash" in desk.run(scripted(create), direct="Create packing task", adaptive=True).lower()
    )
    assert len(state["writes"]) == 1
    # A fresh worker has no in-memory receipts; it recovers the private checkpoint and
    # stable action idempotency key from SQLite. The real Action engine is still used.
    desk.runtime.task_runner = TaskRunner(desk.runtime)
    monkeypatch.setattr(engine, "maybe_execute", actual)
    result = desk.run(
        scripted(create, done("Packing task prepared.")),
        direct="Create packing task",
        adaptive=True,
    )
    assert latest(desk)[0] == "done", result
    assert len(state["writes"]) == 1


def test_approval_wait_stops_without_more_model_calls(client, auth, monkeypatch):
    desk = Desk(client, auth, monkeypatch, ["tasks.create"], sources=())
    desk.waits = True
    result = desk.run(
        scripted({"tool": "tasks.create", "args": {"title": "Pack passport"}}),
        direct="Add packing task",
        adaptive=True,
    )
    assert "approval" in result and len(desk.prompts) == 1
    assert latest(desk)[0] == "needs_you" and len(desk.made) == 1
    state = latest(desk)[1][-1]["adaptive"]
    assert state["outcome"] == "waiting_for_action" and state["receipts"][0]["status"] == "pending"


def test_daily_budget_prevents_dispatch_without_changing_the_saved_limit(client, auth, monkeypatch):
    from mavo.database import utcnow
    from mavo.limits import day_limit

    desk = Desk(client, auth, monkeypatch, [], sources=())
    with desk.runtime.factory() as session:
        owner = session.get(CrewInstance, desk.crew_id)
        owner.budget_day = utcnow().astimezone().date().isoformat()
        owner.daily_calls_used = day_limit(owner)
        previous = owner.daily_call_limit
        session.commit()
    desk.run(lambda _: done("Should not run"), direct="Review", adaptive=True)
    assert desk.prompts == [] and latest(desk)[0] != "done"
    with desk.runtime.factory() as session:
        assert session.get(CrewInstance, desk.crew_id).daily_call_limit == previous


@pytest.mark.parametrize("change", ["disconnect", "replace"])
def test_connection_changes_after_a_read_stop_before_more_model_calls(
    client, auth, monkeypatch, change
):
    desk = Desk(client, auth, monkeypatch, [], sources=())
    seed_reads(desk, monkeypatch)
    original = desk.runtime.task_runner.change
    changed = []

    async def get(*_args, **_kwargs):
        return {}

    def update(run_id, *args, **kwargs):
        original(run_id, *args, **kwargs)
        if kwargs.get("adaptive", {}).get("scopes") and not changed:
            changed.append(True)
            if change == "disconnect":
                monkeypatch.setattr(
                    desk.runtime.google_pool.auth, "status", lambda: {"signed_in": False}
                )
            else:
                with desk.runtime.factory() as session:
                    session.get(GoogleAccount, "google").subject = "different-account"
                    session.commit()

    monkeypatch.setattr(desk.runtime.google_pool, "get", get)
    monkeypatch.setattr(desk.runtime.task_runner, "change", update)
    result = desk.run(
        scripted({"tool": "gmail.search", "args": {"query": "ticket"}}, done("No ticket found")),
        direct="Find ticket",
        adaptive=True,
    )
    assert changed and len(desk.prompts) == 1
    assert latest(desk)[0] == "needs_you", result


def test_refused_action_cannot_be_reported_as_success(client, auth, monkeypatch):
    desk = Desk(client, auth, monkeypatch, ["tasks.create"], sources=())
    result = desk.run(
        scripted({"tool": "tasks.create", "args": {}}, done("Task created")),
        direct="Create a task",
        adaptive=True,
    )
    assert desk.made == [] and latest(desk)[0] == "needs_you"
    assert "Partial outcome" in result
    assert latest(desk)[1][-1]["adaptive"]["outcome"] == "partial"


def test_saved_crew_route_is_used_without_silent_default_fallback(client, auth, monkeypatch):
    from mavo.database import ModelRoute

    desk = Desk(client, auth, monkeypatch, [], sources=())
    with desk.runtime.factory() as session:
        route = ModelRoute(
            id="chosen-route", name="Chosen", provider="ollama", model="chosen-model"
        )
        session.add(route)
        session.get(CrewInstance, desk.crew_id).route_id = route.id
        session.commit()
    seen = []

    async def chat(provider, model, *_args, **_kwargs):
        seen.append((provider, model))
        # Action verification and repair must not silently use the global route.
        from mavo.task_plan import TaskPlan

        with desk.runtime.factory() as session:
            run = session.scalars(select(TaskRun).where(TaskRun.crew_id == desk.crew_id)).one()
            plan = TaskPlan.model_validate(run.plan)
            chosen = desk.runtime.task_runner.route(plan, plan.steps[-1], run_id=run.id)
            assert chosen.model == "chosen-model"
        return json.dumps({"tool": "ask_you", "args": {"question": "Which source?"}})

    monkeypatch.setattr(desk.runtime.router, "chat", chat)
    desk.run(lambda _: None, direct="Review", adaptive=True)
    assert seen == [("ollama", "chosen-model")]


def test_concurrent_attempts_cannot_overspend_the_daily_ceiling(client, auth, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from uuid import uuid4

    from mavo.database import utcnow
    from mavo.desk import DeskSettings, desk_plan
    from mavo.limits import day_limit
    from mavo.task_plan import TaskPlan
    from mavo.tasks import OverBudget

    desk = Desk(client, auth, monkeypatch, [], sources=())
    runner = desk.runtime.task_runner
    plan = TaskPlan.model_validate(desk_plan([], DeskSettings(), "Review"))
    plan.trigger_context["adaptive"] = True
    ids = [str(uuid4()) for _ in range(10)]
    with desk.runtime.factory() as session:
        owner = session.get(CrewInstance, desk.crew_id)
        limit = day_limit(owner)
        owner.budget_day = utcnow().astimezone().date().isoformat()
        owner.daily_calls_used = limit - 5
        for run_id in ids:
            run = runner.prepare(session, plan, "fixture", run_id)
            run.crew_id, run.crew_generation = owner.id, owner.runtime_generation
        session.commit()

    def charge(run_id):
        try:
            runner.spend(run_id, 1)
            return 1
        except OverBudget:
            return 0

    with ThreadPoolExecutor(max_workers=5) as pool:
        assert sum(pool.map(charge, ids)) == 5
    with desk.runtime.factory() as session:
        assert session.get(CrewInstance, desk.crew_id).daily_calls_used == limit
        assert sum(session.get(TaskRun, run_id).used_calls for run_id in ids) == 5
