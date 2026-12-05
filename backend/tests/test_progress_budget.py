"""A job-portal agent opened listing after listing, updating its plan as each one showed what was
there, and was ended by "Strategy revision limit reached" after 28 calls while getting somewhere.
Progress, not a count, decides how long an agent works."""

import pytest

from mavo.adaptive import AdaptiveState, Strategy
from mavo.limits import RUN_HARD, RUN_MAX, STALL_ROOM, run_room


def plan(n):
    return Strategy.model_validate(
        {"reason": f"Plan {n}", "steps": [{"id": f"s{n}", "title": "Read", "tool": "browser.read"}]}
    )


def test_replanning_between_real_work_never_runs_out():
    state = AdaptiveState()
    for n in range(20):
        state.value["browser_generation"] += 1  # a listing opened since the last plan
        state.revise(plan(n), {"browser.read"})
    assert state.value["revision"] == 20


def test_replanning_with_nothing_done_in_between_is_stopped_with_a_way_on():
    state = AdaptiveState()
    with pytest.raises(ValueError, match="Keep the current plan"):
        for n in range(20):
            state.revise(plan(n), {"browser.read"})
    assert state.value["revision"] < 10


def test_a_run_keeps_going_while_it_gets_somewhere_and_stops_when_it_stalls():
    assert run_room({}) == RUN_MAX
    working = {"automation_steps": 100, "progress_at": 98}
    assert run_room(working) == 98 + STALL_ROOM  # past the old fixed 40
    assert run_room({"automation_steps": 500, "progress_at": 500}) == RUN_HARD
    # A count left over from an earlier run never gives room it did not earn.
    assert run_room({"automation_steps": 0, "progress_at": 90}) == RUN_MAX
