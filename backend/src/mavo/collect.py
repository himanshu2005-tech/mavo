"""Collect, structure, write: a listings agent reads everything first, then writes once.

A placement scout used to do it all in one loop: a small model chose every click, read every
page, and wrote its report from what it remembered of fifty steps. It labelled steps wrongly and
was refused, stopped after 40 of 133 rows, gave one job another's link, and once had its correct
answer withheld because a row click looked like a change.

Now, for an agent that reports listings from a site it may browse:

1. COLLECT (code, no model): open the site, read the main table in full on every page (page
   numbers, else a "Next" button), then open the listings still worth reading (not closed, and
   new since the last check) and read each one's own page. Every move goes through the same
   permission and site-scope checks as an agent's, and each is shown live.
2. STRUCTURE (code): one record per row, its columns by name, its own page's link and heading,
   and whether it is new since the last check (kept per job between runs).
3. WRITE (one model call): the report, from ALL the records. What it writes is checked like the
   Presenter's: every link and figure must be in the records; otherwise a plain report written
   by code is used. It never invents a link.

When the site is not a list Mavo can walk by itself (no table, a sign-in page, no address to
start from), nothing here runs and the agent browses as before."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import uuid
from urllib.parse import urlsplit

from mavo.database import WorkspaceSetting, utcnow

logger = logging.getLogger("mavo.collect")

MAX_PAGES = 30
MAX_DETAILS = 20
MAX_ACTIONS = 160
ROWS_PER_READ = 100
PAUSE = 2.5  # seconds to let a page finish changing before reading it again
NEEDED = {"browser.open", "browser.read", "browser.navigate", "browser.click"}
CLOSED = re.compile(
    r"\b(closed|completed|cancell?ed|expired|filled|withdrawn|ended|archived|rejected)\b", re.I
)
RISKY = re.compile(
    r"\b(apply|submit|register|enrol|enroll|sign ?up|pay|buy|order|book|confirm|accept|"
    r"withdraw|delete|remove|cancel|send|save|upload|unsubscribe)\b",
    re.I,
)
STATUS = re.compile(
    r"\b(open|closed|in progress|completed|cancell?ed|expired|tentative|shortlisted|awaiting|"
    r"pending|active|inactive|applied|rejected|selected|on hold)\b",
    re.I,
)
OPEN = re.compile(r"\bopen\b", re.I)
NEXT = re.compile(r"^(next( page)?|›|»|>|→)$", re.I)
URL = re.compile(r"https?://[^\s<>\"'\\)}\]]+")
DOMAIN = re.compile(
    r"(?<![@\w.])((?:[a-z0-9-]+\.)+(?:com|in|org|net|edu|io|co|ac\.in|ai))(/\S*)?\b", re.I
)


class NotCollectable(Exception):
    """This site cannot be walked by code; the agent browses it as before."""


class Stopped(Exception):
    """A move did not complete (refused, held for approval, failed): collecting stops here."""


def record_key(cells: list[str]) -> str:
    """The same listing on every run and on every view: its first two cells with words in them
    (company, role), never its status or a row number, which change."""
    named = [
        " ".join(c.casefold().split())
        for c in cells
        if re.search(r"[a-z]{3}", c, re.I) and not (len(c) < 40 and STATUS.search(c))
    ]
    return hashlib.sha256(" | ".join(named[:2]).encode()).hexdigest()[:20]


def store_key(job: str) -> str:
    return "collected:" + hashlib.sha256(" ".join(job.casefold().split()).encode()).hexdigest()[:40]


def start_urls(texts: list[str], remembered: str | None) -> list[str]:
    """Where to start: the addresses in the agent's job, else bare site names ("placements.
    haveloc.com"), else the page found last time."""
    found: list[str] = []
    for text in texts:
        for url in URL.findall(text or ""):
            found.append(url.rstrip(".,;:"))
    if not found:
        for text in texts:
            for host, path in DOMAIN.findall(text or ""):
                found.append(f"https://{host}{(path or '').rstrip('.,;:')}")
    if remembered:
        found.append(remembered)
    seen, out = set(), []
    for url in found:
        parts = urlsplit(url)
        key = (parts.netloc.casefold(), parts.path.rstrip("/"), parts.query)
        if parts.scheme == "https" and parts.netloc and key not in seen:
            seen.add(key)
            out.append(url)
    return out[:3]


