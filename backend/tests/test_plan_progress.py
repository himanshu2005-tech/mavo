"""Replay the saved portal-plan shapes, not a new browser or permission system."""

import json
from copy import deepcopy

import pytest

from mavo.adaptive import MAX_REVISIONS, Decision, Strategy
from mavo.crew_workers import parse_checkpoint
from tests.test_worker_planning import bare_planner, strategy


def checkpoint(actions=(), graph=None, final=False):
    value = {
        "state": "wait_for_next_review" if final else "continue",
        "summary": "Observed source results",
        "actions": list(actions),
    }
    if graph:
        value["strategy"] = graph
    return parse_checkpoint(json.dumps(value))


def test_pruning_completed_pages_at_revision_limit_is_progress_not_a_new_strategy():
    planner = bare_planner()
    graph = strategy(
        "browser.navigate", "browser.read", "browser.navigate", "browser.read", "report"
    )
    allowed = {"browser.navigate": {}, "browser.read": {}}
    planner.state.revise(Strategy.model_validate(graph), {*allowed, "report"})
    for step in planner.state.value["steps"][:2]:
        step["status"] = "done"
    planner.state.value["revision"] = MAX_REVISIONS
    remaining = deepcopy(graph)
    remaining["steps"] = remaining["steps"][2:]
    remaining["steps"][0]["depends_on"] = []
    candidate = planner.prepare(checkpoint(graph=remaining), allowed)
    assert candidate.value["revision"] == MAX_REVISIONS
    assert candidate.value["steps"][0]["id"] == "s2"
    assert candidate.value["events"][-1]["kind"] == "plan_progress"
    assert len(planner.state.value["steps"]) == 5  # detached until acceptance


def test_real_replan_retains_unchanged_completed_operations():
    planner = bare_planner()
    graph = strategy("browser.open", "browser.read", "report")
    allowed = {"browser.open": {}, "browser.read": {}, "browser.navigate": {}}
    planner.state.revise(Strategy.model_validate(graph), {*allowed, "report"})
    planner.state.value["steps"][0]["status"] = "done"
    revised = deepcopy(graph)
    revised["steps"][1]["tool"] = "browser.navigate"
    candidate = planner.prepare(checkpoint(graph=revised), allowed)
    assert candidate.value["revision"] == 2
    assert candidate.value["steps"][0]["status"] == "done"
    assert candidate.value["steps"][1]["status"] == "waiting"


def clicked_plan():
    planner = bare_planner()
    planner.state.revise(
        Strategy.model_validate(strategy("browser.click", "browser.read", "report")),
        {"browser.click", "browser.read", "report"},
    )
    call = Decision(tool="browser.click", args={"ref": "e4"}, plan_step="s0")
    selected, key = planner.state.begin(call, write=True)
    planner.state.result(call, selected, key, "done", write=True)
    return planner


def test_saved_coarse_click_label_can_bind_only_to_the_unique_ready_read():
    planner = clicked_plan()
    reply = checkpoint([{"operation": "browser.read", "plan_step": "s0", "arguments": {}}])
    candidate = planner.prepare(reply, {"browser.click": {}, "browser.read": {}})
    assert reply.actions[0].plan_step == "s1"
    assert candidate.value["steps"][0]["status"] == "done"
    assert candidate.value["steps"][1]["status"] == "waiting"
    assert len(candidate.value["writes"]) == 1  # completed click is never repeated or forgotten


@pytest.mark.parametrize("outcome", ["done", "proposed", "unknown"])
def test_looking_around_never_settles_an_unresolved_click_and_changes_wait(outcome):
    planner = clicked_plan()
    key = next(iter(planner.state.value["writes"]))
    planner.state.value["writes"][key] = outcome
    planner.state.value["revision"] = MAX_REVISIONS
    reply = checkpoint(
        [
            {
                "operation": "browser.navigate",
                "plan_step": "next_page",
                "arguments": {"goal": "Jobs page 2"},
            }
        ]
    )
    if outcome != "done":
        # Looking around (a page turn) changes nothing, so it may happen (adaptive.begin: a look
        # that fits no ready step is evidence). It never settles or forgets the unresolved click.
        candidate = planner.prepare(
            reply, {"browser.navigate": {}, "browser.read": {}, "browser.click": {}}
        )
        assert candidate.value["writes"][key] == outcome
        assert candidate.value["revision"] == MAX_REVISIONS  # no new plan slipped in
        if outcome == "unknown":
            # Another change, though, waits until the first one is reconciled.
            another = checkpoint(
                [{"operation": "browser.click", "plan_step": "s0", "arguments": {"ref": "e9"}}]
            )
            with pytest.raises(ValueError):
                planner.prepare(
                    another, {"browser.navigate": {}, "browser.read": {}, "browser.click": {}}
                )
        return
    candidate = planner.prepare(
        reply, {"browser.navigate": {}, "browser.read": {}, "browser.click": {}}
    )
    assert candidate.value["revision"] == MAX_REVISIONS
    assert candidate.value["steps"][-1]["tool"] == "browser.navigate"
    assert candidate.value["writes"][key] == "done"


@pytest.mark.parametrize("unfinished", [False, True])
def test_final_report_at_revision_limit_requires_all_operations_settled(unfinished):
    planner = bare_planner()
    planner.state.revise(
        Strategy.model_validate(strategy("browser.read", "report")), {"browser.read", "report"}
    )
    planner.state.value["revision"] = MAX_REVISIONS
    if not unfinished:
        planner.state.value["steps"][0]["status"] = "done"
    else:
        # Replanned again and again with nothing done in between.
        planner.state.value["stalled_revisions"] = MAX_REVISIONS - 1
        planner.state.value["revised_at"] = planner.state.progress()
    reply = checkpoint(graph=strategy("report"), final=True)
    if unfinished:
        with pytest.raises(ValueError, match="Keep the current plan"):
            planner.prepare(reply, {"browser.read": {}})
        return
    planner.state = planner.prepare(reply, {"browser.read": {}})
    planner.save = lambda: None
    planner.conclude(reply)
    assert planner.state.value["outcome"] == "completed"
    assert planner.state.value["revision"] == MAX_REVISIONS


def test_stale_write_label_is_not_rebound_to_another_action():
    planner = clicked_plan()
    reply = checkpoint(
        [{"operation": "browser.click", "plan_step": "s0", "arguments": {"ref": "e5"}}]
    )
    with pytest.raises(ValueError, match="ready strategy"):
        planner.prepare(reply, {"browser.click": {}, "browser.read": {}})
    assert reply.actions[0].plan_step == "s0"


def test_display_wording_does_not_spend_revisions_or_rewrite_a_completed_receipt():
    planner = bare_planner()
    graph = strategy("browser.open", "browser.read", "report")
    planner.state.revise(Strategy.model_validate(graph), {"browser.open", "browser.read", "report"})
    planner.state.value["steps"][0]["status"] = "done"
    planner.state.value["revision"] = MAX_REVISIONS
    renamed = deepcopy(graph)
    for step in renamed["steps"]:
        step["title"] = "New display label"
    candidate = planner.prepare(checkpoint(graph=renamed), {"browser.open": {}, "browser.read": {}})
    assert candidate.value["revision"] == MAX_REVISIONS
    assert candidate.value["steps"][0]["title"] == "browser.open"
    assert candidate.value["steps"][1]["title"] == "New display label"
