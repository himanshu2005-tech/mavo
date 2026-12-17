"""browser.fetch: reading a public page or PDF without Mavo's browser (web_fetch.py)."""

import asyncio
import json

import httpx
import pytest

from mavo import web_fetch
from mavo.desktop_actions import DesktopActions

PAGE = """<!doctype html><html><head><title>Plans and prices</title>
<script>var hidden = "never shown";</script><style>.x{color:red}</style></head>
<body><h1>Plans</h1><p>Pick a plan that suits you. We bill monthly and you can stop any time,
with no fees for leaving and no questions asked. Every plan includes support by email.</p>
<table><tr><th>Plan</th><th>Price</th></tr>
<tr><td>Basic</td><td>$5</td></tr><tr><td>Pro</td><td>$12</td></tr></table>
<a href="/docs/start">Getting started</a> <a href="#top">Top</a>
<a href="https://other.example.org/x">Partner</a>
<p>Questions about invoices, refunds or team plans are answered within one working day.</p>
</body></html>"""

SIGN_IN = """<html><head><title>Sign in</title></head><body><form>
<input name="user"><input type="password" name="pw"></form>""" + "<p>Welcome back.</p>" * 30 + (
    "</body></html>"
)


def tiny_pdf(text: str) -> bytes:
    """A one-page PDF whose page says `text` (written by hand: no PDF writer is installed)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return out


@pytest.fixture
def site(monkeypatch):
    """Pages served by a fake site; every host is public unless it is called private.example."""
    pages: dict[str, httpx.Response] = {}
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return pages.get(str(request.url)) or httpx.Response(404)

    real = httpx.AsyncClient

    def client(*args, **kwargs):
        return real(*args, transport=httpx.MockTransport(handler), **kwargs)

    async def public_host(host):
        if host == "private.example":
            raise ValueError("Browser actions cannot access local or private networks")
        return "93.184.216.34"

    monkeypatch.setattr(web_fetch.httpx, "AsyncClient", client)
    monkeypatch.setattr("mavo.desktop_actions.public_host", public_host)
    monkeypatch.setattr(web_fetch, "PAUSE", 0)
    monkeypatch.setattr(web_fetch, "SEARCH_PAUSE", 0)
    monkeypatch.setattr(web_fetch, "_search_rest_until", 0.0)
    web_fetch._robots.clear()
    web_fetch._last_request.clear()
    return pages, asked


def fetch(url, domains=("shop.example",), unrestricted=False):
    return asyncio.run(web_fetch.fetch_page(url, list(domains), unrestricted))


def test_a_page_reads_like_a_browser_read(site):
    pages, _ = site
    pages["https://shop.example/plans"] = httpx.Response(
        200, text=PAGE, headers={"content-type": "text/html; charset=utf-8"}
    )
    result = fetch("https://shop.example/plans")
    view = result["view"]
    assert view.startswith("PAGE https://shop.example/plans — Plans and prices")
    assert "HEADINGS: Plans" in view
    assert "TABLE 1 (2 rows): Plan | Price" in view
    assert "  1. Basic | $5" in view and "  2. Pro | $12" in view
    assert "Getting started → https://shop.example/docs/start" in view
    assert "#top" not in view
    assert "never shown" not in view and "color:red" not in view
    assert result["tables"][0]["rows"] == [["Basic", "$5"], ["Pro", "$12"]]


def test_a_pdf_is_read_page_by_page(site):
    pages, _ = site
    pages["https://shop.example/syllabus.pdf"] = httpx.Response(
        200,
        content=tiny_pdf("Section 1 Engineering Mathematics and Discrete Structures"),
        headers={"content-type": "application/pdf"},
    )
    result = fetch("https://shop.example/syllabus.pdf")
    assert result["kind"] == "pdf"
    assert "[page 1]" in result["text"]
    assert "Engineering Mathematics" in result["view"]


def test_a_sign_in_page_goes_to_the_browser(site):
    pages, _ = site
    pages["https://shop.example/account"] = httpx.Response(
        200, text=SIGN_IN, headers={"content-type": "text/html"}
    )
    assert fetch("https://shop.example/account")["needs_browser"] == "the page asks for a sign-in"


def test_a_page_built_by_scripts_goes_to_the_browser(site):
    pages, _ = site
    pages["https://shop.example/app"] = httpx.Response(
        200,
        text="<html><body><div id=root></div><noscript>Enable JavaScript</noscript></body></html>",
        headers={"content-type": "text/html"},
    )
    assert "needs_browser" in fetch("https://shop.example/app")


def test_sites_outside_the_rule_and_private_networks_are_refused(site):
    pages, _ = site
    with pytest.raises(ValueError, match="outside the approved scope"):
        fetch("https://elsewhere.example/plans")
    with pytest.raises(ValueError, match="HTTPS"):
        fetch("http://shop.example/plans")
    # A redirect is checked again: an allowed site cannot hand the reader to a private address.
    pages["https://shop.example/go"] = httpx.Response(
        302, headers={"location": "https://private.example/admin"}
    )
    with pytest.raises(ValueError, match="private networks"):
        fetch("https://shop.example/go", unrestricted=True)


def test_robots_rules_are_followed(site):
    pages, asked = site
    pages["https://shop.example/robots.txt"] = httpx.Response(
        200, text="User-agent: *\nDisallow: /private/\n"
    )
    pages["https://shop.example/private/list"] = httpx.Response(200, text=PAGE)
    with pytest.raises(ValueError, match="asks automated readers not to"):
        fetch("https://shop.example/private/list")
    assert "https://shop.example/private/list" not in asked


def test_a_missing_page_says_so(site):
    with pytest.raises(ValueError, match="404"):
        fetch("https://shop.example/gone")


def test_a_page_only_the_browser_shows_is_opened_there():
    desktop = DesktopActions.__new__(DesktopActions)
    done = []

    async def browser(operation, args, rule, owner, scope_guard=None):
        done.append((operation, args))
        return {"url": "https://shop.example/account", "view": "PAGE ...", "text": "Hello"}

    async def needs_browser(url, domains, unrestricted=False):
        return {"needs_browser": "the page asks for a sign-in", "url": url}

    desktop.browser = browser
    rule = {"mode": "restricted", "domains": ["shop.example"]}
    import mavo.web_fetch as module

    real, module.fetch_page = module.fetch_page, needs_browser
    try:
        result = asyncio.run(
            desktop.fetch({"url": "https://shop.example/account"}, rule, "crew-1")
        )
    finally:
        module.fetch_page = real
    assert [op for op, _ in done] == ["browser.open", "browser.read"]
    assert result["read_with"] == "the browser, because the page asks for a sign-in"


def test_reading_without_the_browser_follows_the_open_page_rule():
    from mavo.action_rules import BUILT_IN
    from mavo.connectors.catalog import action_grant
    from mavo.google_actions import listed

    assert action_grant("browser.fetch") == "action:browser.open"
    assert "browser.fetch" in BUILT_IN  # never its own switch in Action rules
    assert listed("browser.fetch", {"actions": ["browser.open", "browser.read"]})
    assert not listed("browser.fetch", {"actions": ["browser.read"]})


def test_the_rule_for_opening_pages_is_the_one_read(tmp_path):
    from mavo.action_rules import ActionRules

    class Session:
        info: dict = {}

        def get(self, model, key):
            self.asked = key

    session = Session()
    ActionRules.read(ActionRules.__new__(ActionRules), session, "browser.fetch")
    assert session.asked == "action:core:browser.open"


def test_a_broken_certificate_is_said_plainly(monkeypatch):
    desktop = DesktopActions.__new__(DesktopActions)

    async def broken(url, domains, unrestricted=False):
        raise httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")

    monkeypatch.setattr(web_fetch, "fetch_page", broken)
    with pytest.raises(ValueError, match="security certificate is not valid"):
        asyncio.run(
            desktop.fetch(
                {"url": "https://bad.example/a.pdf"}, {"mode": "unrestricted", "domains": []}, "c"
            )
        )


def test_a_report_beside_the_summary_is_kept_but_an_action_field_is_not():
    """A researcher's reply with "report" beside its summary failed the whole GATE task."""
    from pydantic import ValidationError

    from mavo.crew_workers import parse_checkpoint

    kept = parse_checkpoint(
        '{"state": "wait_for_next_review", "summary": "Done", "report": "Algorithms 8 marks"}', {}
    )
    assert "Algorithms 8 marks" in kept.summary and not kept.actions
    with pytest.raises(ValidationError):
        parse_checkpoint('{"state": "continue", "summary": "x", "shell": "run"}', {})


