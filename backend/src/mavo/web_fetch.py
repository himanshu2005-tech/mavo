"""Read a public web page or PDF directly, without Mavo's browser (browser.fetch).

A page is downloaded over HTTPS and turned into the same view a browser read gives (PAGE,
HEADINGS, TABLE rows, LINKS, TEXT), so agents read it the same way. It is quick, opens no window,
and does not wait on the browser another agent is using. It reads PDFs, which the browser showed
as an empty page (a GATE syllabus).

It never acts on a page and never signs in. A page that needs the person's sign-in or a script to
show anything comes back as `needs_browser` with the reason, and Mavo opens it in the browser
instead. The same site rules as opening a page apply, every redirect is checked again, local and
private networks are refused, and a site's robots rules are followed.
"""

from __future__ import annotations

import asyncio
import io
import re
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

AGENT = "Mozilla/5.0 (compatible; MavoPageReader/1.0; reads a page once for its user)"
MAX_BYTES = 6_000_000
MAX_REDIRECTS = 5
TIMEOUT = 20.0
PAUSE = 1.0  # seconds between two requests to the same site
# Searches go to one engine for every agent at once: spaced further apart, and after it asks
# Mavo to slow down, none are sent until it has had a rest. One task's agents searched 79
# times; the engine refused the rest of that task's searches and the next task's too.
SEARCH_PAUSE = 4.0
SEARCH_REST = 60.0
_search_rest_until = 0.0
TEXT_ROOM = 12000
PDF_PAGES = 80

_last_request: dict[str, float] = {}
_robots: dict[str, tuple[float, RobotFileParser | None]] = {}
_host_locks: dict[str, asyncio.Lock] = {}

SKIP = {"script", "style", "noscript", "template", "svg", "iframe"}
BLOCK = {"p", "div", "section", "article", "li", "tr", "br", "h1", "h2", "h3", "h4", "h5", "h6",
         "header", "footer", "main", "aside", "ul", "ol", "table", "dd", "dt", "blockquote", "pre"}
NEEDS_SCRIPT = re.compile(
    r"enable javascript|javascript is (?:required|disabled)|you need to enable javascript|"
    r"please turn on javascript|requires javascript",
    re.I,
)


class Page(HTMLParser):
    """Title, headings, tables, links and readable text of an HTML page."""

    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.title = ""
        self.headings: list[str] = []
        self.tables: list[dict] = []
        self.links: list[tuple[str, str]] = []
        self.parts: list[str] = []
        self.password = False
        self._skip = 0
        self._in_title = False
        self._heading: list[str] | None = None
        self._link: tuple[str, list[str]] | None = None
        self._tables: list[dict] = []  # open tables (nested ones too)
        self._cell: list[str] | None = None
        self._row: list[str] | None = None
        self._header_row = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in SKIP:
            self._skip += 1
            return
        if tag == "input" and (attrs.get("type") or "").lower() == "password":
            self.password = True
        if tag == "title":
            self._in_title = True
        elif tag in {"h1", "h2", "h3"}:
            self._heading = []
        elif tag == "a" and attrs.get("href"):
            self._link = (attrs["href"], [])
        elif tag == "table":
            self._tables.append({"headers": [], "rows": []})
        elif tag == "tr" and self._tables:
            self._row, self._header_row = [], True
        elif tag in {"td", "th"} and self._row is not None:
            self._cell = []
            if tag == "td":
                self._header_row = False
        if tag in BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in SKIP:
            self._skip = max(0, self._skip - 1)
            return
        if tag == "title":
            self._in_title = False
        elif tag in {"h1", "h2", "h3"} and self._heading is not None:
            said = " ".join("".join(self._heading).split())
            if said:
                self.headings.append(said[:120])
            self._heading = None
        elif tag == "a" and self._link is not None:
            href, words = self._link
            said = " ".join("".join(words).split())
            if said and not href.startswith(("#", "javascript:", "mailto:", "tel:")):
                self.links.append((said[:100], urljoin(self.base, href)))
            self._link = None
        elif tag in {"td", "th"} and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split())[:200])
            self._cell = None
        elif tag == "tr" and self._row is not None and self._tables:
            table = self._tables[-1]
            if any(self._row):
                if self._header_row and not table["headers"] and not table["rows"]:
                    table["headers"] = self._row
                else:
                    table["rows"].append(self._row)
            self._row = None
        elif tag == "table" and self._tables:
            table = self._tables.pop()
            if table["rows"]:
                self.tables.append(table)
        if tag in BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._skip:
            return
        if self._in_title:
            self.title += data
            return
        for open_part in (self._heading, self._cell, self._link[1] if self._link else None):
            if open_part is not None:
                open_part.append(data)
        self.parts.append(data)

    def text(self) -> str:
        joined = "".join(self.parts)
        lines = [" ".join(line.split()) for line in joined.splitlines()]
        out, blank = [], False
        for line in lines:
            if line:
                out.append(line)
                blank = False
            elif not blank and out:
                out.append("")
                blank = True
        return "\n".join(out).strip()


