"""Collect, structure, write (collect.py): every page read by code, the open listings opened,
then one report from all of it. A placement scout driven click by click by a small model
stopped at 40 of 133 rows, swapped links, and had a correct answer withheld."""

import asyncio
import json
from types import SimpleNamespace

import mavo.collect
from mavo.collect import Collector, collect, plain_report, record_key, start_urls, write

mavo.collect.PAUSE = 0  # the fake portal never shows a page half-changed
START = "https://placements.example.com/jobs?view=eligible"
JOBS = {
    1: [
        ("C-DOT", "Paid internship 2027", "Open For Applications"),
        ("Movidu", "Business Development", "Closed For Applications"),
        ("ZFunds", "Hiring for 2027 POB", "Open For Applications"),
    ],
    2: [
        ("EPAM", "Engineer 8.5L", "In Progress"),
        ("Kinaxis", "Internship BTech 2027", "Open For Applications"),
    ],
    3: [("Sundaram", "Junior Data Scientist", "Completed With Hiring")],
}


def detail_url(company):
    return f"https://placements.example.com/jobs/details?jid={abs(hash(company)) % 100000}"


class Site:
    """A portal whose rows open their job page when clicked (no links), three pages long."""

    def __init__(self, jobs=JOBS, lag=False):
        self.jobs, self.page, self.at, self.log = jobs, 1, None, []
        self.lag, self.stale = lag, None  # lag: the last table is still shown once after a move

    def act(self, op, args):
        self.log.append((op, args))
        if op in {"browser.open", "browser.navigate"} and self.lag and self.at is None:
            self.stale = self.list_read()
        if op == "browser.open":
            if args["url"] == START:
                self.page, self.at = 1, None
            else:
                self.at = next(
                    c
                    for rows in self.jobs.values()
                    for c, *_ in rows
                    if detail_url(c) == args["url"]
                )
            return {"url": args["url"]}
        if op == "browser.navigate":
            number = int(args["goal"].split()[-1])
            if self.at is None and number in self.jobs:
                self.page = number
                return {"navigation": {"reached": True}}
            return {"navigation": {"reached": False}}
        if op == "browser.click":
            page, index = divmod(int(args["ref"][1:]), 1000)
            self.at = self.jobs[page][index][0]
            return {"url": detail_url(self.at)}
        if op == "browser.read":
            if self.at:
                role = next(r for rows in self.jobs.values() for c, r, _ in rows if c == self.at)
                url = detail_url(self.at)
                return {
                    "url": url,
                    "title": "Job Details",
                    "view": f"PAGE {url}\nHEADINGS: {self.at} - {role} | Hiring Process",
                    "text": f"{self.at} {role}. Eligibility: BTech 2027. " + "Details. " * 40,
                }
            if self.stale is not None:
                stale, self.stale = self.stale, None
                return stale
            return self.list_read()
        raise AssertionError(op)

    def list_read(self):
        rows = self.jobs[self.page]
        details = [
            {"ref": f"e{self.page * 1000 + i}", "cells": [{"text": f"{c} {r}"}, {"text": s}]}
            for i, (c, r, s) in enumerate(rows)
        ]
        return {
            "url": f"{START}&page={self.page}",
            "title": "Jobs",
            "tables": [
                {
                    "ref": "t1",
                    "headers": ["Title", "Status"],
                    "row_details": details,
                    "total_rows": len(details),
                    "matched_rows": len(details),
                }
            ],
            "elements": [],
            "text": "Jobs",
            "view": "PAGE jobs\nHEADINGS: Jobs",
        }


def runner_for(site):
    thoughts = []

    class Actions:
        def propose(self, draft, crew_id, generation, key):
            return {"id": json.dumps([draft.operation, draft.arguments])}

        async def maybe_execute(self, action_id):
            op, args = json.loads(action_id)
            return {"status": "completed", "result": site.act(op, args)}

    runner = SimpleNamespace(
        runtime=SimpleNamespace(actions=Actions()),
        add_thought=lambda run_id, step_id, t: thoughts.append(t),
        change=lambda *a, **k: None,
    )
    return runner, thoughts


