"""Openings read off a jobs table are listings, and each links to the page Mavo opened for it.

A placement scout found the five openings still open for applications and opened every one. Four
were dropped as unsupported because it labelled each row "Jobs - Open rows"
rather than by the job, and its own links reused one listing's address for four others."""

from datetime import timedelta

from mavo.database import utcnow
from mavo.outcomes import honest_links, verify_sources
from tests.test_found_pages import add

LIST = "https://placements.example.com/jobs?sort=applyBy"
ZF = "https://placements.example.com/jobs/details?jid=17088&juuid=aaa"
EDU = "https://placements.example.com/jobs/details?jid=17070&juuid=bbb"
CRM = "https://placements.example.com/jobs/details?jid=17089&juuid=ccc"
TABLE = """PAGE {url} · Jobs
HEADINGS: Jobs
TABLE 1 (3 rows): Title | Salary | Apply Before | Status
  1. ZFunds Ltd ZFunds Ltd : Hiring for 2027 POB | 8L Full Time | 30 Nov 2026 | Open
  2. Edu-versity Edu-versity is hiring BDA role for 2027 pob | 6L | 28 Nov 2026 | Open
  3. Recruit CRM Recruit CRM - Product & Success Associate - 2027 | 9L | 29 Nov 2026 | Open
"""


def detail(url, heading):
    return {"url": url, "view": f"PAGE {url} · Job Details\nHEADINGS: {heading} | Hiring Process"}


def row(text):
    return {"kind": "listing", "url": LIST, "quote": text, "title": "Jobs - Open rows"}


def seeded(client):
    runtime = client.app.state.crew_runtime
    since = utcnow() - timedelta(minutes=1)
    session = runtime.factory()
    from tests.test_crew_v2 import seed

    worker = seed(session)
    worker.permissions = [*worker.permissions, "action:browser.read"]
    add(session, worker.id, "browser.read", {"url": LIST, "view": TABLE.format(url=LIST)})
    add(session, worker.id, "browser.click", {"url": ZF, "title": "Job Details"})
    add(session, worker.id, "browser.read", detail(ZF, "ZFunds Ltd : Hiring for 2027 POB"))
    add(
        session,
        worker.id,
        "browser.read",
        detail(EDU, "Edu-versity is hiring BDA role for 2027 pob"),
    )
    add(
        session,
        worker.id,
        "browser.read",
        detail(CRM, "Recruit CRM - Product & Success Associate - 2027"),
    )
    session.commit()
    return session, worker, since


EVIDENCE = [
    row("ZFunds Ltd ZFunds Ltd : Hiring for 2027 POB | 8L Full Time | 30 Nov 2026 | Open"),
    row("Edu-versity Edu-versity is hiring BDA role for 2027 pob | 6L | 28 Nov 2026 | Open"),
    row("Recruit CRM Recruit CRM - Product & Success Associate - 2027 | 9L | 29 Nov 2026 | Open"),
]


def test_rows_off_the_jobs_table_are_kept_by_their_own_text_and_linked_to_their_pages(client):
    session, worker, since = seeded(client)
    try:
        checked = verify_sources(session, worker.id, since, EVIDENCE, require_listings=True)
        assert checked["rejected_evidence_count"] == 0
        assert [e["listing_url"] for e in checked["evidence"]] == [ZF, EDU, CRM]
        assert checked["evidence"][0]["title"].startswith("ZFunds Ltd")
    finally:
        session.close()


def test_a_row_that_is_not_on_any_page_is_still_rejected(client):
    session, worker, since = seeded(client)
    try:
        made_up = row("Nimbus Labs Nimbus Labs : SDE Intern 2027 | 12L | 1 Dec 2026 | Open")
        checked = verify_sources(session, worker.id, since, [made_up], require_listings=True)
        assert checked["rejected_evidence_count"] == 1 and not checked["evidence"]
    finally:
        session.close()


def test_made_up_and_swapped_links_become_each_listings_own_page(client):
    session, worker, since = seeded(client)
    try:
        checked = verify_sources(session, worker.id, since, EVIDENCE, require_listings=True)
        report = "\n".join(
            [
                rf"\item ZFunds Ltd : Hiring for 2027 POB \href{{{EDU}}}{{Listing}}",
                r"\item Recruit CRM - Product \& Success Associate - 2027 "
                r"\href{https://placements.example.com/jobs/details?jid=17068&juuid=bbb}{Listing}",
                r"\item Someone else \href{https://placements.example.com/jobs/details?jid=1}{Listing}",
                r"\item Elsewhere \href{https://news.example.org/a}{story}",
            ]
        )
        lines = honest_links(session, worker.id, since, report, checked["evidence"]).splitlines()
        assert ZF in lines[0] and EDU not in lines[0]  # another listing's real page: swapped
        assert CRM in lines[1]  # a page it never had: the named listing's own page
        assert "href" not in lines[2] and lines[2].endswith("Listing")  # unknown: link dropped
        assert "https://news.example.org/a" in lines[3]  # another site: left alone
    finally:
        session.close()


def test_a_row_copied_without_its_cell_bars_is_still_the_row():
    from mavo.outcomes import quoted_in

    page = "ZFunds Ltd.! ZFunds Ltd : Hiring for 2027 POB | 8L Full Time | — | 30 Nov 2026 | Open"
    assert quoted_in("ZFunds Ltd ZFunds Ltd Hiring for 2027 POB 8L Full Time 30 Nov 2026", page)
    assert not quoted_in("ZFunds Ltd Hiring for 2027 POB 9L Full Time 30 Nov 2026", page)  # 9L
    assert not quoted_in("ZFunds Ltd ZFunds Ltd Hiring 2027 POB 8L Full Time", page)  # skipped


def test_a_wrong_job_number_or_a_coverage_note_does_not_sink_a_real_row(client):
    session, worker, since = seeded(client)
    try:
        tagged = {**EVIDENCE[0], "listing_id": "17070"}  # another listing's number
        note = {"kind": "source", "url": LIST, "quote": "TABLE 1 (3 rows): Title | Salary"}
        made_up = {"kind": "source", "url": LIST, "quote": "There are 40 new jobs listed today"}
        checked = verify_sources(session, worker.id, since, [tagged, note], require_listings=True)
        assert checked["rejected_evidence_count"] == 0 and len(checked["evidence"]) == 1
        assert checked["evidence"][0]["listing_id"] is None
        checked = verify_sources(session, worker.id, since, [made_up], require_listings=True)
        assert checked["rejected_evidence_count"] == 1
    finally:
        session.close()