def view_of(url: str, title: str, headings, tables, links, text: str) -> str:
    """The page in the lines a browser read gives, so it reads and checks the same way."""
    from mavo.desktop_actions import joined_amounts

    lines = [f"PAGE {url} — {title}", "READ WITHOUT THE BROWSER (nothing on it can be clicked)"]
    if headings:
        lines.append("HEADINGS: " + " | ".join(headings[:30]))
    for number, table in enumerate(tables[:8], 1):
        headers = table["headers"] or [f"Column {i + 1}" for i in range(len(table["rows"][0]))]
        lines.append(f"TABLE {number} ({len(table['rows'])} rows): " + " | ".join(headers))
        lines.extend(f"  {i}. " + " | ".join(row) for i, row in enumerate(table["rows"][:80], 1))
    if links:
        lines.append("LINKS (open one with browser.fetch, or browser.open to act on it):")
        seen = set()
        for said, href in links:
            if href in seen or not href.startswith("https://"):
                continue
            seen.add(href)
            lines.append(f"  {said} → {href}")
            if len(seen) >= 60:
                break
    lines.append("TEXT: " + joined_amounts(text)[:TEXT_ROOM])
    return "\n".join(lines)


def pdf_text(data: bytes) -> tuple[str, str]:
    """(title, text) of a PDF, page by page."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    title = ""
    try:
        title = str((reader.metadata or {}).get("/Title") or "")
    except Exception:  # noqa: BLE001 - a PDF without readable metadata still has text
        title = ""
    pages = []
    for number, page in enumerate(reader.pages[:PDF_PAGES], 1):
        try:
            said = (page.extract_text() or "").strip()
        except Exception:  # noqa: BLE001 - one unreadable page; the rest still count
            said = ""
        if said:
            pages.append(f"[page {number}]\n{said}")
    more = len(reader.pages) - PDF_PAGES
    text = "\n\n".join(pages)
    if more > 0:
        text += f"\n\n(and {more} more pages not read)"
    return title.strip(), text


async def _checked_host(url: str, domains: list[str], unrestricted: bool) -> None:
    from mavo.desktop_actions import BrowserOpen, host_allowed, public_host

    BrowserOpen(url=url)  # public HTTPS, no credentials, the usual port
    if not unrestricted and not host_allowed(url, domains):
        raise ValueError("This site is outside the approved scope")
    await public_host(urlsplit(url).hostname)


async def _polite(client: httpx.AsyncClient, url: str, pause: float = PAUSE) -> None:
    """Follow the site's robots rules for this page, and pause between requests to it."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    lock = _host_locks.setdefault(host, asyncio.Lock())
    async with lock:
        wait = _last_request.get(host, 0) + pause - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        _last_request[host] = time.monotonic()
    fetched_at, rules = _robots.get(host, (0.0, None))
    if time.monotonic() - fetched_at > 3600:
        rules = None
        try:
            response = await client.get(f"https://{host}/robots.txt", follow_redirects=False)
            if response.status_code == 200 and len(response.content) < 500_000:
                rules = RobotFileParser()
                rules.parse(response.text.splitlines())
        except httpx.HTTPError:
            rules = None
        _robots[host] = (time.monotonic(), rules)
    if rules is not None and not rules.can_fetch(AGENT, url):
        raise ValueError(
            "This site asks automated readers not to read that page. Open it with "
            "browser.open instead, which reads it as the person's browser does."
        )