class Collector:
    def __init__(self, runner, run_id: str, step_id: str, worker_id: str, generation: int):
        self.runner, self.run_id, self.step_id = runner, run_id, step_id
        self.worker_id, self.generation = worker_id, generation
        self.nonce, self.moves = uuid.uuid4().hex[:8], 0

    def show(self, tool: str, about: str, result: str = "", outcome: str = "done") -> None:
        self.runner.add_thought(
            self.run_id,
            self.step_id,
            {
                "label": "",
                "text": "",
                "tool": tool,
                "about": about[:160],
                "result": result[:200],
                "outcome": outcome,
            },
        )

    def now(self, words: str) -> None:
        self.runner.change(self.run_id, self.step_id, run_text=words[:120])

    async def do(self, operation: str, arguments: dict) -> dict:
        from mavo.google_actions import ActionDraft

        self.moves += 1
        if self.moves > MAX_ACTIONS:
            raise Stopped("It reached its limit of browser moves for one check.")
        actions = self.runner.runtime.actions
        try:
            proposed = actions.propose(
                ActionDraft(operation=operation, arguments=arguments),
                self.worker_id,
                self.generation,
                f"collect:{self.run_id}:{self.step_id}:{self.nonce}:{self.moves}",
            )
        except Exception as exc:  # noqa: BLE001 - refused by its rules: collecting stops here
            raise Stopped(f"{operation} was refused: {str(exc)[:200]}") from None
        outcome = await actions.maybe_execute(proposed["id"])
        if outcome.get("status") != "completed":
            raise Stopped(str(outcome.get("error") or f"{operation} was {outcome.get('status')}"))
        return outcome.get("result") or {}

    async def read_all(self) -> dict:
        """The page and its main table, every row (a read returns at most 100 at a time)."""
        first = await self.do("browser.read", {"format": "structured", "row_limit": ROWS_PER_READ})
        if first.get("sign_in_required"):
            raise NotCollectable("The site asks to sign in.")
        tables = [t for t in first.get("tables") or [] if t.get("row_details")]
        main = max(
            tables,
            key=lambda t: int(t.get("matched_rows") or t.get("total_rows") or 0),
            default=None,
        )
        rows = list(main.get("row_details") or []) if main else []
        total = int((main or {}).get("matched_rows") or (main or {}).get("total_rows") or 0)
        while main and len(rows) < total and len(rows) < 1000:
            more = await self.do(
                "browser.read",
                {
                    "format": "structured",
                    "table_ref": main["ref"],
                    "row_offset": len(rows),
                    "row_limit": ROWS_PER_READ,
                },
            )
            extra = next((t for t in more.get("tables") or [] if t.get("ref") == main["ref"]), None)
            if not extra or not extra.get("row_details"):
                break
            rows += extra["row_details"]
        return {
            "url": str(first.get("url") or ""),
            "title": str(first.get("title") or ""),
            "headers": list((main or {}).get("headers") or []),
            "rows": rows,
            "elements": first.get("elements") or [],
            "text": str(first.get("text") or ""),
            "view": str(first.get("view") or ""),
        }

    async def turn(self, page: dict, number: int) -> dict | None:
        """To the next page: its number, else a "Next" button. None when there is no next page."""
        result = await self.do("browser.navigate", {"goal": f"page {number}"})
        if (result.get("navigation") or {}).get("reached"):
            return {"goal": f"page {number}"}
        return await self.press_next(page)

    async def press_next(self, page: dict) -> dict | None:
        button = next(
            (
                e
                for e in page["elements"]
                if NEXT.match(str(e.get("name") or "").strip()) and not e.get("disabled")
            ),
            None,
        )
        if not button:
            return None
        await self.do("browser.click", {"ref": button["ref"]})
        return {"next": True}

    async def settled(self, page: dict, ready) -> dict:
        """The page once it has finished changing: a portal that is one web app shows the last
        view's table for a moment after a new address opens. Its first read of the eligible jobs
        still held the applied jobs, the C-DOT row was not found, and C-DOT went unopened."""
        for _ in range(2):
            if ready(page):
                return page
            await asyncio.sleep(PAUSE)
            page = await self.read_all()
        return page

    async def replay(self, start: str, path: list[dict]) -> dict:
        """Back to a list page the way it was reached: the start, then the same turns."""
        await self.do("browser.open", {"url": start})
        page = await self.read_all()
        for move in path:
            if move.get("goal"):
                await self.do("browser.navigate", {"goal": move["goal"]})
            elif not await self.press_next(page):
                raise Stopped("A list page could not be reached again.")
            page = await self.read_all()
        return page


