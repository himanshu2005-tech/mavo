"""Adaptive member planning through the existing Crew executor. No live accounts/models."""

import json
from collections import Counter
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from mavo.adaptive import AdaptiveState, Strategy
from mavo.coordinator_contract import parse_decision
from mavo.crew_composition import dispatch, set_composition
from mavo.database import TaskRun, utcnow
from mavo.google_actions import ActionRejected
from tests.test_actions import action_env  # noqa: F401
from tests.test_crew_v2 import composition, seed, spec
from tests.test_tasks import wait


def strategy(*tools, reason="Plan this role's remaining work"):
    return {
        "reason": reason,
        "steps": [
            {"id": f"s{i}", "title": tool, "tool": tool, "depends_on": [f"s{i - 1}"] if i else []}
            for i, tool in enumerate(tools)
        ],
    }


@pytest.mark.parametrize("ask_before_click", [False, True])
def test_portal_filter_executes_before_dependent_read_and_outcome_review(
    action_env, monkeypatch, ask_before_click
):
    from mavo.crew_composition import with_outcome_specialist

    client, auth, engine, state = action_env
    runtime = client.app.state.crew_runtime
    operations = ["browser.open", "browser.click", "browser.read"]
    for op in operations:
        result = client.put(
            "/api/v1/action-policies",
            headers=auth,
            json={
                "operation": op,
                "rule": {
                    "enabled": True,
                    "mode": "unrestricted",
                    "ask": ask_before_click and op == "browser.click",
                },
            },
        )
        assert result.status_code == 200
    browser_calls, turns = [], []

    async def browser(operation, args, rule, owner, scope_guard=None, **kwargs):
        browser_calls.append(operation)
        return {
            "url": "https://forms.example.com/jobs",
            "title": "Jobs",
            "view": "AI Intern - Open for applications"
            if "browser.click" in browser_calls
            else "All jobs",
        }

    monkeypatch.setattr(engine.desktop, "browser", browser)

    async def brain(provider, model, messages, system=None, credential_id=None):
        if "REVIEW OUTCOME" in (system or ""):
            assert "browser.click" in browser_calls
            return json.dumps(
                {
                    "state": "wait_for_next_review",
                    "summary": "Verified",
                    "strategy": strategy("report"),
                    "review_verdict": "pass",
                }
            )
        turns.append(1)
        if len(turns) == 1:
            return json.dumps(
                {
                    "state": "continue",
                    "summary": "Open portal",
                    "strategy": strategy("browser.open", "browser.click", "browser.read", "report"),
                    "actions": [
                        {
                            "operation": "browser.open",
                            "plan_step": "s0",
                            "arguments": {"url": "https://forms.example.com/jobs"},
                        }
                    ],
                }
            )
        if len(turns) == 2:
            return json.dumps(
                {
                    "state": "continue",
                    "summary": "Filter open roles",
                    "actions": [
                        {
                            "operation": "browser.click",
                            "plan_step": "s1",
                            "arguments": {"selector": "#open"},
                        },
                        {"operation": "browser.read", "plan_step": "s2", "arguments": {}},
                    ],
                }
            )
        assert "browser.click" in browser_calls
        return json.dumps(
            {"state": "wait_for_next_review", "summary": "AI Intern is open for applications."}
        )

    monkeypatch.setattr(runtime.router, "chat", brain)
    with runtime.factory() as session:
        crew = seed(session)
        crew.permissions = ["model:invoke", *["action:" + op for op in operations]]
        set_composition(
            session,
            crew,
            with_outcome_specialist(
                composition(
                    spec(
                        "scout",
                        planning_mode="adaptive",
                        actions=operations,
                        capabilities=["action:" + op for op in operations],
                    )
                )
            ),
        )
        engine.rules.inherit_requested(session, crew, operations)
        crew_id = crew.id
        session.commit()
    client.portal.call(dispatch, runtime, crew_id)
    with runtime.factory() as session:
        run_id = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == crew_id))
    if ask_before_click:
        import time

        from mavo.database import ActionRequest

        pending = None
        for _ in range(60):
            with runtime.factory() as session:
                pending = session.scalar(
                    select(ActionRequest.id).where(
                        ActionRequest.operation == "browser.click",
                        ActionRequest.status == "pending",
                    )
                )
            if pending:
                break
            time.sleep(0.05)
        assert pending  # waits for the user's approval, never the outcome critic's approval
        assert "browser.click" not in browser_calls  # post-run review cannot bypass user consent
        client.post(f"/api/v1/tasks/{run_id}/stop", headers=auth)
        return
    result = wait(client, auth, run_id)
    assert result["status"] == "done", json.dumps(result["steps"], default=str)
    assert browser_calls.count("browser.click") == 1
    assert not state["writes"]  # no actual account or network writes


def test_core_selects_adaptive_roles_without_letting_the_model_disable_the_protocol():
    raw = {
        "reply": "Review",
        "crew_proposal": {
            "template_id": "project",
            "name": "Planner",
            "responsibilities": "Plan the day",
            "trigger_type": "interval",
            "composition": {"agents": [spec("writer")]},
        },
    }
    planned = parse_decision(json.dumps(raw)).crew_proposal
    assert all(a.planning_mode == "adaptive" for a in planned.composition.agents)
    raw["crew_proposal"]["composition"]["agents"][0]["planning_mode"] = "legacy"
    assert (
        parse_decision(json.dumps(raw)).crew_proposal.composition.agents[0].planning_mode
        == "adaptive"
    )


