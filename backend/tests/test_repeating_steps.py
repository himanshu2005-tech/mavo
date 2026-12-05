"""A step that says it repeats is done in rounds. A placement scout planned "Read each remaining
pagination page" and "Open each listing detail"; each was closed by its first click, only
"report" was left, and it wrote up 40 of 133 rows knowing six pages were unread."""

import pytest

from mavo.adaptive import AdaptiveState, Decision, Strategy
from mavo.worker_planning import WorkerPlanning

PLAN = {
    "reason": "Cover the portal",
    "steps": [
        {"id": "read_list", "title": "Read the openings list", "tool": "browser.read"},
        {
            "id": "cover_pages",
            "title": "Read each remaining pagination page",
            "tool": "browser.click",
            "depends_on": ["read_list"],
        },
        {
            "id": "open_details",
            "title": "Open each listing detail and capture fields",
            "tool": "browser.click",
            "depends_on": ["cover_pages"],
        },
        {"id": "report", "title": "Report", "tool": "report", "depends_on": ["open_details"]},
    ],
}
TOOLS = {"browser.read", "browser.click", "browser.navigate", "report"}


def run(state, tool, step, n=0, *, readonly=None):
    call = Decision(tool=tool, args={"ref": f"e{n}"}, plan_step=step)
    looks = tool != "browser.click" if readonly is None else readonly
    selected, key = state.begin(call, readonly=looks)
    state.result(call, selected, key, "done")
    return selected


def status(state):
    return {s["id"]: (s["status"], s.get("rounds", 0)) for s in state.value["steps"]}


def test_a_step_for_each_page_stays_open_until_the_agent_moves_on():
    state = AdaptiveState()
    state.revise(Strategy.model_validate(PLAN), TOOLS)
    run(state, "browser.read", "read_list")
    for page in range(2, 8):  # pages 2..7, one click each
        run(state, "browser.click", "cover_pages", page)
        assert status(state)["cover_pages"] == ("waiting", page - 1)
        ready = {s["id"] for s in WorkerPlanning.ready_steps(state)}
        assert ready == {"cover_pages", "open_details"}  # another page, or move on
    run(state, "browser.click", "open_details", 20)
    assert status(state)["cover_pages"][0] == "done"  # moving on closed the paging
    run(state, "browser.navigate", None, 21)  # back to the list: a look, allowed mid-rounds
    run(state, "browser.click", "open_details", 22)
    assert status(state)["open_details"] == ("waiting", 2)
    run(state, "report", "report", readonly=True)  # the write-up closes the last rounds
    assert status(state)["open_details"][0] == "done"
    result = state.finish(
        {"summary": "All 133 rows read", "status": "completed"}, has_evidence=True
    )
    assert result.status == "completed"
    assert all(s["status"] == "done" for s in state.value["steps"])


def test_ready_steps_say_which_step_repeats():
    state = AdaptiveState()
    state.revise(Strategy.model_validate(PLAN), TOOLS)
    run(state, "browser.read", "read_list")
    run(state, "browser.click", "cover_pages", 2)
    cover = next(s for s in WorkerPlanning.ready_steps(state) if s["id"] == "cover_pages")
    assert cover["repeats"] and cover["rounds"] == 1


def test_a_step_that_is_one_change_is_still_one_action():
    plan = {
        "reason": "Fill the form",
        "steps": [
            {"id": "fill", "title": "Fill every field", "tool": "browser.fill"},
            {"id": "report", "title": "Report", "tool": "report", "depends_on": ["fill"]},
        ],
    }
    state = AdaptiveState()
    state.revise(Strategy.model_validate(plan), {"browser.fill", "report"})
    run(state, "browser.fill", "fill", readonly=False)
    assert status(state)["fill"] == ("done", 0)


def test_a_step_with_no_round_yet_cannot_be_skipped():
    state = AdaptiveState()
    state.revise(Strategy.model_validate(PLAN), TOOLS)
    run(state, "browser.read", "read_list")
    with pytest.raises(ValueError):
        run(state, "browser.click", "open_details", 9)