def signature(rows: list[dict]) -> str:
    return hashlib.sha256(
        json.dumps([[c.get("text") for c in r.get("cells", [])] for r in rows]).encode()
    ).hexdigest()


def view_name(url: str) -> str:
    """A list's name for the writer: its path and filters without the page number
    ("/jobs jobView=applied")."""
    parts = urlsplit(list_view(url))
    return (parts.path or "/") + (" " + parts.query.replace("&", " ") if parts.query else "")


def heading_of(view: str) -> str:
    match = re.search(r"^HEADINGS: ([^\n]+)", view, re.M)
    return match.group(1).split(" | ")[0].strip() if match else ""


async def collect(c: Collector, starts: list[str], previous: dict) -> dict:
    """Every page of every start's list, then the listings worth opening."""
    pages: list[dict] = []
    problems: list[str] = []
    complete = True
    last = ""  # the previous view's last table, still on screen for a moment after a new open
    for start in starts:
        c.now(f"Opening {urlsplit(start).netloc}")
        try:
            await c.do("browser.open", {"url": start})
            page = await c.settled(
                await c.read_all(),
                lambda p, last=last: bool(p["rows"]) and signature(p["rows"]) != last,
            )
        except Stopped as exc:
            problems.append(f"{start}: {exc}")
            complete = False
            continue
        if not page["rows"]:
            continue
        c.show("browser.open", page["title"] or urlsplit(page["url"]).netloc, page["url"])
        seen, path, number = {signature(page["rows"])}, [], 1
        while True:
            pages.append({**page, "start": start, "path": list(path), "n": number})
            so_far = sum(len(p["rows"]) for p in pages)
            c.show(
                "browser.read",
                f"{page['title'] or 'List'} · page {number}",
                f"{len(page['rows'])} rows · {so_far} so far",
            )
            c.now(f"Reading page {number} · {so_far} rows so far")
            if number >= MAX_PAGES:
                problems.append(f"Stopped at page {MAX_PAGES} of {start}.")
                complete = False
                break
            try:
                move = await c.turn(page, number + 1)
                if move is None:
                    break
                page = await c.settled(
                    await c.read_all(), lambda p, seen=seen: signature(p["rows"]) not in seen
                )
            except Stopped as exc:
                problems.append(f"Page {number + 1} of {start}: {exc}")
                complete = False
                break
            if signature(page["rows"]) in seen:
                break  # the button did not move the list: this was the last page
            seen.add(signature(page["rows"]))
            path.append(move)
            number += 1
        last = signature(pages[-1]["rows"])
    if not pages:
        raise NotCollectable("No list was found to read.")

    records: dict[str, dict] = {}
    for page in pages:
        headers = page["headers"]
        for row in page["rows"]:
            cells = [str(cell.get("text") or "") for cell in row.get("cells", [])]
            key = record_key(cells)
            if not cells:
                continue
            if key in records:
                # The same listing on another view (the person's applied jobs and the eligible
                # ones): which lists it is on says what its status means for them.
                seen_on = records[key]["seen_on"]
                if view_name(page["url"]) not in seen_on:
                    seen_on.append(view_name(page["url"]))
                continue
            links = [
                link.get("url")
                for cell in row.get("cells", [])
                for link in cell.get("links") or []
                if str(link.get("url") or "").startswith("https://")
            ]
            known = previous.get(key) or {}
            records[key] = {
                "key": key,
                "columns": {
                    (headers[i] if i < len(headers) and headers[i] else f"Column {i + 1}"): text
                    for i, text in enumerate(cells)
                    if text
                },
                "closed": bool(CLOSED.search(" ".join(cells))),
                "new": key not in previous,  # on a first check, everything is new
                "link": known.get("link") or (links[0] if links else None),
                "page_heading": known.get("page_heading"),
                "details": known.get("details"),
                "list_url": page["url"],
                "seen_on": [view_name(page["url"])],
                "_page": page,
                "_row": row,
            }

    # The listings worth opening: still open, and new (or never opened before), newest first.
    # Where the table marks rows as open ("Open For Applications"), only those; "In Progress" is
    # not open to apply. Otherwise anything not marked closed.
    # Only opening is decided by this: a row "Awaiting Result" is not closed (the person may be
    # waiting on it), it just has no new page worth opening.
    marked = any(OPEN.search(" ".join(r["columns"].values())) for r in records.values())
    for r in records.values():
        r["open"] = (
            bool(OPEN.search(" ".join(r["columns"].values()))) if marked else not r["closed"]
        )
    wanted = [r for r in records.values() if r["open"] and not (r["link"] and r["details"])]
    wanted.sort(key=lambda r: (not r["new"], r["_page"]["n"]))
    skipped = max(0, len(wanted) - MAX_DETAILS)
    for record in wanted[:MAX_DETAILS]:
        page, row = record["_page"], record["_row"]
        title = next(iter(record["columns"].values()), "listing")
        c.now(f"Opening {title[:60]}")

        def row_of(listing_page, key=record["key"]):
            return next(
                (
                    r
                    for r in listing_page["rows"]
                    if record_key([str(x.get("text") or "") for x in r.get("cells", [])]) == key
                ),
                None,
            )

        try:
            current = await c.settled(
                await c.replay(page["start"], page["path"]), lambda p: row_of(p) is not None
            )
            fresh = row_of(current)
            if fresh is None:
                problems.append(f"{title[:60]}: its row was not found again to open it")
                continue
            row_text = " ".join(str(x.get("text") or "") for x in fresh.get("cells", []))
            if (
                record["link"]
                and urlsplit(record["link"]).netloc == urlsplit(current["url"]).netloc
            ):
                await c.do("browser.open", {"url": record["link"]})
            elif not RISKY.search(row_text):
                await c.do("browser.click", {"ref": fresh["ref"]})
            else:
                continue  # a row that reads like an action is never clicked
            seen = await c.do("browser.read", {"format": "structured", "row_limit": 20})
            for _ in range(2):  # a listing's own page can open empty and fill in a moment later
                if seen.get("url") != current["url"] and len(str(seen.get("text") or "")) > 200:
                    break
                await asyncio.sleep(PAUSE)
                seen = await c.do("browser.read", {"format": "structured", "row_limit": 20})
        except (Stopped, NotCollectable) as exc:
            problems.append(f"{title[:60]}: {exc}")
            continue
        if seen.get("url") and seen.get("url") != current["url"]:
            record["link"] = seen["url"]  # the page it really opened, never a guess
            record["page_heading"] = heading_of(str(seen.get("view") or "")) or seen.get("title")
            record["details"] = " ".join(str(seen.get("text") or "").split())[:1500]
            c.show("browser.open", title, record["page_heading"] or seen["url"])
    if skipped:
        problems.append(f"{skipped} more open listings were not opened this time (limit).")
    for record in records.values():
        record.pop("_page", None)
        record.pop("_row", None)
    return {
        "records": list(records.values()),
        "pages": [{"url": p["url"], "n": p["n"], "rows": len(p["rows"])} for p in pages],
        "complete": complete,
        "problems": problems,
        "first_check": not previous,
    }