@pytest.mark.parametrize("outcome", ["pass", "repair", "revoke"])
def test_roles_plan_prepare_changes_then_critic_releases_only_the_accepted_version(
    action_env, monkeypatch, outcome
):
    repair = outcome == "repair"
    client, auth, engine, state = action_env
    runtime = client.app.state.crew_runtime
    runtime.google_pool.read = AsyncMock(return_value={"items": []})
    counts = Counter()
    day = (utcnow() + timedelta(days=2)).replace(hour=13, minute=0, second=0, microsecond=0)

    async def chat(provider, model, messages, system=None, credential_id=None):
        if "REVIEW OUTCOME" in (system or ""):
            counts["critic"] += 1
            assert not state["writes"]
            if outcome == "revoke":
                from mavo.database import CrewInstance

                with runtime.factory() as session:
                    session.get(CrewInstance, crew_id).permissions = ["model:invoke"]
                    session.commit()
            return json.dumps(
                {
                    "state": "wait_for_next_review",
                    "summary": "Shorten lunch" if repair and counts["critic"] == 1 else "Checked",
                    "strategy": strategy("report"),
                    "review_verdict": "fix" if repair and counts["critic"] == 1 else "pass",
                }
            )
        counts["writer"] += 1
        assert "RUN-LOCAL PLANNING" in system
        end = day + timedelta(minutes=30 if counts["writer"] > 1 else 45)
        return json.dumps(
            {
                "state": "wait_for_next_review",
                "summary": "A lunch block and preparation task are proposed, not executed.",
                "strategy": strategy("observe", "calendar.create", "tasks.create", "report"),
                "actions": [
                    {
                        "operation": "calendar.create",
                        "plan_step": "s1",
                        "arguments": {
                            "summary": "Lunch",
                            "start": day.isoformat(),
                            "end": end.isoformat(),
                        },
                    },
                    {
                        "operation": "tasks.create",
                        "plan_step": "s2",
                        "arguments": {"title": "Prepare lunch"},
                    },
                ],
            }
        )

    monkeypatch.setattr(runtime.router, "chat", chat)
    with runtime.factory() as session:
        crew = seed(session)
        crew.permissions = ["model:invoke", "google:calendar:write", "google:tasks:write"]
        set_composition(
            session,
            crew,
            composition(
                spec(
                    "writer", planning_mode="adaptive", actions=["calendar.create", "tasks.create"]
                ),
                spec("critic", planning_mode="adaptive", depends_on=["writer"], reviews="writer"),
            ),
        )
        runtime.actions.rules.inherit_requested(session, crew, ["calendar.create", "tasks.create"])
        crew_id = crew.id
        session.commit()
    assert client.portal.call(dispatch, runtime, crew_id)
    with runtime.factory() as session:
        run_id = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == crew_id))
    run = wait(client, auth, run_id)
    assert counts == {"writer": 2 if repair else 1, "critic": 2 if repair else 1}
    if outcome == "revoke":
        assert run["status"] != "done" and not state["writes"], run
        return
    assert run["status"] == "done", run
    assert len(state["writes"]) == 2
    source = next(s for s in run["steps"] if s["id"] == "writer")
    assert source["adaptive"]["mode"] == "agent"
    assert source["adaptive"]["outcome"] == "completed"
    assert set(source["adaptive"]["writes"].values()) <= {"done", "superseded"}
    assert all(s["status"] == "done" for s in source["adaptive"]["steps"])


def test_strategy_rejects_cycles_and_cannot_mark_its_own_steps_completed():
    with pytest.raises(ValueError):
        Strategy.model_validate(
            {
                "reason": "Loop",
                "steps": [
                    {"id": "a", "title": "A", "tool": "calendar.create", "depends_on": ["a"]}
                ],
            }
        )
    with pytest.raises(ValueError):
        Strategy.model_validate(
            {
                "reason": "Fake execution",
                "steps": [{"id": "a", "title": "A", "tool": "calendar.create", "status": "done"}],
            }
        )
    state = AdaptiveState()
    with pytest.raises(ValueError, match="unavailable"):
        state.revise(Strategy.model_validate(strategy("terminal.run")), {"calendar.create"})


def test_safety_generated_roles_keep_the_source_planning_protocol():
    from mavo.crew_composition import separate_access, with_outcome_specialist

    reader_writer = composition(
        spec(
            "planner",
            planning_mode="adaptive",
            capabilities=["google:gmail:read"],
            actions=["tasks.create"],
        )
    )
    split = separate_access(reader_writer)
    assert len(split.agents) == 2
    assert all(a.planning_mode == "adaptive" for a in split.agents)
    checked = with_outcome_specialist(composition(spec("worker", planning_mode="adaptive")))
    assert all(a.planning_mode == "adaptive" for a in checked.agents)


def run_single(action_env, monkeypatch, brain):
    client, auth, engine, state = action_env
    runtime = client.app.state.crew_runtime
    runtime.google_pool.read = AsyncMock(return_value={"items": []})
    monkeypatch.setattr(runtime.router, "chat", brain)
    with runtime.factory() as session:
        crew = seed(session)
        crew.permissions = ["model:invoke", "google:calendar:write", "google:tasks:write"]
        set_composition(
            session,
            crew,
            composition(
                spec(
                    "worker", planning_mode="adaptive", actions=["calendar.create", "tasks.create"]
                )
            ),
        )
        runtime.actions.rules.inherit_requested(session, crew, ["calendar.create", "tasks.create"])
        crew_id = crew.id
        session.commit()
    client.portal.call(dispatch, runtime, crew_id)
    with runtime.factory() as session:
        run_id = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == crew_id))
    return wait(client, auth, run_id), runtime


@pytest.mark.parametrize("fault", ["missing_plan", "unavailable_tool", "bad_batch_dependency"])
def test_invalid_plans_are_repaired_before_any_action_can_execute(action_env, monkeypatch, fault):
    turns = []
    day = utcnow() + timedelta(days=2)
    args = {
        "summary": "Focus",
        "start": day.isoformat(),
        "end": (day + timedelta(hours=1)).isoformat(),
    }

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append(json.dumps(messages))
        if len(turns) > 1:
            assert not action_env[3]["writes"]
            return json.dumps(
                {
                    "state": "wait_for_next_review",
                    "summary": "No changes needed.",
                    "strategy": strategy("report"),
                }
            )
        answer = {
            "state": "wait_for_next_review",
            "summary": "Try batch",
            "actions": [{"operation": "calendar.create", "plan_step": "s0", "arguments": args}],
        }
        if fault == "unavailable_tool":
            answer["strategy"] = strategy("terminal.run")
        elif fault == "bad_batch_dependency":
            answer["strategy"] = strategy("calendar.create", "tasks.create")
            answer["actions"].append(
                {
                    "operation": "tasks.create",
                    "plan_step": "not_ready",
                    "arguments": {"title": "Should not be created"},
                }
            )
        return json.dumps(answer)

    result, _ = run_single(action_env, monkeypatch, chat)
    assert result["status"] == "done", result
    assert len(turns) == 2 and not action_env[3]["writes"]


