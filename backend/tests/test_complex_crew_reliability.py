"""Fault-injected multi-agent missions. Isolated Crew, mock inference, no external writes."""

import asyncio
import copy
import json
import re
from collections import Counter

import pytest
from sqlalchemy import select

from mavo.adaptive import AdaptiveState, Decision, Strategy
from mavo.crew_composition import dispatch, set_composition
from mavo.database import TaskRun
from mavo.model_router import ModelProviderError
from tests.test_actions import action_env  # noqa: F401
from tests.test_crew_v2 import composition, seed, spec
from tests.test_planner import planning  # noqa: F401
from tests.test_tasks import setup, wait


@pytest.mark.parametrize("stale_read_labels", [False, True])
def test_four_page_browser_mission_runs_through_the_worker_not_only_the_tool(
    action_env, monkeypatch, stale_read_labels
):
    client, auth, engine, _ = action_env
    runtime = client.app.state.crew_runtime
    operations = ["browser.open", "browser.navigate", "browser.read"]
    for operation in operations:
        response = client.put(
            "/api/v1/action-policies",
            headers=auth,
            json={
                "operation": operation,
                "rule": {"enabled": True, "mode": "unrestricted"},
            },
        )
        assert response.status_code == 200, response.text
    page, observed, turns = None, [], []

    async def browser(operation, args, rule, owner, scope_guard=None, **kwargs):
        nonlocal page
        if operation in {"browser.open", "browser.navigate"}:
            page = args["url"]
        if operation == "browser.read":
            observed.append(page)
        return {
            "url": page,
            "title": "Jobs",
            "text": f"Verified row on {page}",
            "view": f"Verified row on {page}",
        }

    monkeypatch.setattr(engine.desktop, "browser", browser)

    async def chat(provider, model, messages, system=None, credential_id=None):
        turns.append(messages)
        if len(observed) == 4:
            return json.dumps(
                {"state": "wait_for_next_review", "summary": "Read all four pages", "actions": []}
            )
        steps, actions = [], []
        for index in range(4):
            operation = "browser.open"
            for tool, arguments in (
                (operation, {"url": f"https://example.com/jobs?page={index}"}),
                ("browser.read", {}),
            ):
                step_id = f"s{len(steps)}"
                steps.append(
                    {
                        "id": step_id,
                        "title": tool,
                        "tool": tool,
                        "depends_on": [steps[-1]["id"]] if steps else [],
                    }
                )
                actions.append({"operation": tool, "arguments": arguments, "plan_step": step_id})
        checkpoint = {
            "state": "continue",
            "summary": "Inspect every page",
            "strategy": {"reason": "Read four independent page snapshots", "steps": steps},
            "actions": actions[len(observed) * 2 : len(observed) * 2 + 2],
        }
        if stale_read_labels:
            if not observed:
                checkpoint["strategy"]["steps"] = [
                    *steps[:2],
                    {
                        "id": "report",
                        "title": "Report results",
                        "tool": "report",
                        "depends_on": ["s1"],
                    },
                ]
            else:
                # Real failure shape: another page inspection without a replacement graph,
                # and labels absent from the saved plan. Do not replay prior page receipts.
                checkpoint.pop("strategy")
                for action in checkpoint["actions"]:
                    action["plan_step"] = "stale_" + action["plan_step"]
        return json.dumps(checkpoint)

    monkeypatch.setattr(runtime.router, "chat", chat)
    with runtime.factory() as session:
        crew = seed(session)
        crew.permissions = ["model:invoke", *[f"action:{op}" for op in operations]]
        set_composition(
            session, crew, composition(spec("reader", planning_mode="adaptive", actions=operations))
        )
        runtime.actions.rules.inherit_requested(session, crew, operations)
        crew_id = crew.id
        session.commit()
    client.portal.call(dispatch, runtime, crew_id)
    with runtime.factory() as session:
        run_id = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == crew_id))
    result = wait(client, auth, run_id)
    assert result["status"] == "done", result
    assert observed == [f"https://example.com/jobs?page={i}" for i in range(4)]
    assert len(turns) == 5  # the model consumes each actual page result before moving on


def test_paginated_reader_does_not_treat_different_pages_as_identical_reads():
    state = AdaptiveState()
    state.revise(
        Strategy(
            reason="Inspect four pages",
            steps=[
                {
                    "id": f"s{i}",
                    "title": tool,
                    "tool": tool,
                    "depends_on": [f"s{i - 1}"] if i else [],
                }
                for i, tool in enumerate(["browser.open", "browser.read"] * 4)
            ],
        ),
        {"browser.open", "browser.read"},
    )
    for i in range(4):
        navigation = Decision(
            tool="browser.open",
            args={"url": f"https://example.com/jobs?page={i}"},
            plan_step=f"s{i * 2}",
        )
        selected, key = state.begin(navigation, readonly=True)
        state.result(navigation, selected, key, "done")
        read = Decision(tool="browser.read", plan_step=f"s{i * 2 + 1}")
        selected, key = state.begin(read, readonly=True)
        state.result(read, selected, key, "done")
    assert all(s["status"] == "done" for s in state.value["steps"])