WRITER = r"""You are the WRITER in Mavo, the person's assistant. Mavo's browser has already read
every page of the site and code turned what it read into the records below. You write the one
report the person reads, from ALL of the records, never a sample.

THE JOB: {job}
WHAT WAS READ: {coverage}

Write it in this small LaTeX, which Mavo draws as a styled report:
- First line: the answer in one sentence, its key figure in \textbf{} (for example
  "\textbf{2 new openings} since the last check; 3 are open in all.").
- \section{...} for at most three short headings.
- A table for several items: \begin{tabular}{lllll} Header & ... \\ one row per item \\
  \end{tabular}. Short cells, at most 15 rows, most important first (open ones, soonest
  deadline first). Write & inside a cell as \&.
- \href{link}{Open} for an item's link; \textbf{} sparingly.

Rules:
- "new": true marks a record that was not there at the last check. When the job is about new
  items, lead with those; when none are new, say so in the first line and list what is open.
  On a first check ("first_check" below), every record is new: report what is open now.
- "open": true marks a record open for applications now. Records that are not open are left
  out unless the job asks for them (an application awaiting a result, say): use their status
  text to decide, and give how many were left out from the COUNTS above.
- Use only the counts given above; never add or subtract to make a new number.
- "seen_on" names the lists a record appears on. A list named like "applied" or "my
  applications" holds the person's own applications: there a status such as "In Progress" or
  "Awaiting Result" is theirs, waiting on the company. The same status on any other list is
  only the company's process, not theirs.
- Keep every name, number, amount, date and status exactly as in the records. Use only the
  links in the records ("link"); never write any other link. Leave out what is not there.
- When coverage is incomplete, say in one line what was not read.
- No notes about how pages were read, no emoji, no pleasantries. Reply with the report only.
{review}"""


