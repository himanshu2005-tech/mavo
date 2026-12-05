"""Show me once (show_me.py): the person walks the site in Mavo's browser and marks the lists to
read; those lists become the agent's route, read in full on every run after."""

import asyncio
from types import SimpleNamespace

import pytest

from mavo import show_me

JOBS = "https://placements.example.com/jobs?view=eligible"
APPLIED = "https://placements.example.com/jobs?view=applied"


class Page:
    def __init__(self, url, title):
        self.url, self._title = url, title

    def is_closed(self):
        return False

    async def title(self):
        return self._title


def browser(*pages):
    """Mavo's own browser with these tabs, the last one newest (as a person opens them)."""
    return SimpleNamespace(user_window_port=None, context=SimpleNamespace(pages=list(pages)))


def test_the_pages_shown_are_followed_and_the_marked_lists_are_kept_without_page_numbers():
    show_me.start("crew-1", "https://placements.example.com")
    desktop = browser(Page("https://placements.example.com/home", "Home"))
    asyncio.run(show_me.look("crew-1", desktop))
    desktop.context.pages = [Page(JOBS + "&page=3", "Jobs")]
    state = asyncio.run(show_me.mark("crew-1", desktop))
    assert [m["url"] for m in state["marked"]] == [JOBS]  # the view, not its third page
    desktop.context.pages = [Page(APPLIED, "Applied jobs")]
    asyncio.run(show_me.mark("crew-1", desktop))
    asyncio.run(show_me.mark("crew-1", desktop))  # pressed twice: kept once
    state = asyncio.run(show_me.look("crew-1", desktop))
    assert [m["url"] for m in state["marked"]] == [JOBS, APPLIED]
    assert [v["url"] for v in state["visited"]] == [
        "https://placements.example.com/home",
        JOBS + "&page=3",
        APPLIED,
    ]
    assert [m["url"] for m in show_me.unmark("crew-1", JOBS)["marked"]] == [APPLIED]


def test_marking_needs_a_showing_and_an_open_page():
    show_me.RECORDINGS.pop("nobody", None)
    with pytest.raises(ValueError):
        asyncio.run(show_me.mark("nobody", browser()))
    show_me.start("crew-2", "https://placements.example.com")
    with pytest.raises(ValueError):
        asyncio.run(show_me.mark("crew-2", browser()))  # no page open


def test_the_route_is_kept_by_the_job_and_comes_first_for_the_collector():
    rows = {}

    class Session:
        def get(self, model, key):
            return rows.get(key)

        def add(self, row):
            rows[row.key] = row

    crew = SimpleNamespace(responsibilities="Every 5 hours read my placements portal jobs")
    recording = {
        "marked": [{"url": JOBS, "title": "Jobs"}, {"url": APPLIED, "title": "Applied"}],
        "visited": [{"url": JOBS}],
    }
    saved = show_me.save(Session(), crew, recording)
    assert saved["lists"] == [JOBS, APPLIED]
    assert show_me.shown_lists(Session(), [crew.responsibilities]) == [JOBS, APPLIED]
    assert show_me.shown_lists(Session(), ["Another job"]) == []