def test_actual_rejection_is_read_then_arguments_and_strategy_are_corrected(
    action_env, monkeypatch
):
    runtime = action_env[0].app.state.crew_runtime
    original = runtime.actions.perform
    attempts, turns = [], []
    day = utcnow() + timedelta(days=2)

    async def perform(action):
        attempts.append(dict(action.arguments))
        if len(attempts) == 1:
            raise ActionRejected("The chosen slot was rejected; choose another verified slot.")
        return await original(action)

    monkeypatch.setattr(runtime.actions, "perform", perform)

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append(json.dumps(messages))
        if len(turns) == 3:
            assert "completed" in turns[-1] and len(action_env[3]["writes"]) == 1
            return json.dumps(
                {"state": "wait_for_next_review", "summary": "One verified event created."}
            )
        start = day + timedelta(hours=len(turns))
        call = {
            "operation": "calendar.create",
            "plan_step": "s0",
            "arguments": {
                "summary": "Focus",
                "start": start.isoformat(),
                "end": (start + timedelta(hours=1)).isoformat(),
            },
        }
        if len(turns) == 2:
            assert "chosen slot was rejected" in turns[-1]
            with runtime.factory() as session:
                run = session.scalar(select(TaskRun).where(TaskRun.status == "running"))
                journal = run.steps[0]["adaptive"]
                failed = next(k for k, v in journal["attempts"].items() if v["outcome"] == "failed")
            call.update(
                replaces=failed, why="The provider rejected the first slot; use a different time."
            )
        return json.dumps(
            {
                "state": "wait_for_next_review",
                "summary": "Create focus time",
                "strategy": strategy("calendar.create", "report", reason=f"Attempt {len(turns)}"),
                "actions": [call],
            }
        )

    result, _ = run_single(action_env, monkeypatch, chat)
    assert result["status"] == "done", result
    assert len(attempts) == 2 and len(turns) == 3 and len(action_env[3]["writes"]) == 1
    assert any(e["kind"] == "action_corrected" for e in result["steps"][0]["adaptive"]["events"])


def test_uncertain_provider_write_blocks_replanning_into_a_duplicate(action_env, monkeypatch):
    runtime = action_env[0].app.state.crew_runtime
    original = runtime.actions.perform
    committed = []

    async def uncertain(action):
        committed.append(action.id)
        await original(action)  # provider committed, but its response was lost
        raise RuntimeError("Connection lost after remote commit")

    monkeypatch.setattr(runtime.actions, "perform", uncertain)
    turns = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append(json.dumps(messages))
        start = utcnow() + timedelta(days=3, hours=len(turns))
        return json.dumps(
            {
                "state": "wait_for_next_review",
                "summary": "Create event",
                "strategy": strategy("calendar.create", "report"),
                "actions": [
                    {
                        "operation": "calendar.create",
                        "plan_step": "s0",
                        "arguments": {
                            "summary": "Focus",
                            "start": start.isoformat(),
                            "end": (start + timedelta(hours=1)).isoformat(),
                        },
                    }
                ],
            }
        )

    result, _ = run_single(action_env, monkeypatch, chat)
    assert result["status"] != "done", result
    assert len(committed) == len(action_env[3]["writes"]) == 1


def test_reloaded_completed_receipt_cannot_be_replayed_under_a_new_plan_step(
    action_env, monkeypatch
):
    from mavo.database import CrewAgent, CrewInstance
    from mavo.worker_planning import WorkerPlanning

    runtime = action_env[0].app.state.crew_runtime
    day = utcnow() + timedelta(days=2)
    event = {
        "summary": "Focus",
        "start": day.isoformat(),
        "end": (day + timedelta(hours=1)).isoformat(),
    }
    turns = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append(json.dumps(messages))
        if len(turns) == 2:
            with runtime.factory() as session:
                run = session.scalar(select(TaskRun).where(TaskRun.status == "running"))
                member = session.get(CrewAgent, run.plan["steps"][0]["agent_id"])
                worker = session.get(CrewInstance, member.worker_id)
                restored = WorkerPlanning.load(runtime, worker, context=True)
                assert restored.state.value["receipts"][0]["status"] == "completed"
            assert len(action_env[3]["writes"]) == 1
        if len(turns) >= 3:
            assert "already has a receipt" in turns[-1]
            return json.dumps(
                {
                    "state": "wait_for_next_review",
                    "summary": "One event created.",
                    "strategy": strategy("report"),
                }
            )
        proposed = strategy("calendar.create", "report")
        if len(turns) == 2:
            proposed["steps"][0]["title"] = "Try again under a revised intention"
        return json.dumps(
            {
                "state": "wait_for_next_review",
                "summary": "Create focus block",
                "strategy": proposed,
                "actions": [
                    {"operation": "calendar.create", "plan_step": "s0", "arguments": event}
                ],
            }
        )

    result, _ = run_single(action_env, monkeypatch, chat)
    assert result["status"] == "done" and len(turns) == 3, result
    assert len(action_env[3]["writes"]) == 1


@pytest.mark.parametrize("form", ["no_plan", "look_later"])
def test_a_report_from_what_it_was_given_is_never_failed_on_its_plans_form(
    action_env, monkeypatch, form
):
    """A news brief's setup test failed twice: its report came with no written plan, then its
    plan looked at the headlines as a second step. Neither runs anything."""
    turns = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append(1)
        answer = {"state": "wait_for_next_review", "summary": "Brief: three stories."}
        if form == "look_later":
            answer["strategy"] = strategy("observe", "observe", "report")
        return json.dumps(answer)

    result, _ = run_single(action_env, monkeypatch, chat)
    assert result["status"] == "done", result
    assert len(turns) == 1 and not action_env[3]["writes"]


