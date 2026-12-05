"""Show me once: the person walks the site in Mavo's browser, and the lists they mark become the
agent's route.

A small model used to find its own way around a placement portal on every run (which tab, which
view, which page), and most of what went wrong went wrong there. Now the person shows it once: they
open the site in Mavo's browser, go where the information is (the jobs list, their applied jobs),
and press "Read this list" on each. Done saves those lists for the agent's job; every run after
starts from them (collect.py reads each in full, every page).

Nothing is attached to the page: Mavo only asks the browser, over its local debug channel, which
page is showing (address and title), the way the sign-in window already keeps its cookies. On a
site whose views and pages live in the address (most portals), the addresses are the route."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
import urllib.request
from urllib.parse import urlsplit

from mavo.database import WorkspaceSetting, utcnow

RECORDINGS: dict[str, dict] = {}  # crew id -> what this showing has seen so far


def route_key(job: str) -> str:
    return (
        "shown_route:" + hashlib.sha256(" ".join(job.casefold().split()).encode()).hexdigest()[:40]
    )


def _targets(port: int) -> list[dict]:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as response:  # noqa: S310 - loopback only
        return json.loads(response.read().decode())


async def showing(desktop) -> list[dict]:
    """The pages open in Mavo's browser, the one in front first: address and title only."""
    port = getattr(desktop, "user_window_port", None)
    pages: list[dict] = []
    if port:
        try:
            targets = await asyncio.to_thread(_targets, port)
        except Exception:  # noqa: BLE001 - the window was closed, or is still starting
            targets = []
        pages = [
            {"url": t["url"], "title": str(t.get("title") or "")}
            for t in targets
            if t.get("type") == "page"
            and str(t.get("url") or "").startswith(("https://", "http://"))
        ]
    elif getattr(desktop, "context", None) is not None:
        for page in desktop.context.pages:
            if not page.is_closed() and page.url.startswith(("https://", "http://")):
                pages.append({"url": page.url, "title": await page.title()})
        pages.reverse()  # the newest tab first, as the browser lists them
    return pages


def start(crew_id: str, url: str) -> dict:
    RECORDINGS[crew_id] = {"started": time.time(), "start": url, "visited": [], "marked": []}
    return RECORDINGS[crew_id]


async def look(crew_id: str, desktop) -> dict | None:
    """The showing so far, with the page in front added to what was visited when it is new."""
    recording = RECORDINGS.get(crew_id)
    if recording is None:
        return None
    pages = await showing(desktop)
    current = pages[0] if pages else None
    if current and (not recording["visited"] or recording["visited"][-1]["url"] != current["url"]):
        recording["visited"] = [*recording["visited"], current][-60:]
    return {**recording, "current": current, "open": bool(pages)}


async def mark(crew_id: str, desktop) -> dict:
    """The page in front becomes a list to read: kept as its view, without a page number."""
    from mavo.collect import list_view

    state = await look(crew_id, desktop)
    if state is None:
        raise ValueError("Start showing Mavo first.")
    current = state["current"]
    if not current:
        raise ValueError("Mavo's browser has no page open. Open the list you want read.")
    view = list_view(current["url"])
    recording = RECORDINGS[crew_id]
    if all(m["url"] != view for m in recording["marked"]):
        recording["marked"] = [*recording["marked"], {"url": view, "title": current["title"]}]
    return {**recording, "current": current, "open": True}


def unmark(crew_id: str, url: str) -> dict:
    recording = RECORDINGS.get(crew_id)
    if recording is None:
        raise ValueError("Start showing Mavo first.")
    recording["marked"] = [m for m in recording["marked"] if m["url"] != url]
    return recording


def save(session, crew, recording: dict) -> dict:
    """The marked lists, kept by the agent's job (as found pages are), for every run after."""
    lists = [m["url"] for m in recording["marked"] if urlsplit(m["url"]).scheme == "https"]
    value = {
        "lists": lists,
        "titles": [m["title"] for m in recording["marked"]],
        "visited": [v["url"] for v in recording["visited"]][-30:],
        "at": utcnow().isoformat(),
    }
    job = crew.responsibilities or ""
    if job.strip():
        row = session.get(WorkspaceSetting, route_key(job))
        if row is None:
            session.add(WorkspaceSetting(key=route_key(job), value=value))
        else:
            row.value = value
    return value


def shown_lists(session, jobs: list[str]) -> list[str]:
    """The lists the person showed for this job, if they did."""
    for job in jobs:
        row = session.get(WorkspaceSetting, route_key(job)) if job.strip() else None
        lists = (row.value or {}).get("lists") if row is not None else None
        if lists:
            return [u for u in lists if str(u).startswith("https://")][:6]
    return []
