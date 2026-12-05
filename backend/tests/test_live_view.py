"""Watching Mavo's browser from the app: pictures of the page, what it is doing, and an outline
round what it is about to use that never gets in the page's way."""

import asyncio
import base64

from tests.test_browser_control import act
from tests.test_multi_agent import with_page

PAGE = """<html><body><h1>Jobs</h1>
<button id="go" onclick="window.pressed=(window.pressed||0)+1">Page 3</button>
<input id="q" aria-label="Search jobs"></body></html>"""


def test_the_app_gets_a_picture_of_the_page_and_only_a_newer_one_after():
    async def work(desktop, page):
        first = await desktop.live.look()
        assert first["open"] is True and first["url"] == "https://site.example.com/"
        assert base64.b64decode(first["frame"])[:2] == b"\xff\xd8", "a JPEG picture"
        same = await desktop.live.look(since=first["seq"])
        assert "frame" not in same, "an unchanged page is not sent again"
        await page.evaluate("document.querySelector('h1').textContent = 'Jobs, page 3'")
        for _ in range(30):
            newer = await desktop.live.look(since=first["seq"])
            if "frame" in newer:
                break
            await asyncio.sleep(0.1)
        assert "frame" in newer and newer["seq"] > first["seq"]
        await desktop.live.detach()

    with_page(PAGE, work)


def test_what_it_is_about_to_click_is_outlined_and_captioned_without_getting_in_the_way():
    async def work(desktop, page):
        read = await act(desktop, "browser.read")
        text_before = await page.inner_text("body")
        go = next(e for e in read["elements"] if e["name"] == "Page 3")
        result = await act(desktop, "browser.click", ref=go["ref"])
        assert await page.evaluate("window.pressed") == 1, "the outline lets the click through"
        assert await page.evaluate("!!document.getElementById('__mavo_doing')")
        assert await page.inner_text("body") == text_before, "invisible to the page's text"
        assert result["effect"]["changed"] is False, "and to Mavo's own check of what changed"
        assert desktop.doing["text"] == "Clicking “Page 3”" and desktop.doing["finished"]
        again = await act(desktop, "browser.read")
        assert [e["name"] for e in again["elements"]] == [e["name"] for e in read["elements"]]

    with_page(PAGE, work)


def test_captions_say_what_happens_in_plain_words():
    from mavo.desktop_actions import DesktopActions

    desktop = DesktopActions("unused")
    desktop.snapshot_targets = {"e7": "Search jobs"}
    assert desktop.caption("browser.fill", {"ref": "e7", "text": "secret"}) == (
        "Typing into “Search jobs”"
    ), "what is typed is never shown"
    assert desktop.caption("browser.navigate", {"goal": "back"}) == "Going back"
    assert desktop.caption("browser.wait", {"gone": "Loading"}) == "Waiting for “Loading” to go"
    assert desktop.caption("browser.open", {"url": "https://placements.example.com/jobs"}) == (
        "Opening placements.example.com"
    )
    assert desktop.caption("browser.read", {}) == "Reading the page"