def test_a_member_that_failed_is_told_why_and_tries_another_way_in_the_same_run(
    action_env, monkeypatch
):
    """Its answer could not be used twice (the run's own repair too): it is told what failed
    and does the step again, once, instead of the whole run failing."""
    turns = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append(json.dumps(messages))
        if len(turns) <= 2:
            return "this is not the answer format at all"
        return json.dumps(
            {
                "state": "wait_for_next_review",
                "summary": "Brief: three stories.",
                "strategy": strategy("report"),
            }
        )

    result, runtime = run_single(action_env, monkeypatch, chat)
    assert result["status"] == "done", result
    assert "Your last attempt at this step failed" in turns[-1]
    step = result["steps"][0]
    assert step.get("repaired_from") and not action_env[3]["writes"]


def test_a_second_failure_is_not_tried_a_third_time(action_env, monkeypatch):
    turns = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append(1)
        return "never the answer format"

    result, _ = run_single(action_env, monkeypatch, chat)
    assert result["status"] != "done"
    assert len(turns) <= 4  # two tries, each with its one format repair


def test_steps_named_for_its_own_thinking_are_its_work_but_a_real_tool_it_lacks_is_not(
    action_env, monkeypatch
):
    """A news reader with no tools named its steps "summarise" and "pick_stories"; its plan
    was refused twice and its test timed out. Those run no tool: they are its own work."""
    turns = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append(1)
        return json.dumps(
            {
                "state": "wait_for_next_review",
                "summary": "Brief: three stories.",
                "strategy": {
                    "reason": "Write the brief",
                    "steps": [
                        {
                            "id": "write",
                            "title": "Write it",
                            "tool": "write_brief",
                            "depends_on": ["pick"],
                        },
                        {"id": "pick", "title": "Pick the stories", "tool": "pick_stories"},
                    ],
                },
            }
        )

    result, _ = run_single(action_env, monkeypatch, chat)
    assert result["status"] == "done", result
    assert len(turns) == 1 and not action_env[3]["writes"]


def bare_planner(context=True):
    from mavo.worker_planning import WorkerPlanning

    planner = WorkerPlanning.__new__(WorkerPlanning)
    planner.state, planner.iteration, planner.context = AdaptiveState({}), 0, context
    return planner


def test_stale_unknown_read_label_rebinds_to_ready_failed_read_without_granting_access():
    from mavo.crew_workers import parse_checkpoint

    planner = bare_planner()
    planner.state.revise(
        Strategy.model_validate(strategy("browser.read", "report")), {"browser.read", "report"}
    )
    planner.state.value["steps"][0]["status"] = "blocked"
    checkpoint = parse_checkpoint(
        json.dumps(
            {
                "state": "continue",
                "summary": "Read again",
                "actions": [
                    {
                        "operation": "browser.read",
                        "plan_step": "filter_open_again",
                        "arguments": {"find": "Open For Applications"},
                    }
                ],
            }
        ),
        {"browser.read": {}},
    )
    candidate = planner.prepare(checkpoint, {"browser.read": {}})
    assert checkpoint.actions[0].plan_step == "s0"
    assert candidate.value["steps"][0]["status"] == "blocked"  # preflight is not execution
    call = planner.decision(checkpoint.actions[0])
    selected, key = candidate.begin(call, readonly=True)
    candidate.result(call, selected, key, "done")
    assert candidate.value["steps"][0]["status"] == "done"


def test_new_read_only_browser_inspection_preserves_completed_work_and_is_planned():
    from mavo.crew_workers import parse_checkpoint

    planner = bare_planner()
    allowed = {"browser.open": {}, "browser.read": {}, "browser.navigate": {}}
    planner.state.revise(
        Strategy.model_validate(strategy("browser.open", "browser.read", "report")),
        {*allowed, "report"},
    )
    for step in planner.state.value["steps"][:2]:
        step["status"] = "done"
    checkpoint = parse_checkpoint(
        json.dumps(
            {
                "state": "continue",
                "summary": "Inspect next page",
                "actions": [
                    {
                        "operation": "browser.navigate",
                        "plan_step": "page_two",
                        "arguments": {"goal": "Jobs page 2"},
                    }
                ],
            }
        ),
        allowed,
    )
    candidate = planner.prepare(checkpoint, allowed)
    assert checkpoint.actions[0].plan_step == "inspect_4"
    assert [s["status"] for s in candidate.value["steps"][:2]] == ["done", "done"]
    assert candidate.value["steps"][-1]["tool"] == "browser.navigate"
    assert candidate.value["steps"][-1]["status"] == "waiting"
    assert candidate.value["revision"] == 1  # additional inspection is not a corrective replan
    assert planner.state.value["revision"] == 1  # detached until the worker accepts


@pytest.mark.parametrize("mixed_write", [False, True])
def test_read_binding_never_bypasses_a_known_dependency_or_unplanned_write_context(mixed_write):
    from mavo.crew_workers import parse_checkpoint

    planner = bare_planner()
    tools = (
        ("browser.read", "calendar.create")
        if mixed_write
        else ("browser.open", "browser.read", "browser.open", "browser.read")
    )
    allowed = {"browser.open": {}, "browser.read": {}, "calendar.create": {}}
    planner.state.revise(Strategy.model_validate(strategy(*tools)), set(allowed))
    operation = "browser.open" if mixed_write else "browser.read"
    checkpoint = parse_checkpoint(
        json.dumps(
            {
                "state": "continue",
                "summary": "Inspect",
                "actions": [
                    {
                        "operation": operation,
                        "plan_step": "missing" if mixed_write else "s3",
                        "arguments": {"url": "https://example.com"} if mixed_write else {},
                    }
                ],
            }
        ),
        allowed,
    )
    planner.prepare(checkpoint, allowed)  # a look changes nothing: it runs
    assert step_done_by(planner, checkpoint) is None, "but it does no step, ready or not"
    assert all(step["status"] == "waiting" for step in planner.state.value["steps"])