def run_collect(site, previous=None):
    runner, thoughts = runner_for(site)
    collector = Collector(runner, "run", "scout", "worker", 1)
    return asyncio.run(collect(collector, [START], previous or {})), thoughts


def test_every_page_is_read_and_each_open_listing_gets_its_own_page():
    site = Site()
    result, thoughts = run_collect(site)
    assert [p["n"] for p in result["pages"]] == [1, 2, 3] and result["complete"]
    assert len(result["records"]) == 6
    opened = {r["columns"]["Title"]: r for r in result["records"] if r.get("details")}
    assert set(opened) == {
        "C-DOT Paid internship 2027",
        "ZFunds Hiring for 2027 POB",
        "Kinaxis Internship BTech 2027",
    }  # closed and in-progress left shut
    for title, record in opened.items():
        assert record["link"] == detail_url(title.split()[0])  # its own page, never another's
        assert record["page_heading"].startswith(title.split()[0])
    reads = [t for t in thoughts if t["tool"] == "browser.read"]
    assert [t["about"] for t in reads] == ["Jobs · page 1", "Jobs · page 2", "Jobs · page 3"]


def test_the_next_check_reports_only_what_is_new_and_does_not_reopen_known_pages():
    first, _ = run_collect(Site())
    previous = {
        r["key"]: {
            "link": r.get("link"),
            "details": r.get("details"),
            "page_heading": r.get("page_heading"),
        }
        for r in first["records"]
    }
    jobs = {**JOBS, 3: [*JOBS[3], ("Recruit CRM", "Success Associate", "Open For Applications")]}
    site = Site(jobs)
    second, _ = run_collect(site, previous)
    new = [r for r in second["records"] if r["new"]]
    assert [r["columns"]["Title"] for r in new] == ["Recruit CRM Success Associate"]
    clicked = [a for op, a in site.log if op == "browser.click"]
    assert len(clicked) == 1  # only the new listing is opened; the others' pages are known
    report = plain_report(second)
    assert report.startswith(r"\textbf{1 new}") and "Recruit CRM" in report


def test_a_writer_that_invents_a_link_is_replaced_by_the_plain_report():
    result, _ = run_collect(Site())
    route = SimpleNamespace(provider="p", model="m", credential_id=None)

    async def inventing(*_):
        return r"\textbf{3 open}. \href{https://placements.example.com/jobs/details?jid=1}{Open}"

    async def honest(*_):
        link = next(r["link"] for r in result["records"] if r.get("link"))
        return rf"\textbf{{3 open}} roles on the portal. C-DOT \href{{{link}}}{{Open}}"

    assert asyncio.run(write(inventing, route, "Report open jobs", result)) == plain_report(result)
    assert asyncio.run(write(honest, route, "Report open jobs", result)).startswith(
        r"\textbf{3 open}"
    )


def test_where_it_starts_and_how_a_listing_is_known():
    assert start_urls(["Check placements.haveloc.com every 5 hours"], None) == [
        "https://placements.haveloc.com"
    ]
    assert start_urls(
        ["Read https://a.example.com/jobs?x=1."], "https://a.example.com/jobs?x=1"
    ) == ["https://a.example.com/jobs?x=1"]
    # The same listing whatever its status says: a status change is not a new opening.
    assert record_key(["1", "ZFunds Hiring", "8L", "Open"]) == record_key(
        ["1", "ZFunds Hiring", "8L", "Closed"]
    )


