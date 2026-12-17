# ruff: noqa: E501
"""Browser control: clicking and typing the way real web apps need, and searches that count.

Found in the user's own runs: an agent clicked a Microsoft Forms control that a tip covered, four
times, and was told only "timed out"; text set in one go into a web app's editor showed on the
page but was never saved; and a fare search ran 26 searches without opening one result."""

import pytest

from mavo.task_plan import TaskPlan
from tests.test_multi_agent import SITE_RULE, with_page

CONTROLS = """<html><body>
<button id="go" onclick="document.title='CLICKED'">Go</button>
<div id="tip" style="position:fixed;inset:0;background:#fff8" aria-label="Tip: try the new designer"></div>
<div id="box" role="textbox" contenteditable="true" aria-label="Question title"></div>
<input id="plain" aria-label="Plain field">
<script>
// The tip goes away on Escape, as such tips do.
document.addEventListener('keydown', e => { if (e.key === 'Escape') document.getElementById('tip').remove(); });
// The editor keeps only what is typed, key by key, like a real web app.
const box = document.getElementById('box');
box.addEventListener('keydown', () => setTimeout(() => { window.saved = box.innerText; }, 0));
</script></body></html>"""

STUCK = """<html><body>
<button id="go" onclick="document.title='CLICKED'">Go</button>
<div role="dialog" aria-label="Before you continue" style="position:fixed;inset:0;background:#fff">
  Before you continue <button>Accept</button></div>
</body></html>"""

SEARCH = """<html><body>
<div class="result result--ad"><a class="result__a" href="https://duckduckgo.com/y.js?ad=1">Cheap tickets AD</a></div>
<div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Ferail.in%2Ftrains-between-stations%2Fhyderabad-hyb%2Fchennai-mas&rut=x">Hyderabad to Chennai trains</a>
  <a class="result__snippet">Sleeper   from Rs 395 on the Charminar Express.</a></div>
<div class="result"><a class="result__a" href="https://www.irctc.co.in/nget/train-search">IRCTC</a></div>
</body></html>"""


async def act(desktop, operation, **args):
    return await desktop.browser(operation, args, SITE_RULE, "t")


def test_numbered_page_navigation_does_not_match_the_jobs_menu_or_claim_same_url_failure():
    html = """<html><title>Jobs</title><body><h1>Jobs</h1>
      <button onclick="window.wrong=true">Jobs</button><table><tr><td id="row">First page</td></tr></table>
      <nav aria-label="Pagination"><button id="one" aria-current="page">1</button>
      <button id="two" onclick="document.getElementById('one').removeAttribute('aria-current');
        this.setAttribute('aria-current','page');document.getElementById('row').textContent='Second page';">2</button></nav>
    </body></html>"""

    async def work(desktop, page):
        assert not await desktop.reached("Jobs page 2")
        result = await act(desktop, "browser.navigate", goal="Jobs page 2")
        assert result["navigation"]["reached"] is True
        assert await page.locator("#row").inner_text() == "Second page"
        assert not await page.evaluate("!!window.wrong")

    with_page(html, work)


def test_missing_pagination_never_becomes_success_just_because_title_says_jobs():
    async def work(desktop, page):
        result = await act(desktop, "browser.navigate", goal="Jobs page 2")
        assert result["navigation"]["reached"] is False
        assert not await page.evaluate("!!window.wrong")

    with_page(
        '<html><title>Jobs</title><body><button onclick="window.wrong=true">Jobs</button></body></html>',
        work,
    )


def test_numbered_pagination_does_not_bypass_dangerous_link_filter():
    from mavo.desktop_actions import DesktopActions

    assert (
        DesktopActions.nav_score(
            "Jobs page 2",
            {
                "label": "2",
                "aria": "Page 2",
                "href": "/delete-account",
                "pagination": True,
            },
        )
        == 0
    )