def step_done_by(planner, checkpoint):
    """The plan step a look would do once it ran (None: it is evidence and does no step)."""
    from copy import deepcopy

    state = AdaptiveState(deepcopy(planner.state.value))
    call = planner.decision(checkpoint.actions[0])
    selected, _ = state.begin(call, readonly=True, proposals=True)
    return selected and selected["id"]


def test_a_change_outside_the_plan_is_still_refused():
    from mavo.crew_workers import parse_checkpoint

    planner = bare_planner()
    allowed = {"browser.read": {}, "calendar.create": {}}
    planner.state.revise(
        Strategy.model_validate(strategy("browser.read", "calendar.create")), set(allowed)
    )
    for step in ("missing", "s1"):  # unknown, and not ready (its read is not done)
        checkpoint = parse_checkpoint(
            json.dumps(
                {
                    "state": "continue",
                    "summary": "Book it",
                    "actions": [
                        {
                            "operation": "calendar.create",
                            "plan_step": step,
                            "arguments": {
                                "summary": "Call",
                                "start": "2026-12-01T10:00:00Z",
                                "end": "2026-12-01T10:30:00Z",
                            },
                        }
                    ],
                }
            ),
            allowed,
        )
        with pytest.raises(ValueError, match="ready strategy"):
            planner.prepare(checkpoint, allowed)


def test_a_failed_page_turn_can_be_tried_again_at_its_step():
    """A placement scout's "go to page 5" failed (the browser had closed), which blocked its
    step; asked again under that step it was refused twice and the run failed with five pages
    read. The same look again is taken, and does that step."""
    from mavo.crew_workers import parse_checkpoint

    planner = bare_planner()
    allowed = {"browser.navigate": {}, "report": {}}
    graph = strategy("browser.navigate", "browser.navigate", "report")
    for step in graph["steps"][:2]:
        step["depends_on"] = []
    planner.state.revise(Strategy.model_validate(graph), set(allowed))
    planner.state.value["steps"][0]["status"] = "blocked"
    checkpoint = parse_checkpoint(
        json.dumps(
            {
                "state": "continue",
                "summary": "Page 5 again",
                "actions": [
                    {
                        "operation": "browser.navigate",
                        "plan_step": "s0",
                        "arguments": {"goal": "page 5 of the jobs list"},
                    }
                ],
            }
        ),
        allowed,
    )
    planner.prepare(checkpoint, allowed)
    assert step_done_by(planner, checkpoint) == "s0"


@pytest.mark.parametrize("ambiguous", [False, True])
def test_unknown_read_label_runs_without_doing_or_choosing_a_step(ambiguous):
    from mavo.crew_workers import parse_checkpoint

    planner = bare_planner()
    allowed = {"browser.open": {}, "browser.read": {}}
    graph = strategy("browser.open", "browser.read", "browser.read")
    if ambiguous:
        for step in graph["steps"][1:]:
            step["depends_on"] = []
    planner.state.revise(Strategy.model_validate(graph), set(allowed))
    checkpoint = parse_checkpoint(
        json.dumps(
            {
                "state": "continue",
                "summary": "Inspect the page",
                "actions": [{"operation": "browser.read", "plan_step": "unknown", "arguments": {}}],
            }
        ),
        allowed,
    )
    planner.prepare(checkpoint, allowed)
    assert step_done_by(planner, checkpoint) is None
    assert planner.state.value["revision"] == 1
    assert all(step["status"] == "waiting" for step in planner.state.value["steps"])


def test_completed_portal_reads_can_handoff_report_without_replaying_actions():
    from mavo.crew_workers import parse_checkpoint

    planner = bare_planner()
    allowed = {"browser.open": {}, "browser.navigate": {}, "browser.read": {}}
    planner.state.revise(Strategy.model_validate(strategy(*allowed)), set(allowed))
    for step in planner.state.value["steps"]:
        step["status"] = "done"
    report = parse_checkpoint(
        json.dumps(
            {
                "state": "wait_for_next_review",
                "summary": "AI Intern is open. Read 20 of 126 rows; more pages remain.",
                "actions": [],
            }
        ),
        allowed,
    )
    planner.state = planner.prepare(report, allowed)
    planner.save = lambda: None
    planner.conclude(report)
    assert planner.state.value["outcome"] == "completed"
    assert planner.state.value["verification"] == "model_reported"
    assert planner.state.value["attempts"] == {}  # no fabricated receipts/actions


def test_repaired_invalid_continuation_is_not_a_permission_request(action_env, monkeypatch):
    turns = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append(json.loads(messages[-1]["content"]))
        return json.dumps(
            {
                "state": "continue",
                "summary": "Bad assignment",
                "strategy": strategy("tasks.create"),
                "actions": [
                    {
                        "operation": "tasks.create",
                        "plan_step": "missing",
                        "arguments": {"title": "Must not create"},
                    }
                ],
            }
        )

    result, _ = run_single(action_env, monkeypatch, chat)
    assert result["status"] != "done"
    assert len(turns) <= 6 and not action_env[3]["writes"]  # two repairs, never more
    repairs = [turn for turn in turns if turn.get("protocol") == "mavo.checkpoint-repair"]
    assert repairs and repairs[0]["run_state"] is not None
    assert "Adjust this Crew's access" not in json.dumps(result)
    assert "Something went wrong" not in json.dumps(result)


def test_a_plan_step_naming_a_tool_it_lacks_is_its_own_work_never_access():
    """A slot reviewer planned "check the calendar" with a tool it was not given; the whole
    plan was refused twice and the run failed. The step runs nothing; access is unchanged."""
    from mavo.crew_workers import parse_checkpoint

    raw = json.dumps(
        {
            "state": "wait_for_next_review",
            "summary": "The slot is free.\nVERDICT: pass",
            "strategy": {
                "reason": "Check the proposed slot",
                "steps": [
                    {"id": "check", "title": "Check the calendar", "tool": "calendar.list"},
                    {
                        "id": "say",
                        "title": "Give the verdict",
                        "tool": "report",
                        "depends_on": ["check"],
                    },
                ],
            },
        }
    )
    state = bare_planner().prepare(parse_checkpoint(raw, {}), {})
    assert [s["tool"] for s in state.value["steps"]] == ["report", "report"]