@pytest.mark.parametrize("outcome", ["failed", "refused", "waiting", "proposed", "previewed"])
def test_unsuccessful_or_unapproved_navigation_does_not_reset_read_loop_guard(outcome):
    state = AdaptiveState()
    read = Decision(tool="browser.read")
    for _ in range(3):
        state.begin(read, readonly=True)
    navigate = Decision(tool="browser.open", args={"url": "https://example.com/next"})
    selected, key = state.begin(navigate, readonly=True)
    state.result(navigate, selected, key, outcome)
    restored = AdaptiveState(copy.deepcopy(state.value))
    with pytest.raises(ValueError, match="identical reads"):
        restored.begin(read, readonly=True)


def test_approved_browser_receipt_advances_read_context_once_and_survives_restart():
    state = AdaptiveState()
    read = Decision(tool="browser.read")
    for _ in range(3):
        state.begin(read, readonly=True)
    click = Decision(tool="browser.click", args={"ref": "e1"})
    selected, key = state.begin(click, write=True)
    state.result(click, selected, key, "waiting", write=True)
    with pytest.raises(ValueError, match="identical reads"):
        state.begin(read, readonly=True)
    receipt = {
        "id": "approved-click",
        "fingerprint": key,
        "operation": "browser.click",
        "status": "completed",
    }
    state.sync_receipts([receipt])
    assert state.value["browser_generation"] == 1
    for _ in range(3):
        state.begin(read, readonly=True)
    restored = AdaptiveState(copy.deepcopy(state.value))
    restored.sync_receipts([receipt])
    assert restored.value["browser_generation"] == 1
    with pytest.raises(ValueError, match="identical reads"):
        restored.begin(read, readonly=True)


@pytest.mark.parametrize(
    "mission,sources",
    [
        ("Internship application pack", ("portal", "inbox")),
        ("Travel and health-first day plan", ("ticket", "calendar")),
        ("Engineering change review", ("implementation", "requirements")),
    ],
)
def test_parallel_source_failure_retry_then_critic_fix_preserves_completed_work(
    planning,
    mission,
    sources,
):
    client, auth, runtime, _ = planning
    setup(client, auth)
    first, unreliable = sources
    team = composition(
        spec(first),
        spec(unreliable),
        spec("inspect", depends_on=[first]),
        spec("assemble", depends_on=["inspect", unreliable]),
        spec("critic", depends_on=["assemble"], reviews="assemble"),
        spec("deliver", depends_on=["assemble", "critic"]),
        limits={"concurrency": 2, "model_calls": 24, "review_rounds": 1},
    )
    recovered = False
    calls = Counter()
    running, peak = 0, 0

    async def chat(provider, model, messages, system=None, credential_id=None):
        nonlocal running, peak
        role = re.search(r"\nRole: ([^\n]+)", system)[1].lower()
        turn = json.loads(messages[0]["content"])
        prompt = turn.get("text", json.dumps(turn))
        calls[role] += 1
        running += 1
        peak = max(peak, running)
        try:
            await asyncio.sleep(0.03)
            if role == unreliable and not recovered:
                raise ModelProviderError("Synthetic source route unavailable")
            if role == "assemble":
                assert f"verified:{unreliable}" in prompt
                assert "verified:inspect" in prompt
            if role == "deliver":
                assert "corrected:assemble" in prompt
            summary = f"verified:{role} for {mission}"
            if role == "assemble" and calls[role] > 1:
                summary = "corrected:assemble with the missing source link"
            reply = {"state": "wait_for_next_review", "summary": summary, "actions": []}
            if role == "critic":
                reply["review_verdict"] = "fix" if calls[role] == 1 else "pass"
                reply["summary"] = "Add the missing source link" if calls[role] == 1 else "Verified"
            return json.dumps(reply)
        finally:
            running -= 1

    runtime.router.chat = chat
    with runtime.factory() as session:
        crew = seed(session, daily_call_limit=40)
        crew.name = mission
        set_composition(session, crew, team)
        crew_id = crew.id
        session.commit()
    client.portal.call(dispatch, runtime, crew_id)
    with runtime.factory() as session:
        run_id = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == crew_id))
    failed = wait(client, auth, run_id)
    assert failed["status"] in {"failed", "needs_you"}, failed
    assert calls[first] == calls["inspect"] == 1
    assert calls["assemble"] == calls["critic"] == calls["deliver"] == 0
    assert calls[unreliable] <= 2

    recovered = True
    retry = client.post(f"/api/v1/tasks/{run_id}/retry", headers=auth)
    assert retry.status_code == 201, retry.text
    assert retry.json()["id"] == run_id
    completed = wait(client, auth, run_id)
    assert completed["status"] == "done", completed
    assert calls[first] == calls["inspect"] == 1  # committed branches are not replayed
    assert calls["assemble"] == calls["critic"] == 2  # one bounded review/fix cycle
    assert calls["deliver"] == 1 and peak <= 2
    with runtime.factory() as session:
        assert session.query(TaskRun).filter(TaskRun.crew_id == crew_id).count() == 1