def test_a_list_agent_qualifies_and_a_view_is_kept_without_its_page_number():
    from mavo.collect import applies, list_view

    browse = ["browser.open", "browser.read", "browser.navigate", "browser.click"]
    scout = SimpleNamespace(
        definition={"verification": "deliverable", "actions": browse},
        instructions="Read the whole list of jobs on the portal",
    )
    credits = SimpleNamespace(
        definition={"verification": "source_evidence", "actions": browse},
        instructions="Find the credits left",
    )
    reader = SimpleNamespace(
        definition={"verification": "listings", "actions": browse[:2]}, instructions="Jobs"
    )
    assert applies(scout, "Report every pending job")
    assert not applies(credits, "How many credits are left?")  # one fact, not a list
    assert not applies(reader, "Jobs")  # may not turn pages or open rows
    assert list_view(START + "&page=3") == START


def test_a_page_still_showing_the_last_table_is_read_again_before_it_counts():
    """A portal that is one web app shows the old table for a moment after each move: the first
    read of a new view held the previous one, and C-DOT's row was not found to open."""
    result, _ = run_collect(Site(lag=True))
    assert [p["n"] for p in result["pages"]] == [1, 2, 3] and len(result["records"]) == 6
    assert sum(1 for r in result["records"] if r.get("details")) == 3
    assert not result["problems"]


def test_a_rejected_report_names_what_was_not_in_the_records():
    from mavo.collect import unfaithful_reason

    assert "link" in unfaithful_reason("x https://a.example.com/1", "see https://a.example.com/2")
    assert "9999" in unfaithful_reason("Salary 8L", "3 open, 9999 rupees")


def test_a_count_the_writer_was_given_passes_and_awaiting_a_result_is_not_closed():
    jobs = {
        1: [(f"Co{i}", f"Role {i}", "Closed For Applications") for i in range(68)]
        + [
            ("Kinaxis", "Internship BTech 2027", "Open For Applications"),
            ("Acme", "Analyst 2027", "Awaiting Result"),
        ]
    }
    result, _ = run_collect(Site(jobs))
    acme = next(r for r in result["records"] if r["columns"]["Title"].startswith("Acme"))
    assert not acme["closed"] and not acme["open"]  # kept for the job to judge, not opened
    route = SimpleNamespace(provider="p", model="m", credential_id=None)

    async def counting(model_messages_unused=None, *_):
        return r"\textbf{1 open} for applications; 69 not open were left out."

    written = asyncio.run(write(counting, route, "Report every pending job", result))
    assert written.startswith(r"\textbf{1 open}")  # 69 was given to it, not made up


def test_a_list_is_named_by_its_filters_not_its_page():
    from mavo.collect import view_name

    applied = "https://p.example.com/jobs?sort=applyBy&jobView=applied&page=4"
    assert view_name(applied) == "/jobs sort=applyBy jobView=applied"


def test_an_alert_is_asked_for_on_a_first_check_or_a_new_opening_only():
    from contextlib import contextmanager

    from mavo.collect import announce

    worker = SimpleNamespace(observation={"requested_notification": "an old one"})
    agent = SimpleNamespace(execution={})

    class Session:
        def get(self, model, key):
            return worker if model.__name__ == "CrewInstance" else agent

        def commit(self):
            pass

    @contextmanager
    def factory():
        yield Session()

    runner = SimpleNamespace(factory=factory)
    step = SimpleNamespace(id="scout", agent_id="a1")
    opening = {"new": True, "open": True, "closed": False}
    quiet = {"first_check": False, "records": [{**opening, "new": False}]}
    announce(runner, "run-1", step, "w1", "Nothing new.", quiet)
    assert worker.observation["requested_notification"] is None  # an old request is cleared
    assert agent.execution["task_id"] == "run-1"
    announce(
        runner, "run-2", step, "w1", "1 new opening", {"first_check": False, "records": [opening]}
    )
    assert worker.observation["requested_notification"] == "1 new opening"
    announce(runner, "run-3", step, "w1", "3 open", {"first_check": True, "records": []})
    assert worker.observation["requested_notification"] == "3 open"