def test_looking_things_up_with_no_plan_is_planned_from_its_look_ups_but_a_change_is_not():
    from mavo.crew_workers import parse_checkpoint

    allowed = {"files.read": {}, "files.write": {}}
    looks = json.dumps(
        {
            "state": "continue",
            "summary": "Reading the notes",
            "actions": [{"operation": "files.read", "arguments": {"path": "C:/x/notes.txt"}}],
        }
    )
    checkpoint = parse_checkpoint(looks, allowed)
    state = bare_planner().prepare(checkpoint, allowed)
    assert [s["tool"] for s in state.value["steps"]] == ["files.read", "report"]
    assert checkpoint.actions[0].plan_step == "look_0"
    change = json.dumps(
        {
            "state": "continue",
            "summary": "Writing",
            "actions": [
                {"operation": "files.write", "arguments": {"path": "C:/x/a.txt", "text": "x"}}
            ],
        }
    )
    with pytest.raises(ValueError, match="strategy"):
        bare_planner().prepare(parse_checkpoint(change, allowed), allowed)


def test_a_look_at_a_ready_step_worded_as_another_tool_does_that_step():
    """A Job Finder planned "open the listings" as a "report" step, then opened a listing for
    it and was refused twice: its run failed with its web results unread. A look (open, read)
    at a ready step it names does that step; at an unready one it runs and does no step."""
    from mavo.crew_workers import parse_checkpoint

    def ask(step):
        planner = bare_planner()
        allowed = {"browser.search": {}, "browser.open": {}, "report": {}}
        planner.state.revise(
            Strategy.model_validate(strategy("browser.search", "report", "report")),
            set(allowed),
        )
        planner.state.value["steps"][0]["status"] = "done"
        checkpoint = parse_checkpoint(
            json.dumps(
                {
                    "state": "continue",
                    "summary": "Open a listing",
                    "actions": [
                        {
                            "operation": "browser.open",
                            "plan_step": step,
                            "arguments": {"url": "https://example.com/job"},
                        }
                    ],
                }
            ),
            allowed,
        )
        prepared = planner.prepare(checkpoint, allowed)
        prepared.done_by = step_done_by(planner, checkpoint)
        return prepared

    assert ask("s1").done_by == "s1"  # ready, only the tool's wording differs: done by the look
    assert ask("s2").done_by is None  # its step before it is not done: runs, does no step
    # A step not in the plan becomes its own inspection step (an existing rule), not a failure.
    assert any(s["id"].startswith("inspect") for s in ask("linkedin_results").value["steps"])


def test_a_search_written_like_a_database_query_is_retried_in_plain_words():
    from mavo.desktop_actions import plain_query

    asked = '(AI OR "machine learning" OR software engineer) (internship OR "entry level") jobs'
    assert plain_query(asked) == "AI machine learning software engineer internship entry level jobs"
    assert plain_query("python jobs -senior") == "python jobs"
    assert plain_query("python jobs") == "python jobs"  # nothing to take out: not searched again


def test_the_next_page_click_on_another_page_is_not_taken_for_a_repeat():
    """A placement portal's "Next" (ref e31) was refused on page 4 as a repeat of page 1's
    ("That change already has a receipt") and the pages after it were never read. A ref only
    means something on its page: the same click on the same page is still a repeat."""
    from types import SimpleNamespace

    from mavo.adaptive import fingerprint
    from mavo.crew_workers import parse_checkpoint

    first = "https://placements.example.com/jobs?page=1"

    def click_on(page):
        planner = bare_planner()
        planner.runtime = SimpleNamespace(
            actions=SimpleNamespace(
                desktop=SimpleNamespace(page=SimpleNamespace(url=page, is_closed=lambda: False))
            )
        )
        allowed = {"browser.click": {}, "browser.read": {}}
        planner.state.revise(Strategy.model_validate(strategy("browser.click")), set(allowed))
        # Page 1's "Next" was already clicked.
        planner.state.value["writes"][
            fingerprint("browser.click", {"ref": "e31", "_on_page": first})
        ] = "done"
        checkpoint = parse_checkpoint(
            json.dumps(
                {
                    "state": "continue",
                    "summary": "Next page",
                    "actions": [
                        {
                            "operation": "browser.click",
                            "plan_step": "s0",
                            "arguments": {"ref": "e31"},
                        }
                    ],
                }
            ),
            allowed,
        )
        return planner.prepare(checkpoint, allowed)

    assert click_on("https://placements.example.com/jobs?page=4")  # another page: a new click
    with pytest.raises(ValueError, match="already has a receipt"):
        click_on(first)  # the same page: a real repeat, refused


def test_a_click_at_a_ready_read_step_turns_the_page_first():
    """An agent planned "page2" as a read and clicked "2" for it: refused twice, page 2 never
    read. The click gets its own step just before the read, which then waits for it."""
    from mavo.crew_workers import parse_checkpoint

    planner = bare_planner()
    allowed = {"browser.open": {}, "browser.read": {}, "browser.click": {}}
    graph = strategy("browser.open", "browser.read")
    graph["steps"][1]["id"] = "page2"
    planner.state.revise(Strategy.model_validate(graph), set(allowed))
    planner.state.value["steps"][0]["status"] = "done"
    checkpoint = parse_checkpoint(
        json.dumps(
            {
                "state": "continue",
                "summary": "Go to page 2",
                "actions": [
                    {
                        "operation": "browser.click",
                        "plan_step": "page2",
                        "arguments": {"ref": "e31"},
                    }
                ],
            }
        ),
        allowed,
    )
    state = planner.prepare(checkpoint, allowed)
    steps = {s["id"]: s for s in state.value["steps"]}
    assert steps["page2_turn"]["tool"] == "browser.click"
    assert steps["page2"]["depends_on"] == ["page2_turn"]
    assert checkpoint.actions[0].plan_step == "page2_turn"
    # The same reply checked again when it is accepted: the name it was given still works.
    again = planner.prepare(checkpoint, allowed)
    assert {s["id"] for s in again.value["steps"]} >= {"page2_turn", "page2"}
    # A click at a step that is not ready yet is still refused.
    planner2 = bare_planner()
    planner2.state.revise(Strategy.model_validate(graph), set(allowed))
    with pytest.raises(ValueError, match="ready strategy"):
        planner2.prepare(
            parse_checkpoint(
                json.dumps(
                    {
                        "state": "continue",
                        "summary": "x",
                        "actions": [
                            {
                                "operation": "browser.click",
                                "plan_step": "page2",
                                "arguments": {"ref": "e31"},
                            }
                        ],
                    }
                ),
                allowed,
            ),
            allowed,
        )