def test_an_approved_element_cannot_silently_change_into_a_different_button():
    html = (
        """<html><body><button onclick="window.changed=true">View status</button></body></html>"""
    )

    async def work(desktop, page):
        result = await act(desktop, "browser.read")
        ref = result["elements"][0]["ref"]
        binding = {"ref": ref, "signature": desktop.snapshot_signatures[ref]}

        def guard():
            pass

        guard.browser_binding = binding
        await page.evaluate("document.querySelector('button').textContent='Apply now'")
        with pytest.raises(ValueError, match="approved browser element changed"):
            await desktop.browser("browser.click", {"ref": ref}, SITE_RULE, "t", guard)
        assert not await page.evaluate("!!window.changed")

    with_page(html, work)


def test_blocking_dialog_controls_are_prioritized_and_background_click_waits():
    html = """<html><body><button id="nav" onclick="document.title='Enquiries'">Enquiries</button>
    <div role="dialog" aria-label="Welcome" style="position:fixed;inset:0;background:white">
    <p>Choose a language or close this welcome message.</p>
    <button id="dismiss" onclick="this.parentElement.remove()">Close welcome</button></div></body></html>"""

    async def work(desktop, page):
        result = await act(desktop, "browser.read")
        assert result["dialogs"] and "VISIBLE DIALOG" in result["view"]
        assert result["elements"][0]["name"] == "Close welcome"
        with pytest.raises(ValueError, match="covers that element"):
            await act(desktop, "browser.click", selector="#nav")
        close = result["dialogs"][0]["controls"][0]["ref"]
        await act(desktop, "browser.click", ref=close)
        await act(desktop, "browser.click", selector="#nav")
        assert await page.title() == "Enquiries"

    with_page(html, work)


def test_pnr_like_form_types_and_submits_only_when_explicitly_clicked():
    html = """<html><body><form onsubmit="event.preventDefault();document.getElementById('result').textContent='Status: Confirmed for '+this.pnr.value">
    <label>PNR<input id="pnr" name="pnr" maxlength="10" required pattern="[0-9]{10}"></label>
    <button id="check" type="submit">Check status</button></form><p id="result"></p></body></html>"""

    async def work(desktop, page):
        await act(desktop, "browser.fill", selector="#pnr", text="1234567890")
        assert await page.inner_text("#result") == ""
        await act(desktop, "browser.click", selector="#check")
        result = await act(desktop, "browser.read")
        return result["text"]

    assert "Status: Confirmed for 1234567890" in with_page(html, work)


def test_placements_filter_pagination_and_job_details_are_read_after_changes():
    html = """<html><body><button id="filter" onclick="document.getElementById('jobs').innerHTML='<a id=detail href=#role>AI Intern · Open for applications</a>'">Open only</button>
    <div id="jobs">Design Intern · Closed</div><button id="next" onclick="document.getElementById('jobs').textContent='Backend Intern · Open for applications'">Next page</button></body></html>"""

    async def work(desktop, page):
        await act(desktop, "browser.click", selector="#filter")
        opened = await act(desktop, "browser.read")
        assert "AI Intern" in opened["text"] and "Design Intern" not in opened["text"]
        focused = await act(desktop, "browser.read", find="AI Intern")
        assert focused["find"]["matches"]
        await act(desktop, "browser.click", selector="#next")
        next_page = await act(desktop, "browser.read")
        assert "Backend Intern" in next_page["text"]

    with_page(html, work)


def test_a_click_under_a_tip_that_escape_closes_goes_through():
    async def work(desktop, page):
        await act(desktop, "browser.click", selector="#go")
        return await page.title()

    assert with_page(CONTROLS, work) == "CLICKED"


def test_a_click_under_a_dialog_says_what_is_in_the_way_not_just_timed_out():
    async def work(desktop, page):
        with pytest.raises(ValueError) as stopped:
            await act(desktop, "browser.click", selector="#go")
        return str(stopped.value), await page.title()

    message, title = with_page(STUCK, work)
    assert 'Something covers that element: "Before you continue' in message, message
    assert title != "CLICKED"  # nothing was clicked through the dialog


