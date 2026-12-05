"""What goes on when a browsing agent's own summary cannot be checked against its pages: the
rows Mavo's browser read (facts from the page), else the pages it opened, never nothing."""

from datetime import timedelta
from uuid import uuid4

from mavo.database import ActionRequest, utcnow
from mavo.found_pages import pages_opened, rows_read

PAGE = """PAGE https://placements.example.com/jobs?page={n} · Jobs
HEADINGS: Jobs
TABLE 1 (2 rows): Title | Stipend | Apply Before | Status [ref=e37]
  1. C-DOT Paid internship 2027 | 50K Per Month | 30 Nov 2026 | Open For Applications [ref=e38]
  2. Acme {n} Intern | 20K Per Month | 1 Dec 2026 | Open For Applications [ref=e39]
"""


def add(session, worker, operation, result):
    session.add(
        ActionRequest(
            crew_id=worker,
            account_subject="local",
            operation=operation,
            arguments={},
            fingerprint=uuid4().hex,
            status="completed",
            result=result,
        )
    )


def test_a_scout_whose_summary_failed_the_check_hands_on_the_rows_it_read(client):
    """A placement scout read seven pages of jobs, its summary failed the check, and only the
    page titles ("Jobs") went on: the person was told nothing could be reported."""
    runtime = client.app.state.crew_runtime
    since = utcnow() - timedelta(minutes=1)
    with runtime.factory() as session:
        from tests.test_crew_v2 import seed

        worker = seed(session).id
        for n in (1, 2):
            url = f"https://placements.example.com/jobs?page={n}"
            add(session, worker, "browser.open", {"url": url, "title": "Jobs"})
            add(session, worker, "browser.read", {"url": url, "view": PAGE.format(n=n)})
        add(
            session,
            worker,
            "browser.open",
            {"url": "https://x.example.com", "title": "404: Page not found"},
        )
        session.commit()
        rows = rows_read(session, worker, since)
        pages = pages_opened(session, worker, since)
    assert "Columns: Title | Stipend | Apply Before | Status" in rows
    assert rows.count("C-DOT Paid internship 2027") == 1  # the same row on two pages: once
    assert "Acme 1 Intern" in rows and "Acme 2 Intern" in rows
    assert "[ref=" not in rows  # the page's internal handles are not part of the facts
    assert [p["title"] for p in pages] == ["Jobs", "Jobs"]  # error pages are left out


def test_the_room_to_work_is_estimated_from_the_agents_own_plan():
    """No fixed small budget: a long plan gets room for its remaining steps, a short one stays
    short, and a runaway still stops."""
    from mavo.limits import RUN_HARD, STALL_MAX, STALL_ROOM, run_room, stall_room

    assert stall_room({}) == STALL_ROOM  # no plan: the usual allowance
    assert stall_room({"plan_left": 2}) == STALL_ROOM  # a short job stays short
    assert stall_room({"plan_left": 8}) == 28  # about three calls a step still to do
    assert stall_room({"plan_left": 50}) == STALL_MAX  # never more than this without progress
    assert run_room({"automation_steps": 30, "progress_at": 30, "plan_left": 8}) == 58
    assert run_room({"automation_steps": 999, "progress_at": 999}) == RUN_HARD


def test_page_turn_clicks_are_not_changes_but_a_form_or_apply_click_is():
    """A placement scout clicked through ten pages of jobs; its reviewer asked for a fix and the
    fix was refused as unsafe to redo. Turning pages changes nothing; anything else might."""
    from mavo.tasks import page_turn

    jobs = "https://placements.example.com/jobs?sort=applyBy&page=9"
    assert page_turn(jobs, "https://placements.example.com/jobs?sort=applyBy&page=10")
    assert page_turn("https://x.example.com/list", "https://x.example.com/list?offset=20")
    assert not page_turn(jobs, "https://placements.example.com/jobs/123/apply")
    assert not page_turn(jobs, "https://placements.example.com/jobs?sort=other&page=10")
    assert not page_turn(jobs, jobs)


def test_a_slipped_reply_hands_on_every_row_read_this_run_not_only_this_attempt():
    """A placement scout read five pages, one reply came back malformed ("find": ""), and the
    run failed with nothing; its retry failed before reading again and those pages were lost.
    A slip of either kind hands on the rows read since the run began."""
    import asyncio
    from types import SimpleNamespace

    from mavo.tasks import BAD_REPLY, PLAN_SLIP, TaskRunner, slipped

    assert slipped(f"The model {BAD_REPLY} (actions.1.field: string_too_short).")
    assert slipped(f"The agent {PLAN_SLIP} after two repairs.")
    assert not slipped("The agent was stopped.") and not slipped(None)

    run_began = (utcnow() - timedelta(minutes=5)).replace(tzinfo=None)  # as SQLite gives it
    asked = []
    runner = TaskRunner.__new__(TaskRunner)
    runner.status_of = lambda run_id: "running"
    runner.began = lambda run_id: run_began
    runner.turns_since = lambda crew_id, since: 0
    runner.crew_state = lambda crew_id: SimpleNamespace(
        running=True, state="error", soon=False, error=f"The model {BAD_REPLY}."
    )
    runner.rows_instead = lambda crew_id, since: asked.append(since) or "ROWS READ ..."
    assert asyncio.run(runner.drive("run", None, None, "worker", 10)) == "ROWS READ ..."
    assert asked[0].replace(tzinfo=None) == run_began