def test_a_look_under_a_new_name_is_allowed_when_only_the_write_up_is_left():
    """A placement scout had read ten pages and opened its listings; with only "report" left it
    asked for one more read under "walk_details", was refused twice and the run failed."""
    from mavo.crew_workers import parse_checkpoint

    planner = bare_planner()
    allowed = {"browser.click": {}, "browser.read": {}, "report": {}}
    graph = strategy("browser.click", "browser.click", "report")
    planner.state.revise(Strategy.model_validate(graph), set(allowed))
    for step in planner.state.value["steps"][:2]:
        step["status"] = "done"
    checkpoint = parse_checkpoint(
        json.dumps(
            {
                "state": "continue",
                "summary": "One more look",
                "actions": [
                    {"operation": "browser.read", "plan_step": "walk_details", "arguments": {}}
                ],
            }
        ),
        allowed,
    )
    assert planner.prepare(checkpoint, allowed)


def test_mavos_own_read_after_a_page_turn_is_the_plans_read_of_that_page():
    """A placement scout went to page 7; Mavo read it at once (as after every page change), but
    the plan's "Read page 7" stayed open, so finishing was refused four times. That read is
    the plan's read of the page: the write-up can follow."""
    from types import SimpleNamespace

    from mavo.crew_workers import CrewWorkerRuntime, PlannedAction

    planner = bare_planner()
    planner.save = lambda: None
    allowed = {"browser.navigate", "browser.read", "report"}
    planner.state.revise(
        Strategy.model_validate(strategy("browser.navigate", "browser.read", "report")), allowed
    )
    turn = PlannedAction(operation="browser.navigate", arguments={"goal": "page 7"}, plan_step="s0")
    prepared = planner.begin(turn)
    planner.attach(turn, {"id": "a1", "status": "completed"}, prepared)

    read_step = CrewWorkerRuntime.read_step_after(planner, prepared)
    assert read_step and read_step[0].plan_step == "s1"
    CrewWorkerRuntime.complete_read_step(planner, read_step, {"id": "a2", "status": "completed"})
    assert [s["status"] for s in planner.state.value["steps"]][:2] == ["done", "done"]
    planner.conclude(SimpleNamespace(state="wait_for_next_review"))  # no "unfinished work"

    # Only the read that comes right after the step just done, and only once it is done.
    planner = bare_planner()
    planner.save = lambda: None
    planner.state.revise(Strategy.model_validate(strategy("browser.navigate", "report")), allowed)
    prepared = planner.begin(turn)
    assert CrewWorkerRuntime.read_step_after(planner, prepared) is None, "not done yet"
    planner.attach(turn, {"id": "a1", "status": "completed"}, prepared)
    assert CrewWorkerRuntime.read_step_after(planner, prepared) is None, "no read to settle"
    assert CrewWorkerRuntime.read_step_after(planner, None) is None


def test_a_cheaper_models_turn_that_rewrites_the_plan_goes_to_the_agents_own_model(
    action_env, monkeypatch
):
    """Placement Scout's cheaper turn cut the plan to one look at the Applied Jobs view, and the
    eligible list's other pages were never read. Its reply is not used: the same turn goes to the
    agent's own model, which carries the plan on; the cheaper model still takes the next read."""
    from mavo.database import ModelRoute, WorkspaceSetting
    from mavo.step_models import setting_key

    client, auth, engine, state = action_env
    runtime = client.app.state.crew_runtime
    operations = ["browser.open", "browser.read"]
    for op in operations:
        client.put(
            "/api/v1/action-policies",
            headers=auth,
            json={"operation": op, "rule": {"enabled": True, "mode": "unrestricted"}},
        )
    opened, models = [], []

    async def browser(operation, args, rule, owner, scope_guard=None, **kwargs):
        if operation == "browser.open":
            opened.append(args.get("url"))
        return {"url": "https://jobs.example.com/eligible", "title": "Jobs", "view": "Row"}

    monkeypatch.setattr(engine.desktop, "browser", browser)
    # Mavo reads the page itself after it opens (s1), so the turns read s2 and s3.
    plan = strategy("browser.open", "browser.read", "browser.read", "browser.read", "report")

    def read(step):
        return json.dumps(
            {
                "state": "continue",
                "summary": f"Reading {step}",
                "actions": [{"operation": "browser.read", "plan_step": step, "arguments": {}}],
            }
        )

    async def brain(provider, model, messages, system=None, credential_id=None):
        models.append(model)
        if len(models) == 1:
            return json.dumps(
                {
                    "state": "continue",
                    "summary": "Open the list",
                    "strategy": plan,
                    "actions": [
                        {
                            "operation": "browser.open",
                            "plan_step": "s0",
                            "arguments": {"url": "https://jobs.example.com/eligible"},
                        }
                    ],
                }
            )
        if model == "cheap/model" and len(models) == 2:
            return json.dumps(
                {
                    "state": "continue",
                    "summary": "Look at the applied view instead",
                    "strategy": {
                        "reason": "Next, the applied list",
                        "steps": [
                            {
                                "id": "applied",
                                "title": "Open the applied view",
                                "tool": "browser.open",
                                "depends_on": [],
                            }
                        ],
                    },
                    "actions": [
                        {
                            "operation": "browser.open",
                            "plan_step": "applied",
                            "arguments": {"url": "https://jobs.example.com/applied"},
                        }
                    ],
                }
            )
        if len(models) == 3:
            return read("s2")
        if model == "cheap/model":
            return read("s3")
        return json.dumps({"state": "wait_for_next_review", "summary": "One open role: Intern."})

    monkeypatch.setattr(runtime.router, "chat", brain)
    with runtime.factory() as session:
        crew = seed(session)
        crew.permissions = ["model:invoke", *["action:" + op for op in operations]]
        set_composition(
            session,
            crew,
            composition(
                spec(
                    "scout",
                    planning_mode="adaptive",
                    actions=operations,
                    capabilities=["action:" + op for op in operations],
                )
            ),
        )
        engine.rules.inherit_requested(session, crew, operations)
        route = session.get(ModelRoute, crew.route_id)
        session.add(WorkspaceSetting(key=setting_key(route.id), value={"model": "cheap/model"}))
        own, crew_id = route.model, crew.id
        session.commit()
    client.portal.call(dispatch, runtime, crew_id)
    with runtime.factory() as session:
        run_id = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == crew_id))
    result = wait(client, auth, run_id)
    assert result["status"] == "done", json.dumps(result["steps"], default=str)
    assert opened == ["https://jobs.example.com/eligible"], "the detour never ran"
    assert models[:3] == [own, "cheap/model", own], models
    assert "cheap/model" in models[3:], "the cheaper model still takes the next simple turn"
    assert models[-1] == own, "the write-up"