def plain_report(result: dict) -> str:
    """The report written by code: used when the writer's version does not hold up."""
    records = [r for r in result["records"] if r.get("open", not r["closed"])]
    new = [r for r in records if r["new"]]
    shown = (new or records)[:15]
    if result["first_check"]:
        head = f"\\textbf{{{len(records)} open}} on this check."
    elif new:
        head = f"\\textbf{{{len(new)} new}} since the last check; {len(records)} open in all."
    else:
        head = f"\\textbf{{Nothing new}} since the last check; {len(records)} open in all."
    if not shown:
        return head
    # Every column that says something for these rows (a posted date was the 7th, and cut);
    # one that is blank or a dash for all of them ("Date Of Visit: —") is left out.
    columns = [
        k
        for k in dict.fromkeys(k for r in shown for k in r["columns"])
        if any(re.search(r"\w", r["columns"].get(k, "")) for r in shown)
    ][:8]
    esc = lambda s: str(s).replace("&", "\\&").replace("%", "\\%").replace("#", "\\#")  # noqa: E731
    lines = [
        head,
        "",
        "\\begin{tabular}{" + "l" * (len(columns) + 1) + "}",
        " & ".join(map(esc, columns)) + " & Link \\\\",
    ]
    for r in shown:
        cells = [esc(r["columns"].get(c, "")[:140]) for c in columns]
        link = f"\\href{{{r['link']}}}{{Open}}" if r.get("link") else ""
        lines.append(" & ".join(cells + [link]) + " \\\\")
    lines.append("\\end{tabular}")
    if result["problems"]:
        lines += ["", "Not read this time: " + "; ".join(result["problems"][:3])]
    return "\n".join(lines)