SEARCH_PAGE = """<html><body>
<div class="result results_links result--ad"><a class="result__a" href="https://ads.example/x">Ad</a></div>
<div class="result results_links"><h2><a class="result__a"
 href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fgate2025.iitr.ac.in%2Fsyllabus.html&amp;rut=1">GATE
 2025 syllabus</a></h2><a class="result__snippet" href="#">Official <b>CS</b> syllabus</a></div>
<div class="result results_links"><a class="result__a"
 href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fpapers&amp;rut=2">Papers</a></div>
</body></html>"""


def test_a_search_reads_its_results_without_the_browser(site):
    pages, _ = site
    pages["https://html.duckduckgo.com/html/?q=gate+syllabus"] = httpx.Response(
        200, text=SEARCH_PAGE
    )
    found = asyncio.run(web_fetch.search_web("gate syllabus"))
    assert [r["url"] for r in found["results"]] == [
        "https://gate2025.iitr.ac.in/syllabus.html",
        "https://example.org/papers",
    ]
    assert found["results"][0]["title"] == "GATE 2025 syllabus"
    assert found["results"][0]["snippet"] == "Official CS syllabus"
    # A check page or no results: the browser searches instead.
    pages["https://html.duckduckgo.com/html/?q=nothing"] = httpx.Response(200, text="<p>?</p>")
    assert "needs_browser" in asyncio.run(web_fetch.search_web("nothing"))