def test_a_step_retitled_mid_way_keeps_its_rounds():
    """The scout replanned "Open each listing detail" as "one detail page per bounded round"."""
    state = AdaptiveState()
    state.revise(Strategy.model_validate(PLAN), TOOLS)
    run(state, "browser.read", "read_list")
    run(state, "browser.click", "cover_pages", 2)
    run(state, "browser.click", "open_details", 3)
    step = next(s for s in state.value["steps"] if s["id"] == "open_details")
    step["title"] = "Open one listing detail"
    run(state, "browser.click", "open_details", 4)
    assert status(state)["open_details"] == ("waiting", 2)


def test_going_back_under_a_finished_step_is_a_look_when_only_the_write_up_is_left():
    state = AdaptiveState()
    state.revise(Strategy.model_validate(PLAN), TOOLS)
    run(state, "browser.read", "read_list")
    run(state, "browser.click", "cover_pages", 2)
    run(state, "browser.click", "open_details", 3)
    next(s for s in state.value["steps"] if s["id"] == "open_details")["status"] = "done"
    assert run(state, "browser.navigate", "open_details", 5) is None  # allowed, closes nothing
    with pytest.raises(ValueError):
        run(state, "browser.click", "open_details", 6)  # a click is not a look


def test_going_back_to_the_list_after_each_listing_is_not_a_repeat():
    """The same "back to jobs" after each opened listing: the page changed in between."""
    state = AdaptiveState()
    state.revise(Strategy.model_validate(PLAN), TOOLS)
    run(state, "browser.read", "read_list")
    run(state, "browser.click", "cover_pages", 2)
    for n in range(5):
        run(state, "browser.click", "open_details", 10 + n)
        call = Decision(tool="browser.navigate", args={"goal": "back to jobs"})
        selected, key = state.begin(call, readonly=True)
        state.result(call, selected, key, "done")
    same = Decision(tool="browser.navigate", args={"goal": "back to jobs"})
    for _ in range(3):  # with nothing changing in between it is still a loop
        selected, key = state.begin(same, readonly=True)
        state.result(same, selected, key, "waiting")
    with pytest.raises(ValueError, match="Repeated identical"):
        state.begin(same, readonly=True)


PAGES = {
    "reason": "Page by page",
    "steps": [
        {"id": "read1", "title": "Read page 1", "tool": "browser.read"},
        {"id": "page2", "title": "Go to page 2", "tool": "browser.click", "depends_on": ["read1"]},
        {"id": "read2", "title": "Read page 2", "tool": "browser.read", "depends_on": ["page2"]},
        {"id": "page3", "title": "Go to page 3", "tool": "browser.click", "depends_on": ["read2"]},
        {"id": "read3", "title": "Read page 3", "tool": "browser.read", "depends_on": ["page3"]},
        {"id": "report", "title": "Report", "tool": "report", "depends_on": ["read3"]},
    ],
}


def test_a_page_read_under_a_finished_steps_name_still_counts_as_the_ready_read():
    """The scout clicked to the next page and read it under the previous read's name; the ready
    read stayed open and its next click was refused twice, failing a run that had read the page."""
    state = AdaptiveState()
    state.revise(Strategy.model_validate(PAGES), TOOLS)
    run(state, "browser.read", "read1", 1)
    run(state, "browser.click", "page2", 2)
    assert run(state, "browser.read", "read1", 3)["id"] == "read2"  # stale label: the ready read
    assert run(state, "browser.click", "page2", 4)["id"] == "page3"  # stale label: the ready click
    assert run(state, "browser.read", "nowhere", 5)["id"] == "read3"  # unknown label: same
    assert status(state)["read3"][0] == "done"


def test_a_label_for_a_step_not_ready_yet_is_still_refused():
    state = AdaptiveState()
    state.revise(Strategy.model_validate(PAGES), TOOLS)
    run(state, "browser.read", "read1", 1)
    with pytest.raises(ValueError):  # page3 is unfinished and waits for read2: no skipping
        state.begin(Decision(tool="browser.click", args={"ref": "e9"}, plan_step="page3"))
