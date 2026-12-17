"""A member finishes when what is left is settled, never loops on a known refusal (a meeting agent
whose busy-slot booking Mavo refused was refused finishing 41 times, then failed after 46 calls)."""

import pytest

from mavo.adaptive import Strategy
from tests.test_plan_progress import checkpoint
from tests.test_worker_planning import bare_planner, strategy


def booked_then_replied(booking: str):
    planner = bare_planner()
    planner.save = lambda: None
    planner.state.revise(
        Strategy.model_validate(strategy("calendar.create", "gmail.send")),
        {"calendar.create", "gmail.send", "report"},
    )
    first, second = planner.state.value["steps"]
    first["status"] = "blocked"  # Mavo refused it: the slot is busy
    second["status"] = "proposed"  # the reply asking for another time, held for the checker
    planner.state.value["writes"] = {"booking": booking, "reply": "proposed"}
    return planner


@pytest.mark.parametrize("booking", ["refused", "failed"])
def test_a_refused_change_is_settled_and_the_held_reply_goes_to_review(booking):
    planner = booked_then_replied(booking)
    planner.conclude(checkpoint(final=True))
    assert planner.state.value["outcome"] == "awaiting_review"


def test_a_change_with_an_unknown_outcome_still_blocks_finishing():
    planner = booked_then_replied("unknown")
    with pytest.raises(ValueError, match="unresolved"):
        planner.conclude(checkpoint(final=True))


def test_finishing_twice_with_nothing_done_between_ends_as_partial():
    planner = bare_planner()
    planner.save = lambda: None
    planner.state.revise(
        Strategy.model_validate(strategy("calendar.search", "gmail.send")),
        {"calendar.search", "gmail.send", "report"},
    )
    planner.state.value["steps"][0]["status"] = "done"
    with pytest.raises(ValueError, match="finish again"):
        planner.conclude(checkpoint(final=True))
    planner.conclude(checkpoint(final=True))  # the same, with no progress between
    assert planner.state.value["outcome"] == "partial"
    assert planner.state.value["steps"][1]["status"] == "skipped"


def test_a_refused_finish_after_progress_is_refused_again_once():
    planner = bare_planner()
    planner.save = lambda: None
    planner.state.revise(
        Strategy.model_validate(strategy("calendar.search", "calendar.get", "gmail.send")),
        {"calendar.search", "calendar.get", "gmail.send", "report"},
    )
    with pytest.raises(ValueError):
        planner.conclude(checkpoint(final=True))
    planner.state.value["steps"][0]["status"] = "done"  # it did something
    with pytest.raises(ValueError):
        planner.conclude(checkpoint(final=True))