async def fetch_page(url: str, domains: list[str], unrestricted: bool = False) -> dict:
    """The page's view, or {"needs_browser": why} when only the browser can show it."""
    async with httpx.AsyncClient(
        timeout=TIMEOUT,
        headers={"User-Agent": AGENT, "Accept": "text/html,application/pdf,*/*;q=0.5"},
        follow_redirects=False,
    ) as client:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            await _checked_host(current, domains, unrestricted)
            await _polite(client, current)
            async with client.stream("GET", current) as response:
                if response.is_redirect:
                    target = response.headers.get("location") or ""
                    current = urljoin(current, target)
                    continue
                if response.status_code in {401, 403}:
                    return {"needs_browser": "the site asks for a sign-in or refused a plain read",
                            "url": current}
                if response.status_code == 404:
                    raise ValueError("That page does not exist (the site said 404).")
                if response.status_code >= 400:
                    raise ValueError(f"The site refused the page ({response.status_code}).")
                kind = (response.headers.get("content-type") or "").split(";")[0].strip().lower()
                data = b""
                async for chunk in response.aiter_bytes():
                    data += chunk
                    if len(data) > MAX_BYTES:
                        raise ValueError("That page is too large to read in one go.")
                encoding = response.encoding or "utf-8"
                break
        else:
            raise ValueError("That page sent Mavo round too many redirects.")
    if kind == "application/pdf" or data[:5] == b"%PDF-":
        title, text = await asyncio.to_thread(pdf_text, data)
        if len(text) < 40:
            raise ValueError(
                "That PDF has no readable text (it may be scanned images of pages)."
            )
        title = title or current.rsplit("/", 1)[-1]
        return {
            "url": current,
            "title": title,
            "view": view_of(current, title, [], [], [], text),
            "text": text[:TEXT_ROOM * 3],
            "kind": "pdf",
        }
    if kind and not (kind.startswith("text/") or "html" in kind or "xml" in kind):
        raise ValueError(f"That address is a file ({kind}), not a page Mavo can read.")
    page = Page(current)
    page.feed(data.decode(encoding, errors="replace"))
    page.close()
    text = page.text()
    title = " ".join(page.title.split())[:200]
    if page.password:
        return {"needs_browser": "the page asks for a sign-in", "url": current}
    if len(text) < 200 or NEEDS_SCRIPT.search(text[:2000]):
        return {"needs_browser": "the page shows its content only in a browser", "url": current}
    return {
        "url": current,
        "title": title,
        "view": view_of(current, title, page.headings, page.tables, page.links, text),
        "text": text[:TEXT_ROOM * 3],
        "tables": [{"headers": t["headers"], "rows": t["rows"][:80]} for t in page.tables[:8]],
        "kind": "html",
    }