@pytest.mark.parametrize(
    "title,instructions,actions,browserless",
    [
        ("Research GATE", "Analyze the syllabus and papers", ["browser.search", "browser.open"],
         True),
        ("Read prices", "Read example.com pricing", ["browser.open", "browser.read"], True),
        ("Check credits", "Read my credits balance", ["browser.open", "browser.read"], False),
        # "Portal" or "dashboard" of no one in particular is a public site.
        ("Collect syllabus", "Search a trusted educational portal or the official dashboard",
         ["browser.search", "browser.open", "browser.read"], True),
        ("Check usage", "Open your provider dashboard and read the usage",
         ["browser.open", "browser.read"], False),
        ("Get bill", "Sign in and read the latest bill", ["browser.open", "browser.read"], False),
        ("Apply", "Fill in the job form", ["browser.open", "browser.fill"], False),
    ],
)
def test_public_research_reads_without_the_browser(title, instructions, actions, browserless):
    """The browser opens only for the person's own pages; everything else is searched and read
    directly."""
    from mavo.task_plan import RESEARCH_WAY, TaskPlan

    step = TaskPlan.model_validate(
        {
            "title": "t",
            "deliver": "d",
            "steps": [
                {
                    "id": "a",
                    "kind": "agent",
                    "title": title,
                    "instructions": instructions,
                    "actions": actions,
                }
            ],
        }
    ).steps[0]
    opens = {"browser.open", "browser.read"} & set(step.actions)
    assert (not opens and "browser.fetch" in step.actions) is browserless
    assert (RESEARCH_WAY in step.instructions) is browserless


def whole_plan(step: dict):
    from mavo.task_plan import TaskPlan

    return TaskPlan.model_validate({"title": "t", "deliver": "d", "steps": [{"id": "a", **step}]})


def plan_step(step: dict):
    return whole_plan(step).steps[0]


@pytest.mark.parametrize(
    "kind,title,instructions,actions",
    [
        # Research of every kind, filed in Notion, a draft, a file or nowhere.
        ("agent", "Compare the top 5 note-taking apps", "Compare pricing and features, then "
         "create a Notion database of them.", ["notion.create_database"]),
        ("agent", "Find laptops under 60000", "Find the best laptops and their specs, and draft "
         "an email with a short list.", ["gmail.draft"]),
        ("agent", "Research competitors", "Research our competitors in the CRM market and write "
         "a report file.", ["files.write"]),
        ("agent", "Analyze AI news", "Analyze this week's AI news and create a Notion page.",
         ["notion.search", "notion.create_page"]),
        ("helper", "Find scholarships", "Find scholarships for master's programs in Germany.",
         []),
        ("helper", "Compare flights", "Compare flights from Delhi to Goa next month.", []),
        ("helper", "Look up the visa rules", "Look up the current visa rules for Japan.", []),
        ("helper", "Survey Python web frameworks", "Survey the main frameworks.", []),
    ],
)
def test_any_research_step_can_search_and_read_the_web(kind, title, instructions, actions):
    """Not only an exam: any step that has to find things out is given search and the reader,
    and keeps the tools it files its findings with."""
    plan = whole_plan(
        {"kind": kind, "title": title, "instructions": instructions, "actions": actions}
    )
    step = plan.steps[0]
    assert step.kind == "agent"
    assert {"browser.search", "browser.fetch"} <= set(step.actions)
    # A draft or event is made by Mavo in a step after, from what the agent lists.
    later = {s.operation for s in plan.steps[1:] if s.kind == "act"}
    assert set(actions) <= set(step.actions) | later
    assert "browser.open" not in step.actions