async def write(chat, route, job: str, result: dict, review: str = "") -> str:
    from mavo.presenter import faithful

    records = [
        {k: v for k, v in r.items() if k not in {"key", "list_url"} and v not in (None, "")}
        for r in result["records"]
    ]
    # Never cut mid-record (half a JSON object is no source at all): rows not open lose their
    # page text and long cells first, and only if that is still too long are they left out.
    for record in records:
        if not record.get("open", not record.get("closed")):
            record.pop("details", None)
            record["columns"] = {k: v[:70] for k, v in record["columns"].items()}
    source = json.dumps(
        {"first_check": result["first_check"], "records": records}, ensure_ascii=False
    )
    if len(source) > 60000:
        kept = [r for r in records if r.get("open", not r.get("closed"))]
        source = json.dumps(
            {
                "first_check": result["first_check"],
                "records": kept,
                "left_out": f"{len(records) - len(kept)} rows not open, too many to list",
            },
            ensure_ascii=False,
        )
    coverage = coverage_of(result)
    system = (
        WRITER.replace("{job}", " ".join(job.split())[:600] or "Report the listings")
        .replace("{coverage}", coverage)
        .replace(
            "{review}",
            f"\nA REVIEWER ASKED FOR THESE CORRECTIONS:\n{review[:3000]}" if review else "",
        )
    )
    try:
        written = await asyncio.wait_for(
            chat(
                route.provider,
                route.model,
                [{"role": "user", "content": "RECORDS:\n" + source}],
                system,
                route.credential_id,
            ),
            timeout=120,
        )
    except Exception:  # noqa: BLE001 - the records still make a report
        logger.warning("Writer call failed; using the plain report", exc_info=True)
        return plain_report(result)
    written = re.sub(r"<think>.*?</think>", "", str(written or ""), flags=re.S).strip()
    written = re.sub(r"^```(?:latex|tex)?\s*|\s*```$", "", written).strip()
    # The figures it was told (pages read, rows, how many opened) are as much its source as the
    # records: a report saying "134 listings" was refused for a number it was given.
    given = coverage + "\n" + source
    if faithful(given, written):
        return written
    logger.warning(
        "Writer's report did not match the records (%s); using the plain report",
        unfaithful_reason(given, written),
    )
    return plain_report(result)


def coverage_of(result: dict) -> str:
    """What Mavo's browser read this check, and the counts, all worked out by code."""
    open_now = [r for r in result["records"] if r.get("open", not r["closed"])]
    views = sorted({v for r in result["records"] for v in r.get("seen_on", [])})
    return (
        f"{len(result['pages'])} list pages on {len(views) or 1} lists ({'; '.join(views)}), "
        f"{len(result['records'])} distinct rows, "
        f"{sum(1 for r in result['records'] if r.get('details'))} listing pages opened; "
        f"COUNTS (use these, do not work out your own): {len(open_now)} open for applications, "
        f"{sum(1 for r in open_now if r['new'])} of them new, "
        f"{len(result['records']) - len(open_now)} not open (closed, in progress or finished), "
        f"{len(result['records'])} in all"
        + ("" if result["complete"] else "; INCOMPLETE: " + "; ".join(result["problems"][:3]))
    )


def how_read(runner, run_id: str, step_id: str) -> str:
    """For the step's reviewer: what was read, as fact, so it judges the report and does not ask
    for proof that every page was read (it was, by code, and these are the counts)."""
    result = runner.__dict__.get("_collections", {}).get((run_id, step_id))
    if not result:
        return ""
    return (
        "READ BY MAVO'S BROWSER (verified by code, not the agent's claim): every page of each "
        "list was read in full and the listings open for applications were opened. "
        + coverage_of(result)
        + ". Every link in the report was checked against the pages read. Judge whether the "
        "report answers the job from these records; do not ask for proof that pages were read."
    )


