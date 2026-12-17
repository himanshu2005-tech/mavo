"""Where an agent found its answer, remembered by its job rather than by the crew that ran it.

A setup test runs on a private copy of the crew, which is deleted afterwards: the credits page it
found (airouter.in/settings/credits) went with it, and the real crew started from the front page
again, never got past it, and failed. Keyed by the job's own words, the page found by the test is
there for the crew's first real run, and for every run after."""

import hashlib
import re

from mavo.database import WorkspaceSetting, utcnow


def found_key(job: str) -> str:
    words = " ".join(str(job or "").casefold().split())
    return "found_at:" + hashlib.sha256(words.encode()).hexdigest()[:40]


def remember_found(session, job: str, url: str, quote: str) -> dict:
    spot = {"url": url, "quote": quote[:200], "at": utcnow().isoformat()}
    if job.strip():
        row = session.get(WorkspaceSetting, found_key(job))
        if row is None:
            session.add(WorkspaceSetting(key=found_key(job), value=spot))
        else:
            row.value = spot
    return spot


def recall_found(session, job: str) -> dict | None:
    row = session.get(WorkspaceSetting, found_key(job)) if job.strip() else None
    spot = dict(row.value) if row and isinstance(row.value, dict) else None
    return spot if spot and str(spot.get("url") or "").startswith("https://") else None


def pages_opened(session, worker_id: str, since) -> list[dict]:
    """The pages an agent opened this run, as Mavo itself recorded them (title and link from the
    browser, never from the model): facts to hand on when its own write-up could not be checked
    against them. Search pages and errors ("Access Denied") are left out."""
    from sqlalchemy import select

    from mavo.database import ActionRequest

    results = session.scalars(
        select(ActionRequest.result)
        .where(
            ActionRequest.crew_id == worker_id,
            ActionRequest.created_at >= since,
            ActionRequest.operation.in_(["browser.open", "browser.navigate"]),
            ActionRequest.status == "completed",
        )
        .order_by(ActionRequest.created_at)
    ).all()
    seen, pages = set(), []
    for r in results:
        if not isinstance(r, dict):
            continue
        url, title = str(r.get("url") or ""), " ".join(str(r.get("title") or "").split())
        if (
            not url.startswith("https://")
            or url in seen
            or not title
            or "duckduckgo.com" in url
            or title.casefold() in {"access denied", "just a moment...", "403 forbidden"}
            or re.search(r"(404|403|410)|not found|page unavailable|error", title, re.I)
        ):
            continue
        seen.add(url)
        pages.append({"title": title[:160], "url": url[:500]})
    return pages[:15]


# Room for every row of a long list: a placement portal's 7 pages of jobs were 25,000 characters
# of rows, and at 12,000 its agent saw pages 1-3 only, wrote up without the rest, and read them
# again and again.
ROWS_ROOM = 40000


def rows_read(session, worker_id: str, since, limit: int = ROWS_ROOM) -> str:
    """The table rows an agent's browser read this run, exactly as Mavo recorded them (a job
    portal's "Company · Role · Stipend · Apply before · Status" rows), each page once and each
    row once. Facts from the page, never the model's wording: what goes on when the agent's own
    summary could not be checked. A placement portal read seven pages of jobs, its summary failed
    the check, and only the page titles ("Jobs") were handed on. "" when it read no tables."""
    from sqlalchemy import select

    from mavo.database import ActionRequest

    results = session.scalars(
        select(ActionRequest.result)
        .where(
            ActionRequest.crew_id == worker_id,
            ActionRequest.created_at >= since,
            ActionRequest.operation.in_(["browser.read", "browser.fetch"]),
            ActionRequest.status == "completed",
        )
        .order_by(ActionRequest.created_at)
    ).all()
    return rows_from(results, limit)


def rows_from(results, limit: int = ROWS_ROOM) -> str:
    """The table rows in these page reads (oldest first), each page once and each row once."""
    seen: set[str] = set()
    parts: list[str] = []
    used, left_out = 0, []
    for r in results:
        if not isinstance(r, dict) or not isinstance(r.get("view"), str):
            continue
        header, rows = None, []
        for line in r["view"].splitlines():
            if line.startswith("TABLE "):
                header = re.sub(r"\s*\[ref=\w+\]", "", line.split(":", 1)[-1]).strip()
            elif header and re.match(r"^\s*\d+\.\s", line):
                row = re.sub(r"\s*\[ref=\w+\]", "", re.sub(r"^\s*\d+\.\s*", "", line)).strip()
                if row and row not in seen:
                    seen.add(row)
                    rows.append(row)
        if not rows:
            continue
        block = f"{r.get('url', '')}\nColumns: {header}\n" + "\n".join(f"- {x}" for x in rows)
        if used + len(block) > limit:
            left_out.append(r.get("url", ""))
            continue
        parts.append(block)
        used += len(block)
    if left_out:
        # Said, not silently dropped: a scout that saw only pages 1-3 of 7 here read 4-7 again
        # and again. These were read; only their rows are not repeated here.
        pages = ", ".join(dict.fromkeys(u for u in left_out if u)) or "later pages"
        parts.append(f"(rows of these pages were read but do not fit here: {pages[:1500]})")
    return "\n\n".join(parts)


def not_found_words(session, worker_id: str, since) -> str:
    """Why a run's answer could not be shown, in plain words: the pages it read, and what to do.
    ("No source evidence matched an authorized source read in this assignment." said nothing.)"""
    from sqlalchemy import select

    from mavo.browse_cards import page_of
    from mavo.database import ActionRequest

    urls = session.scalars(
        select(ActionRequest.result)
        .where(
            ActionRequest.crew_id == worker_id,
            ActionRequest.created_at >= since,
            ActionRequest.operation.in_(
                ["browser.open", "browser.read", "browser.navigate", "browser.fetch"]
            ),
            ActionRequest.status == "completed",
        )
        .order_by(ActionRequest.created_at)
    ).all()
    pages = list(dict.fromkeys(page_of(r.get("url")) for r in urls if isinstance(r, dict)))
    pages = [p for p in pages if p]
    if not pages:
        return "It could not read the site this time. It tries again at its next check."
    return (
        f"It could not find the answer on the pages it read ({', '.join(pages[:3])}). It tries "
        "again at its next check; to help it, tell it which page has the answer."
    )


def jobs_of(session, crew) -> list[str]:
    """The jobs a found page is remembered under, most lasting first: the crew's own (the same
    for its setup test's copy, the crew itself, and each one-off helper a run starts), then the
    agent's own words. A helper's words differ each run, so its own key alone never matched."""
    from mavo.database import CrewInstance, TaskRun

    jobs = []
    run_id = ((crew.configuration_plan or {}).get("task_run_id")) if crew else None
    run = session.get(TaskRun, run_id) if run_id else None
    owner = session.get(CrewInstance, run.crew_id) if run is not None and run.crew_id else None
    for job in (owner.responsibilities if owner else None, crew.responsibilities if crew else None):
        if job and job.strip() and job not in jobs:
            jobs.append(job)
    return jobs


def recall_for(session, crew) -> dict | None:
    for job in jobs_of(session, crew):
        spot = recall_found(session, job)
        if spot:
            return spot
    return None