@pytest.mark.parametrize(
    "step",
    [
        # Works on what an earlier step gave it.
        {"kind": "agent", "title": "Create the Notion database", "instructions": "Create it "
         "from the rows supplied by the previous step.", "actions": ["notion.create_database"]},
        # The person's own mail: not the web.
        {"kind": "agent", "title": "Find emails from my manager", "instructions": "Find the "
         "details of recent emails.", "google": ["gmail"], "actions": []},
        # Their own files.
        {"kind": "agent", "title": "Find reports", "instructions": "Find the reports in my "
         "Documents folder.", "actions": ["files.list", "files.read"]},
        # Nothing to find out.
        {"kind": "agent", "title": "Make the page", "instructions": "Create a Notion page "
         "titled Groceries.", "actions": ["notion.create_page"]},
        # A write-up of what it was given.
        {"kind": "helper", "title": "Summarize", "instructions": "Summarize the findings.",
         "uses": ["x"]},
    ],
)
def test_work_on_the_persons_own_things_or_given_input_gets_no_web_search(step):
    made = plan_step(step)
    assert "browser.search" not in made.actions


def test_searches_are_not_repeated_or_made_endlessly_without_reading():
    """A GATE task made 449 searches in 50 minutes, the same ones up to four times, and read no
    page; the search engine then refused them all."""
    desktop = DesktopActions.__new__(DesktopActions)
    found = {"results": [{"title": "GATE", "url": "https://a.example", "snippet": ""}]}
    first = {"query": "gate syllabus"}
    assert desktop.searched_before("agent", first) is None
    desktop.remember_search("agent", first, found)
    again = desktop.searched_before("agent", {"query": "GATE  Syllabus"})
    assert again["results"] == found["results"] and "already made this search" in again["repeated"]
    for n in range(DesktopActions.SEARCHES_BEFORE_READING - 1):
        assert desktop.searched_before("agent", {"query": f"other {n}"}) is None
    with pytest.raises(ValueError, match="without reading a page"):
        desktop.searched_before("agent", {"query": "one more"})
    # Another agent is counted on its own.
    assert desktop.searched_before("someone else", {"query": "one more"}) is None


def test_the_same_search_reworded_is_a_repeat_and_searching_has_an_end():
    """A research agent read 203 pages through 71 searches, most the same words reordered, and
    never wrote its answer."""
    desktop = DesktopActions.__new__(DesktopActions)
    found = {"results": [{"title": "Laptops", "url": "https://a.example", "snippet": ""}]}
    first = {"query": "best laptops under 60000 India 2026 review"}
    assert desktop.searched_before("agent", first) is None
    desktop.remember_search("agent", first, found)
    for same in (
        "review best laptops 2026 India under 60000",
        "best laptops under 60000 India 2026 review site:example.com",
        "best laptops under 60000 India 2026 reviews",  # one word of nine changed
    ):
        assert desktop.searched_before("agent", {"query": same})["results"] == found["results"]
    assert desktop.searched_before("agent", {"query": "best phones under 20000"}) is None
    desktop.searches_unread["agent"] = 0
    for n in range(DesktopActions.SEARCHES_PER_HOUR - 2):
        desktop.searches_unread["agent"] = 0  # it reads between searches
        assert desktop.searched_before("agent", {"query": f"topic number {n} alpha"}) is None
    with pytest.raises(ValueError, match="write your answer now"):
        desktop.searched_before("agent", {"query": "something else entirely"})