@pytest.mark.parametrize("cheaper_reply", ["writes_up", "fails"])
def test_a_cheaper_turn_that_writes_up_or_fails_goes_to_the_agents_own_model(
    action_env, monkeypatch, cheaper_reply
):
    """With the pages read, a scout's next turn was a read and went to the cheaper model, which
    wrote the corrected report instead, was turned back, then wrote no answer at all; the run
    ended on its uncorrected draft. A cheaper turn that writes up, or fails, is taken again by
    the agent's own model, and the run carries on."""
    from mavo.database import ModelRoute, WorkspaceSetting
    from mavo.model_router import ModelProviderError
    from mavo.step_models import setting_key

    client, auth, engine, state = action_env
    runtime = client.app.state.crew_runtime
    operations = ["browser.open", "browser.read"]
    for op in operations:
        client.put(
            "/api/v1/action-policies",
            headers=auth,
            json={"operation": op, "rule": {"enabled": True, "mode": "unrestricted"}},
        )
    models = []

    async def browser(operation, args, rule, owner, scope_guard=None, **kwargs):
        return {"url": "https://jobs.example.com/eligible", "title": "Jobs", "view": "Row"}

    monkeypatch.setattr(engine.desktop, "browser", browser)
    plan = strategy("browser.open", "browser.read", "browser.read", "report")

    async def brain(provider, model, messages, system=None, credential_id=None):
        models.append(model)
        if len(models) == 1:
            return json.dumps(
                {
                    "state": "continue",
                    "summary": "Open the list",
                    "strategy": plan,
                    "actions": [
                        {
                            "operation": "browser.open",
                            "plan_step": "s0",
                            "arguments": {"url": "https://jobs.example.com/eligible"},
                        }
                    ],
                }
            )
        if model == "cheap/model":
            if cheaper_reply == "fails":
                raise ModelProviderError("The model wrote no answer twice.")
            return json.dumps({"state": "wait_for_next_review", "summary": "Cheap draft."})
        if len(models) == 3:
            return json.dumps(
                {
                    "state": "continue",
                    "summary": "Reading s2",
                    "actions": [{"operation": "browser.read", "plan_step": "s2", "arguments": {}}],
                }
            )
        return json.dumps({"state": "wait_for_next_review", "summary": "One open role: Intern."})

    monkeypatch.setattr(runtime.router, "chat", brain)
    with runtime.factory() as session:
        crew = seed(session)
        crew.permissions = ["model:invoke", *["action:" + op for op in operations]]
        set_composition(
            session,
            crew,
            composition(
                spec(
                    "scout",
                    planning_mode="adaptive",
                    actions=operations,
                    capabilities=["action:" + op for op in operations],
                )
            ),
        )
        engine.rules.inherit_requested(session, crew, operations)
        route = session.get(ModelRoute, crew.route_id)
        session.add(WorkspaceSetting(key=setting_key(route.id), value={"model": "cheap/model"}))
        own, crew_id = route.model, crew.id
        session.commit()
    client.portal.call(dispatch, runtime, crew_id)
    with runtime.factory() as session:
        run_id = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == crew_id))
    result = wait(client, auth, run_id)
    assert result["status"] == "done", json.dumps(result["steps"], default=str)
    assert models[:3] == [own, "cheap/model", own], models
    assert models[-1] == own and "cheap/model" not in models[3:], models
    assert "Cheap draft" not in json.dumps(result, default=str)


def test_a_read_left_open_does_not_stop_the_report_but_an_unmade_change_does():
    """AirRouter Credit Monitor found "$0.37" and was refused finishing 18 times: each turn
    wrote a fresh "read the Credits page" step after the read was already done."""
    from types import SimpleNamespace

    import pytest

    planner = bare_planner()
    planner.save = lambda: None
    allowed = {"browser.read", "gmail.send", "report"}
    planner.state.revise(Strategy.model_validate(strategy("browser.read", "report")), allowed)
    planner.conclude(SimpleNamespace(state="wait_for_next_review"))  # the look is set aside
    assert [s["status"] for s in planner.state.value["steps"]] == ["skipped", "done"]

    planner = bare_planner()
    planner.save = lambda: None
    planner.state.revise(Strategy.model_validate(strategy("gmail.send", "report")), allowed)
    with pytest.raises(ValueError, match="unfinished work"):
        planner.conclude(SimpleNamespace(state="wait_for_next_review"))  # an email never sent