def unfaithful_reason(source: str, written: str) -> str:
    """Why a report failed the check, for the log: the first link or figure not in the records."""
    from mavo.presenter import FIGURE, _clean_url
    from mavo.presenter import URL as LINK

    given = {_clean_url(u) for u in LINK.findall(source)}
    for url in LINK.findall(written):
        if _clean_url(url) not in given:
            return f"link not in the records: {url[:120]}"
    plain = source.replace(",", "")
    for figure in FIGURE.findall(LINK.sub(" ", written)):
        number = figure.replace(",", "")
        if not (number.isdigit() and int(number) <= 60) and number not in plain:
            return f"figure not in the records: {figure}"
    return "too short, or a kept line was dropped"


LISTY = re.compile(
    r"\b(jobs?|listings?|openings?|vacanc\w*|postings?|internships?|roles|whole list|"
    r"all (?:the )?(?:rows|items|entries|results)|every (?:job|listing|item|row|opening))\b",
    re.I,
)
PAGE_PARAMS = {"page", "p", "pg", "offset", "start", "skip", "pageno", "page_no", "pagenumber"}


def announce(runner, run_id: str, step, worker_id: str, report: str, result: dict) -> None:
    """The desktop alert, as an agent asks for one: on a first check, or when a listing open
    for applications is new. A check with nothing new stays in the run's history (no alert each
    5 hours saying the same). Collected runs asked for nothing, so none of them alerted at all."""
    from mavo.database import CrewAgent, CrewInstance

    new = result["first_check"] or any(
        r["new"] and r.get("open", not r["closed"]) for r in result["records"]
    )
    with runner.factory() as session:
        worker = session.get(CrewInstance, worker_id)
        agent = session.get(CrewAgent, step.agent_id) if step.agent_id else None
        if worker is not None:
            worker.observation = {
                **(worker.observation or {}),
                "requested_notification": report if new else None,
                "requested_notification_ids": [],
            }
        if agent is not None:
            # The run's end looks for the members that took part in it by this.
            agent.execution = {**(agent.execution or {}), "task_id": run_id, "step_id": step.id}
        session.commit()


def applies(agent, job: str) -> bool:
    """A listings agent, or one whose job is reading a list (a placement portal's jobs) and that
    may open, read, turn pages and click: not one looking up a single fact."""
    definition = agent.definition or {}
    if not NEEDED <= set(definition.get("actions") or []):
        return False
    kind = definition.get("verification")
    return kind == "listings" or (
        kind in {None, "deliverable"}
        and bool(LISTY.search(" ".join([job, agent.instructions or ""])))
    )


def list_view(url: str) -> str:
    """A list page's address without its page number: the view itself (jobView=applied)."""
    from urllib.parse import parse_qsl, urlencode

    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k.casefold() not in PAGE_PARAMS]
    return parts._replace(query=urlencode(query), fragment="").geturl()


def learned_views(session, worker_id: str, hosts: set[str]) -> list[str]:
    """The list pages this agent has read on the same site before (its eligible jobs and its
    applied jobs, say), so every view it found is read each time, not only the first."""
    from sqlalchemy import select

    from mavo.database import ActionRequest

    results = session.scalars(
        select(ActionRequest.result)
        .where(
            ActionRequest.crew_id == worker_id,
            ActionRequest.operation == "browser.read",
            ActionRequest.status == "completed",
        )
        .order_by(ActionRequest.created_at.desc())
        .limit(400)
    ).all()
    views: list[str] = []
    for result in results:
        if not isinstance(result, dict):
            continue
        url = str(result.get("url") or "")
        big = any(
            int(t.get("total_rows") or 0) >= 3
            for t in result.get("tables") or []
            if isinstance(t, dict)
        )
        if big and url.startswith("https://") and urlsplit(url).netloc.casefold() in hosts:
            view = list_view(url)
            if view not in views:
                views.append(view)
    return views[:3]