def test_text_typed_into_a_web_apps_editor_is_kept_and_a_plain_field_is_filled():
    async def work(desktop, page):
        await page.evaluate("document.getElementById('tip').remove()")
        await act(desktop, "browser.fill", selector="#box", text="Name")
        await act(desktop, "browser.fill", selector="#box", text="Email")  # replaces, not appends
        await act(desktop, "browser.fill", selector="#plain", text="hello")
        return await page.evaluate("window.saved"), await page.input_value("#plain")

    saved, plain = with_page(CONTROLS, work)
    assert saved == "Email" and plain == "hello"


def test_a_search_hands_back_its_results_with_their_real_addresses_and_no_ads():
    async def work(desktop, page):
        return await desktop.search_results()

    results = with_page(SEARCH, work)
    assert [r["url"] for r in results] == [
        "https://erail.in/trains-between-stations/hyderabad-hyb/chennai-mas",
        "https://www.irctc.co.in/nget/train-search",
    ]
    assert results[0]["title"] == "Hyderabad to Chennai trains"
    assert results[0]["snippet"] == "Sleeper from Rs 395 on the Charminar Express."


def test_an_agent_opens_one_page_per_step_so_none_is_opened_and_never_read(client, auth):
    """It opened four fare pages in one step; only the fourth was read."""
    from tests.test_tasks import (
        ANSWER,
        allow_browser,
        fake_site,
        plan,
        scripted,
        setup,
        start,
        wait,
    )
    from tests.test_tasks import step as task_step

    runtime = setup(client, auth)
    allow_browser(client, auth)
    visits = []
    fake_site(runtime, visits)
    four = {
        "state": "continue",
        "summary": "Opening the fare pages.",
        "next_step": "Read them",
        "actions": [
            {"operation": "browser.open", "arguments": {"url": f"https://forms.example.com/{n}"}}
            for n in range(4)
        ],
    }
    seen = scripted(runtime, crew=[four, ANSWER])
    done = wait(client, auth, start(client, auth, plan(task_step("s", "agent"), model_calls=8)))
    assert done["status"] == "done", done
    # The first page was opened and read in full; the others were left for the next step.
    assert [v[0] for v in visits] == ["browser.open", "browser.read"]
    assert visits[0][1]["url"].endswith("/0")
    assert "NOT RUN. One page per step" in seen["crew_prompts"][1]


def test_an_agent_that_searches_can_also_open_and_read_a_result():
    plan = {
        "title": "Fares",
        "deliver": "The fares",
        "final": "s",
        "steps": [
            {
                "id": "s",
                "kind": "agent",
                "title": "Search",
                "instructions": "Search for fares",
                "actions": ["browser.search", "browser.navigate"],
                "sites": ["html.duckduckgo.com"],
            }
        ],
    }
    actions = TaskPlan.model_validate(plan).steps[0].actions
    # Public research reads its results without the browser (browser.fetch).
    assert {"browser.search", "browser.fetch"} <= set(actions)


def test_an_agent_can_go_back_to_the_list_after_opening_one_listing_and_forward_again():
    """An agent read a jobs list of 20, opened one listing and could not get back: it reported
    one job of twenty. A click to another page says where it came from; "back" returns there and
    "forward" goes on again, through the browser's own history."""
    html = """<html><body><a id="job" href="/jobs/1">ZFunds - Hiring for 2027</a>
    <a id="other" href="/jobs/2">C-DOT - Paid internship</a></body></html>"""

    async def work(desktop, page):
        opened = await act(desktop, "browser.click", selector="#job")
        assert opened["url"].endswith("/jobs/1")
        assert opened["came_from"] == "https://site.example.com/"
        back = await act(desktop, "browser.navigate", goal="back")
        assert back["url"] == "https://site.example.com/"
        assert back["navigation"]["how"] == "back"
        again = await act(desktop, "browser.navigate", goal="Go forward")
        assert again["url"].endswith("/jobs/1")
        await act(desktop, "browser.navigate", goal="back")
        second = await act(desktop, "browser.click", selector="#other")
        assert second["url"].endswith("/jobs/2")

    with_page(html, work)
