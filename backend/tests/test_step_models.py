"""A cheaper model for simple steps (step_models.py): which turns may use it, and how a model
connection keeps it."""

from mavo.adaptive import AdaptiveState, Strategy
from mavo.step_models import model_for_turn, rewrites_plan, simple_turn
from tests.test_api import create_route

PLAN = [
    {"id": "open", "tool": "browser.open", "status": "done", "depends_on": []},
    {"id": "pages", "tool": "browser.read", "status": "waiting", "depends_on": ["open"]},
    {"id": "report", "tool": "report", "status": "waiting", "depends_on": ["pages"]},
]
READY = [{"id": "pages", "tool": "browser.read"}]


def test_more_reads_of_a_plan_under_way_are_simple():
    assert simple_turn(PLAN, READY)
    assert model_for_turn("cheap/model", "own/model", PLAN, READY) == "cheap/model"


def test_planning_changes_failures_and_the_write_up_stay_on_the_agents_own_model():
    fresh = [{**s, "status": "waiting"} for s in PLAN]
    assert not simple_turn(fresh, [{"id": "open", "tool": "browser.open"}]), "making the plan"
    assert not simple_turn(PLAN, [{"id": "report", "tool": "report"}]), "the write-up"
    assert not simple_turn(PLAN, [{"id": "apply", "tool": "browser.fill"}]), "a change"
    assert not simple_turn(PLAN, [{"id": "go", "tool": "browser.click"}]), "a click not a round"
    failed = [PLAN[0], {**PLAN[1], "status": "blocked"}, PLAN[2]]
    assert not simple_turn(failed, READY), "after something failed"
    assert model_for_turn("", "own/model", PLAN, READY) == "own/model", "off unless chosen"
    assert model_for_turn("cheap", "own", PLAN, READY, writing_up=True) == "own"


def test_another_round_of_a_page_turn_already_done_is_simple():
    turning = {"id": "next", "tool": "browser.click", "status": "waiting", "rounds": 2}
    plan = [PLAN[0], {**turning, "title": "Open each next page", "depends_on": ["open"]}]
    assert simple_turn(plan, [{"id": "next", "tool": "browser.click", "repeats": True}])


def test_a_connection_keeps_its_cheaper_model_until_it_is_switched_off(client, auth):
    route = create_route(client, auth)
    assert route["step_model"] is None
    url = f"/api/v1/routes/{route['id']}"
    saved = client.patch(url, headers=auth, json={"step_model": " alibaba/qwen3.7-flash "})
    assert saved.status_code == 200 and saved.json()["step_model"] == "alibaba/qwen3.7-flash"
    listed = client.get("/api/v1/routes", headers=auth).json()
    assert listed[0]["step_model"] == "alibaba/qwen3.7-flash"
    assert client.patch(url, headers=auth, json={"name": "Renamed"}).json()["step_model"]
    off = client.patch(url, headers=auth, json={"step_model": ""})
    assert off.json()["step_model"] is None
    same = client.patch(url, headers=auth, json={"step_model": route["model"]})
    assert same.json()["step_model"] is None, "the same model is no cheaper model"


def test_the_next_of_a_run_of_page_turn_steps_is_simple():
    # Placement Scout's plan listed "Open page 2 ... 7 of the pending list" as their own steps.
    def page(n, status, after):
        title = f"Open page {n} of the pending list"
        return {
            "id": f"page{n}",
            "tool": "browser.click",
            "title": title,
            "status": status,
            "depends_on": [after],
        }

    plan = [PLAN[0], page(2, "done", "open"), page(3, "waiting", "page2")]
    assert simple_turn(plan, [{"id": "page3", "tool": "browser.click"}])
    first = [PLAN[0], page(2, "waiting", "open")]
    assert not simple_turn(first, [{"id": "page2", "tool": "browser.click"}]), "the first turn"
    other = {**page(3, "waiting", "page2"), "title": "Click Apply on the first posting"}
    assert not simple_turn(
        [PLAN[0], page(2, "done", "open"), other], [{"id": "page3", "tool": "browser.click"}]
    ), "not a page turn"


STEPS = [
    {
        "id": "open_eligible",
        "title": "Open the Eligible Jobs list",
        "tool": "browser.open",
        "depends_on": [],
        "status": "done",
    },
    {
        "id": "read_page1",
        "title": "Read page 1",
        "tool": "browser.read",
        "depends_on": ["open_eligible"],
        "status": "done",
    },
    {
        "id": "read_applied",
        "title": "Read the Applied Jobs view",
        "tool": "browser.read",
        "depends_on": ["read_page1"],
        "status": "waiting",
    },
    {
        "id": "report",
        "title": "Compile the report",
        "tool": "report",
        "depends_on": ["read_applied"],
        "status": "waiting",
    },
]
ALLOWED = {"browser.open", "browser.read", "browser.click"}


def test_a_cheaper_reply_may_mark_progress_but_not_change_course():
    state = AdaptiveState({"steps": STEPS, "revision": 1})
    same = Strategy.model_validate(
        {
            "reason": "Page 1 is read.",
            "steps": [{k: s[k] for k in ("id", "title", "tool", "depends_on")} for s in STEPS],
        }
    )
    assert not rewrites_plan(state, same, ALLOWED)
    # Run 3's cheaper turn: everything left cut to one look at the Applied Jobs view.
    cut = Strategy.model_validate(
        {
            "reason": "Next, the Applied list.",
            "steps": [
                {
                    "id": "read_applied",
                    "title": "Open and read the Applied Jobs view",
                    "tool": "browser.open",
                    "depends_on": [],
                }
            ],
        }
    )
    assert rewrites_plan(state, cut, ALLOWED)
    assert state.value["revision"] == 1 and state.value["steps"] == STEPS, "nothing changed"
    assert not rewrites_plan(state, None, ALLOWED)