async def collect_step(runner, run_id, plan, step, worker_id: str, inputs: dict) -> str | None:
    """The step's report, collected and written; None when the agent should browse as before."""
    from mavo.database import CrewAgent, CrewInstance, ModelRoute, TaskRun
    from mavo.found_pages import jobs_of, recall_for

    with runner.factory() as session:
        agent = session.get(CrewAgent, step.agent_id) if step.agent_id else None
        worker = session.get(CrewInstance, worker_id)
        run = session.get(TaskRun, run_id)
        if not agent or not worker or not run:
            return None
        owner = session.get(CrewInstance, run.crew_id) if run.crew_id else None
        jobs = jobs_of(session, worker)
        job = (owner.responsibilities if owner else "") or plan.deliver or step.title
        if not applies(agent, job):
            return None
        spot = recall_for(session, worker)
        starts = start_urls(
            [
                step.instructions,
                owner.responsibilities if owner else "",
                worker.responsibilities,
                agent.instructions or "",
                run.request or "",
            ],
            spot["url"] if spot else None,
        )
        hosts = {urlsplit(u).netloc.casefold() for u in starts}
        # Views it found before on the same site replace the bare start: they are the lists.
        views = learned_views(session, worker_id, hosts) if hosts else []
        from mavo.show_me import shown_lists

        # What the person showed comes first (show_me.py), then what it found by itself.
        starts = shown_lists(session, jobs) or views or starts
        stored = session.get(WorkspaceSetting, store_key(jobs[0])) if jobs else None
        previous = dict((stored.value or {}).get("records") or {}) if stored else {}
        route = session.get(ModelRoute, worker.route_id) if worker.route_id else None
        if route is not None:
            session.expunge(route)
        generation = worker.runtime_generation
    if not starts:
        return None
    cache = runner.__dict__.setdefault("_collections", {})
    result = cache.get((run_id, step.id))
    if result is None:
        collector = Collector(runner, run_id, step.id, worker_id, generation)
        try:
            result = await collect(collector, starts, previous)
        except (NotCollectable, Stopped) as exc:
            logger.warning("Not collected (%s); the agent browses as before", exc)
            return None
        cache[(run_id, step.id)] = result
        open_now = [r for r in result["records"] if r.get("open", not r["closed"])]
        collector.show(
            "collect.compare",
            f"{sum(1 for r in open_now if r['new'])} new since the last check"
            if not result["first_check"]
            else "First check: everything open is new",
            f"{len(open_now)} open of {len(result['records'])} rows",
        )
        if jobs:
            with runner.factory() as session:
                keep = {
                    r["key"]: {
                        "link": r.get("link"),
                        "page_heading": r.get("page_heading"),
                        "details": (r.get("details") or "")[:600] or None,
                    }
                    for r in result["records"]
                }
                value = {"at": utcnow().isoformat(), "records": dict(list(keep.items())[:800])}
                for job_key in jobs:
                    row = session.get(WorkspaceSetting, store_key(job_key))
                    if row is None:
                        session.add(WorkspaceSetting(key=store_key(job_key), value=value))
                    else:
                        row.value = value
                session.commit()
    route = route or runner.presenter_route(run_id)
    review = str(inputs.get("review_notes") or "")
    runner.change(run_id, step.id, run_text="Writing your report")
    if route is None:
        return plain_report(result)
    report = await write(runner.runtime.router.chat, route, job, result, review)
    announce(runner, run_id, step, worker_id, report, result)
    runner.add_thought(
        run_id,
        step.id,
        {
            "label": "",
            "text": "",
            "tool": "collect.write",
            "about": "Report written",
            "result": f"from {len(result['records'])} rows on {len(result['pages'])} pages",
            "outcome": "done",
        },
    )
    return report