def test_a_field_given_once_per_batch_is_moved_up_from_each_item():
    """Ten batches of database rows were refused: "parent" written on each row, where the tool
    takes it once for all of them."""
    from mavo.mcp_connectors import hoisted

    schema = {
        "properties": {
            "parent": {"type": "object"},
            "pages": {"type": "array", "items": {"properties": {"properties": {}}}},
        }
    }
    parent = {"data_source_id": "abc"}
    rows = [{"parent": parent, "properties": {"Name": n}} for n in ("a", "b")]
    fixed = hoisted({"pages": rows}, schema)
    assert fixed["parent"] == parent and all("parent" not in p for p in fixed["pages"])
    # Rows with different parents, or a different parent above them, are left as written.
    mixed = [rows[0], {**rows[1], "parent": {"data_source_id": "other"}}]
    assert hoisted({"pages": mixed}, schema)["pages"] == mixed
    assert "parent" in hoisted({"parent": {"page_id": "x"}, "pages": rows}, schema)["pages"][0]
    # A field the items take themselves stays on them.
    own = {"properties": {**schema["properties"], "pages": {"items": {"properties": {
        "parent": {}, "properties": {}}}}}}
    assert hoisted({"pages": rows}, own) == {"pages": rows}


def test_a_slow_down_page_is_never_worked_around(site):
    pages, _ = site
    pages["https://html.duckduckgo.com/html/?q=many"] = httpx.Response(202, text="slow down")
    assert asyncio.run(web_fetch.search_web("many")) == {"throttled": True}
    # Then it rests: the next search is not sent at all while the rest has long to go.
    pages["https://html.duckduckgo.com/html/?q=other"] = httpx.Response(200, text="results")
    sent = len(site[1])
    assert asyncio.run(web_fetch.search_web("other")) == {"throttled": True}
    assert len(site[1]) == sent


def test_a_search_comes_back_with_its_top_results_read(monkeypatch):
    """Small models searched 23 times and never read a page: each search now brings back what
    its best results say, one page per site, within the rules for reading pages."""
    desktop = DesktopActions.__new__(DesktopActions)
    results = [
        {"title": "A", "url": "https://a.example/1", "snippet": ""},
        {"title": "A again", "url": "https://www.a.example/2", "snippet": ""},
        {"title": "B", "url": "https://b.example/", "snippet": ""},
        {"title": "Signed in", "url": "https://c.example/", "snippet": ""},
        {"title": "D", "url": "https://d.example/", "snippet": ""},
    ]
    read = []

    async def page(url, domains, unrestricted=False):
        read.append(url)
        if "c.example" in url:
            return {"needs_browser": "the page asks for a sign-in", "url": url}
        return {"url": url, "title": url, "view": "PAGE " + url}

    monkeypatch.setattr(web_fetch, "fetch_page", page)
    pages = asyncio.run(desktop.read_results(results, {"mode": "unrestricted", "domains": []}))
    assert read == ["https://a.example/1", "https://b.example/", "https://c.example/"]
    assert [p["url"] for p in pages] == ["https://a.example/1", "https://b.example/"]
    # A limited rule reads only its own sites.
    read.clear()
    asyncio.run(desktop.read_results(results, {"mode": "restricted", "domains": ["b.example"]}))
    assert read == ["https://b.example/"]


def test_when_the_engine_asks_for_a_rest_the_second_engine_searches(monkeypatch):
    """The search engine refused a research task's searches and the task found nothing."""
    asked = []

    async def throttled(query, recent=None):
        return {"throttled": True}

    async def backup(query, key=None):
        asked.append((query, key))
        found = [{"title": "Laptop", "url": "https://en.wikipedia.org/wiki/Laptop", "snippet": ""}]
        return {"url": "w", "results": found, "engine": "Wikipedia"}

    async def no_pages(self, results, rule):
        return []

    monkeypatch.setattr(web_fetch, "search_web", throttled)
    monkeypatch.setattr(web_fetch, "search_backup", backup)
    monkeypatch.setattr(DesktopActions, "read_results", no_pages)
    desktop = DesktopActions.__new__(DesktopActions)
    found = asyncio.run(desktop.real_search_plainly({"query": "laptop battery life"}))
    assert found["engine"] == "Wikipedia" and found["results"][0]["url"].endswith("/Laptop")
    assert "Wikipedia only" in found["note"] and asked == [("laptop battery life", None)]
    # With the person's own key, the keyed engine is asked.
    desktop.search_key = lambda: "k-123"
    asyncio.run(desktop.real_search_plainly({"query": "laptop battery life"}))
    assert asked[-1] == ("laptop battery life", "k-123")

    # When the second engine cannot answer either, the agent is told to slow down, as before.
    async def nothing(query, key=None):
        return None

    monkeypatch.setattr(web_fetch, "search_backup", nothing)
    with pytest.raises(ValueError, match="slow down"):
        asyncio.run(desktop.real_search_plainly({"query": "laptop battery life"}))