class Results(HTMLParser):
    """The results of Mavo's search page: title, address and snippet of each, ads left out."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found: list[dict] = []
        self._ad = False
        self._depth = 0  # inside one result block
        self._take: str | None = None  # "title" or "snippet" while inside that element
        self._current: dict | None = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "div" and "result" in classes:
            self._ad = "result--ad" in classes
            self._current = None
        if tag == "a" and "result__a" in classes and not self._ad:
            self._current = {"title": "", "url": result_url(attrs.get("href") or ""), "snippet": ""}
            self.found.append(self._current)
            self._take = "title"
        elif tag in {"a", "div", "td"} and "result__snippet" in classes and self._current:
            self._take = "snippet"

    def handle_endtag(self, tag):
        if tag in {"a", "div", "td"}:
            self._take = None

    def handle_data(self, data):
        if self._take and self._current is not None:
            self._current[self._take] += data

    def results(self) -> list[dict]:
        out, seen = [], set()
        for r in self.found:
            url = r["url"]
            if not url.startswith(("https://", "http://")) or "duckduckgo.com" in url:
                continue
            if url in seen:
                continue
            seen.add(url)
            out.append(
                {
                    "title": " ".join(r["title"].split())[:160],
                    "url": url,
                    "snippet": " ".join(r["snippet"].split())[:260],
                }
            )
        return out[:10]


def result_url(href: str) -> str:
    """The real address of a result (the search page links through its own redirect)."""
    from urllib.parse import parse_qs

    target = urljoin("https://html.duckduckgo.com/", href)
    return (parse_qs(urlsplit(target).query).get("uddg") or [target])[0]


async def search_web(query: str, recent: str | None = None) -> dict:
    """A web search without the browser: the same search page, read directly. No results (a
    check page, or truly nothing) comes back as {"needs_browser": ...}, so Mavo's browser
    searches instead and says what the page showed. Mavo never tries to get around a check."""
    from mavo.desktop_actions import search_url

    global _search_rest_until
    url = search_url(query, recent)
    resting = _search_rest_until - time.monotonic()
    if resting > SEARCH_REST / 2:
        return {"throttled": True}  # it asked for a rest: nothing is sent until it has had it
    if resting > 0:
        await asyncio.sleep(resting)  # the end of its rest is waited out, then one try
    async with httpx.AsyncClient(
        timeout=TIMEOUT, headers={"User-Agent": AGENT}, follow_redirects=False
    ) as client:
        await _polite(client, url, pause=SEARCH_PAUSE)
        response = await client.get(url)
    if response.status_code == 202:
        # The engine's "slow down" page (too many searches): never worked around, not even in
        # the browser, which gets the same page. Mavo rests before it searches again.
        _search_rest_until = time.monotonic() + SEARCH_REST
        return {"throttled": True}
    if response.status_code != 200:
        return {"needs_browser": f"the search page answered {response.status_code}"}
    parser = Results()
    parser.feed(response.text)
    parser.close()
    found = parser.results()
    if not found and "result" not in response.text:
        # Not a results page at all (a check page): the browser shows what it is.
        return {"needs_browser": "the search page showed no results"}
    return {"url": url, "results": found}


# The second search engine, used only while the first one asks Mavo to slow down. Both are the
# engines' official APIs, made for programs: Brave Search with the person's own key when they
# have added one ("brave-search" in Mavo's key store), otherwise Wikipedia's search, which needs
# no key. The search pages of other engines ask automated readers not to use them.
BRAVE_SEARCH = "https://api.search.brave.com/res/v1/web/search"
WIKI_SEARCH = "https://api.wikimedia.org/core/v1/wikipedia/en/search/page"
BACKUP_KEY = "brave-search"


def _plain_snippet(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text or "")).strip()[:300]


async def search_backup(query: str, key: str | None = None) -> dict | None:
    """The same search on the second engine: {"url", "results", "engine"}, or None when it
    could not answer either (it is never tried harder than once)."""
    from urllib.parse import quote, urlencode

    query = re.sub(r"\s*\bsite:\S+", " ", query).strip() if not key else query
    if not query:
        return None
    async with httpx.AsyncClient(
        timeout=TIMEOUT, headers={"User-Agent": AGENT}, follow_redirects=False
    ) as client:
        try:
            if key:
                url = f"{BRAVE_SEARCH}?{urlencode({'q': query, 'count': 10})}"
                await _polite(client, url, pause=SEARCH_PAUSE)
                response = await client.get(
                    url, headers={"X-Subscription-Token": key, "Accept": "application/json"}
                )
                if response.status_code != 200:
                    return None
                items = (response.json().get("web") or {}).get("results") or []
                found = [
                    {
                        "title": _plain_snippet(item.get("title", ""))[:200],
                        "url": item["url"],
                        "snippet": _plain_snippet(item.get("description", "")),
                    }
                    for item in items
                    if str(item.get("url", "")).startswith("https://")
                ]
                return {"url": BRAVE_SEARCH, "results": found[:10], "engine": "Brave Search"}
            url = f"{WIKI_SEARCH}?{urlencode({'q': query, 'limit': 10})}"
            await _polite(client, url, pause=SEARCH_PAUSE)
            response = await client.get(url)
            if response.status_code != 200:
                return None
            pages = response.json().get("pages") or []
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return None
    found = [
        {
            "title": str(page.get("title", ""))[:200],
            "url": "https://en.wikipedia.org/wiki/" + quote(str(page["key"])),
            "snippet": _plain_snippet(page.get("excerpt") or page.get("description") or ""),
        }
        for page in pages
        if page.get("key")
    ]
    return {"url": WIKI_SEARCH, "results": found[:10], "engine": "Wikipedia"}
