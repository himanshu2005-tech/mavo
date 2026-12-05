"""A cheaper model for an agent's simple steps (optional, chosen per model connection).

Most of a long browsing job is the same small decision again: the plan is made, the page was
read, open or read the next one. Those turns may go to a cheaper model the person chose for
that model connection (Settings, Models), on the same provider and key. Everything that needs
judgment stays on the agent's own model: the first turn (making the plan), any turn after
something failed, any turn that could change something (a fill, a send, a click that is not
the next page turn after one already done), the write-up, every repair of a reply that did
not fit, and any turn where the cheaper model's reply would rewrite the plan.
"""

from __future__ import annotations

import re
from copy import deepcopy

from mavo.adaptive import LOOK_TOOLS, in_rounds


def setting_key(route_id: str) -> str:
    """Where a model connection's cheaper model is kept (a workspace setting; absent: off)."""
    return f"step-model:{route_id}"


def cheaper_model(session, route) -> str:
    from mavo.database import WorkspaceSetting

    saved = session.get(WorkspaceSetting, setting_key(route.id)) if route else None
    return str(((saved.value or {}).get("model") if saved else "") or "").strip()


PAGE_TURNS = {"browser.click", "browser.press"}


def same_but_number(a: str, b: str) -> bool:
    """'Open page 3 of the pending list' and 'Open page 2 of the pending list'."""
    def bare(text):
        return re.sub(r"\d+", "#", (text or "").strip().lower())

    return bool(re.search(r"\d", a or "")) and bare(a) == bare(b) and a != b


def next_page_turn(step: dict, by_id: dict) -> bool:
    """A page turn planned as its own step ("page3" after "page2"): the same click, one page on,
    straight after the same click already done. A scout's plan listed pages 2 to 7 that way,
    and every one went to the agent's own model, which only knew a repeating step's rounds."""
    if step.get("tool") not in PAGE_TURNS:
        return False
    return any(
        (before := by_id.get(d)) is not None
        and before.get("status") == "done"
        and before.get("tool") == step.get("tool")
        and same_but_number(step.get("title", ""), before.get("title", ""))
        for d in step.get("depends_on") or []
    )


def simple_turn(steps: list[dict], ready: list[dict]) -> bool:
    """Is the next turn only more of what the plan already does? Some step is done (the plan
    was made and has started), nothing failed, and every ready step is a look, another round
    of a page turn that has already run, or the next of a run of page-turn steps."""
    if not steps or not ready or not any(s.get("status") == "done" or in_rounds(s) for s in steps):
        return False
    if any(s.get("status") in {"blocked", "failed"} for s in steps):
        return False
    by_id = {s.get("id"): s for s in steps}
    return all(
        r.get("tool") in LOOK_TOOLS
        or (r.get("repeats") and in_rounds(by_id.get(r.get("id"), {})))
        or next_page_turn(by_id.get(r.get("id"), {}), by_id)
        for r in ready
    )


def rewrites_plan(state, strategy, allowed, *, reporting=False) -> bool:
    """Would this reply's plan replace the plan rather than mark progress on it? A simple turn
    carries the plan on; changing course is judgment, so it goes to the agent's own model. A
    scout's cheaper turn cut its plan to one look at the Applied Jobs view, the rest of the run
    followed that, and the open postings on pages 2 to 7 of the eligible list went unread."""
    if strategy is None or state is None:
        return False
    from mavo.adaptive import AdaptiveState
    from mavo.worker_planning import WorkerPlanning

    candidate = AdaptiveState(deepcopy(state.value))
    try:
        WorkerPlanning.replace_strategy(candidate, strategy, set(allowed), reporting=reporting)
    except ValueError:
        return False  # refused anyway, as for any reply; its repair goes to the agent's model
    return candidate.value.get("revision") != state.value.get("revision")


def model_for_turn(cheaper: str, route_model: str, steps, ready, *, writing_up=False) -> str:
    """The model this turn goes to: the connection's own, or the cheaper one chosen for it,
    for a simple turn."""
    if not cheaper or cheaper == route_model or writing_up:
        return route_model
    return cheaper if simple_turn(steps or [], ready or []) else route_model