def test_the_second_engines_answers_are_read_as_results(site):
    pages, asked = site
    pages[
        "https://api.wikimedia.org/core/v1/wikipedia/en/search/page?q=solar+panels&limit=10"
    ] = httpx.Response(
        200,
        json={"pages": [{"key": "Solar_panel", "title": "Solar panel",
                         "excerpt": "A <span class=\"searchmatch\">solar</span> panel"}]},
    )
    found = asyncio.run(web_fetch.search_backup("solar panels site:example.com"))
    assert found["engine"] == "Wikipedia"
    assert found["results"] == [
        {"title": "Solar panel", "url": "https://en.wikipedia.org/wiki/Solar_panel",
         "snippet": "A solar panel"}
    ]
    pages["https://api.search.brave.com/res/v1/web/search?q=solar+panels&count=10"] = (
        httpx.Response(200, json={"web": {"results": [
            {"title": "<b>Solar</b> guide", "url": "https://a.example/s", "description": "d"},
            {"title": "Plain", "url": "http://insecure.example/", "description": "x"},
        ]}})
    )
    keyed = asyncio.run(web_fetch.search_backup("solar panels", "k"))
    assert keyed["engine"] == "Brave Search"
    assert [r["url"] for r in keyed["results"]] == ["https://a.example/s"]
    assert keyed["results"][0]["title"] == "Solar guide"
    pages["https://api.search.brave.com/res/v1/web/search?q=nope&count=10"] = httpx.Response(401)
    assert asyncio.run(web_fetch.search_backup("nope", "bad")) is None


def test_a_page_asked_for_in_the_browser_is_read_by_an_agent_that_reads_pages():
    """A research task stopped with "open a web page is disabled" and asked the person to change
    its access, though it could read any public page."""
    from mavo.crew_workers import parse_checkpoint

    reply = json.dumps({
        "state": "continue", "summary": "Reading the syllabus.",
        "actions": [
            {"operation": "browser.open", "arguments": {"url": "https://gate.example.org/cs"}},
        ],
    })
    reads = parse_checkpoint(reply, ["browser.search", "browser.fetch"])
    assert [(a.operation, a.arguments) for a in reads.actions] == [
        ("browser.fetch", {"url": "https://gate.example.org/cs"}),
    ]
    # An agent given the browser keeps it; one without the reader is refused as before.
    kept = parse_checkpoint(reply, ["browser.open", "browser.fetch"])
    assert [a.operation for a in kept.actions] == ["browser.open"]
    refused = parse_checkpoint(reply, ["browser.search"])
    assert refused.actions[0].operation == "browser.open"


def test_a_search_card_carries_its_results_to_open():
    from mavo.browse_cards import card_of

    found = [{"title": f"R{n}", "url": f"https://r{n}.example/", "snippet": ""} for n in range(12)]
    found.append({"title": "plain", "url": "http://insecure.example/", "snippet": ""})
    card = card_of(
        "browser.search", {"query": "q"},
        {"status": "completed", "result": {"results": found, "engine": "Wikipedia"}},
    )
    assert card["result"] == "13 results (from Wikipedia)"
    assert len(card["links"]) == 10 and card["links"][0] == {"title": "R0", "url": "https://r0.example/"}
    failed = card_of("browser.search", {"query": "q"}, {"status": "failed", "error": "slow"})
    assert "links" not in failed
    read = card_of(
        "browser.fetch", {"url": "https://a.example/p"},
        {"status": "completed", "result": {"url": "https://a.example/p", "title": "Page"}},
    )
    assert read["about"] == "Page" and read["result"] == "a.example/p"
