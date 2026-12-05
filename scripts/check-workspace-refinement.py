"""Desktop chat UI QA using isolated fixtures. Never calls a backend or AI provider."""

import argparse
import asyncio
from pathlib import Path
from urllib.parse import urlsplit

from mavo.desktop_actions import installed_browsers
from playwright.async_api import async_playwright


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:1432")
    args = parser.parse_args()
    origin = args.url.rstrip("/")
    problems, calls = [], []
    Path(".build").mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=next(iter(installed_browsers().values())), headless=True
        )
        page = await browser.new_page(
            viewport={"width": 1440, "height": 900}, reduced_motion="reduce"
        )
        page.on("pageerror", lambda e: problems.append(str(e)))

        async def fence(route):
            address = urlsplit(route.request.url)
            if address.netloc != urlsplit(origin).netloc or "/api/" in address.path:
                calls.append(address.path)
                await route.abort()
            else:
                await route.continue_()

        await page.route("**/*", fence)
        await page.goto(origin + "/preview.html?view=refinement-fixture&theme=dark")
        await page.evaluate(
            "async () => { window.fixture = await import('/scripts/workspace-refinement-probe.tsx'); }"
        )

        async def mount(config=None):
            await page.evaluate("config => window.fixture.mountWorkspace(config)", config or {})
            await page.get_by_label("Message Mavo", exact=True).wait_for()
            if not (config or {}).get("slow"):
                await page.wait_for_function(
                    "!document.querySelector('[aria-label=\"Message Mavo\"]').disabled"
                )

        async def check_bounds():
            for selector in [
                ".home",
                ".home-bar",
                ".rooms",
                ".rooms-rail",
                ".rooms-main",
                ".composer",
            ]:
                element = page.locator(selector).first
                assert await element.evaluate("e => e.scrollWidth <= e.clientWidth + 1"), selector
                bounds = await element.bounding_box()
                size = page.viewport_size
                assert bounds and size and bounds["x"] >= -1
                assert bounds["x"] + bounds["width"] <= size["width"] + 1, selector
            assert not await page.locator(".agent-life").count()

        async def check_contrast():
            ratios = await page.evaluate("""() => {
              const context = document.createElement('canvas').getContext('2d');
              const rgb = color => { context.clearRect(0,0,1,1); context.fillStyle=color; context.fillRect(0,0,1,1); return [...context.getImageData(0,0,1,1).data].slice(0,3); };
              const luminance = color => rgb(color).map(c => { c/=255; return c<=.04045?c/12.92:((c+.055)/1.055)**2.4; }).reduce((s,c,i)=>s+c*[.2126,.7152,.0722][i],0);
              const ratio = (a,b) => { const [l,h]=[luminance(a),luminance(b)].sort((x,y)=>x-y); return (h+.05)/(l+.05); };
              const root = getComputedStyle(document.documentElement);
              const background=root.getPropertyValue('--background'), surface=root.getPropertyValue('--surface');
              return [
                ratio(getComputedStyle(document.querySelector('.chat-welcome p')).color,background),
                ratio(getComputedStyle(document.querySelector('.chat-starter')).color,background),
                ratio(getComputedStyle(document.querySelector('.mention-input'),'::placeholder').color,surface),
                ratio(getComputedStyle(document.querySelector('.composer-guidance')).color,surface)
              ];
            }""")
            assert all(ratio >= 4.5 for ratio in ratios), ratios

        sizes = [(1920, 1080), (1440, 900), (1280, 800), (920, 640), (768, 640)]
        for theme in ["dark", "light"]:
            await page.evaluate("theme => document.documentElement.dataset.theme = theme", theme)
            for width, height in sizes:
                await page.set_viewport_size({"width": width, "height": height})
                await mount()
                await page.get_by_role("heading", name="What can I help with?").wait_for()
                await check_bounds()
                await check_contrast()
                assert await page.locator(".chat-welcome-mark .glyph-body").evaluate(
                    "e => getComputedStyle(e).animationName === 'none'"
                )
                # One measure: the input and welcome align; no 1000px-wide prose on big displays.
                width_now = await page.locator(".composer").evaluate("e => e.clientWidth")
                assert width_now <= 720
                await page.screenshot(path=f".build/workspace-empty-{theme}-{width}.png")
                starter = page.get_by_role(
                    "button", name="Summarise my important mail every morning"
                )
                await starter.focus()
                await page.keyboard.press("Tab")
                await page.keyboard.press("Shift+Tab")
                assert await starter.evaluate("e => getComputedStyle(e).outlineStyle !== 'none'")
                await page.keyboard.press("Enter")
                assert (
                    await page.get_by_label("Message Mavo", exact=True).input_value()
                    == "Summarise my important mail every morning"
                )
                assert await page.evaluate("window.fixture.snapshot().attempted") == []
                await page.get_by_role("button", name="Collapse sidebar", exact=True).click()
                assert (
                    await page.locator(".rooms").get_attribute("data-sidebar-collapsed") == "true"
                )
                await check_bounds()
                await page.get_by_role("button", name="Expand sidebar", exact=True).click()
                await check_bounds()

        await page.set_viewport_size({"width": 1440, "height": 900})
        await page.evaluate("document.documentElement.dataset.theme = 'dark'")
        await mount({"history": True, "count": 4})
        assert not await page.locator(".rooms-rail .room-mavo, .rooms-rail .room-recent").count()
        await page.get_by_role("button", name="Chats", exact=True).click()
        await (
            page.get_by_role("navigation", name="Chats", exact=True)
            .get_by_role("button", name="Plan the week ahead", exact=True)
            .click()
        )
        await page.get_by_text("I can help you make a plan.", exact=False).wait_for()
        await check_bounds()
        await page.screenshot(path=".build/workspace-conversation.png")
        # The sidebar is agent-only; the top Chat tab returns to Core without
        # discarding its current conversation or requiring a duplicate sidebar row.
        await page.locator('.rooms-rail .room-row[aria-label^="Morning Brief:"]').click()
        await page.get_by_role("heading", name="Morning Brief", exact=True).wait_for()
        await page.get_by_role("tab", name="Chat", exact=True).click()
        await page.get_by_text("I can help you make a plan.", exact=False).wait_for()
        assert await page.evaluate("window.fixture.snapshot().activeConversationId") == "planning"
        await page.get_by_role("button", name="Chats", exact=True).click()
        long_title = page.locator(".chat-history-select").nth(1)
        await long_title.click()
        await page.get_by_text("A separate saved conversation.", exact=True).wait_for()
        assert await page.evaluate("window.fixture.snapshot().activeConversationId") == "research"
        await page.get_by_role("button", name="New chat", exact=True).click()
        await page.get_by_role("heading", name="What can I help with?").wait_for()
        # Existing ID-backed @ routing and keyboard selection must survive the composer changes.
        field = page.get_by_label("Message Mavo", exact=True)
        await field.fill("@Morning")
        await field.press("End")
        await page.get_by_role("listbox").wait_for()
        await field.press("Enter")
        assert "@Morning Brief" in await field.input_value()
        assert await page.get_by_label("Addressed Crew").is_visible()
        # Large multiline input stays readable and cannot cover the toolbar.
        await field.fill("A detailed request.\n" * 35)
        await field.press("End")
        assert await field.evaluate("e => e.clientHeight <= innerHeight * .4 + 2")
        await check_bounds()
        async with page.expect_file_chooser():
            await page.get_by_role("button", name="Attach files", exact=True).click()

        await page.evaluate("window.fixture.setPending()")
        await page.get_by_role("status", name="Thinking", exact=True).wait_for()
        assert await page.get_by_role("button", name="Send message", exact=True).is_disabled()
        await check_bounds()
        await page.evaluate("window.fixture.setFailure()")
        await page.get_by_role("alert", name="Mavo Core could not answer").wait_for()
        await check_bounds()
        await page.screenshot(path=".build/workspace-error.png")

        await mount({"offline": True})
        await page.get_by_text(
            "Assistant service is unavailable. Your saved work is unchanged.", exact=True
        ).wait_for()
        await field.fill("Keep this unsent draft")
        assert await page.get_by_role("button", name="Send message", exact=True).is_disabled()
        assert await field.input_value() == "Keep this unsent draft"
        await check_bounds()

        await mount({"slow": True})
        await page.get_by_text("Loading chats...", exact=True).wait_for()
        assert await field.is_disabled()
        await mount({"count": 100})
        await page.locator(".rooms-list").evaluate("e => e.scrollTop = e.scrollHeight")
        assert await page.get_by_role("button", name="New agent", exact=True).is_visible()
        await check_bounds()
        await page.set_viewport_size({"width": 920, "height": 640})
        await check_bounds()
        await field.fill("@")
        await field.press("End")
        menu = page.get_by_role("listbox", name="Your Crew")
        await menu.wait_for()
        for _ in range(7):
            await field.press("ArrowDown")
        bounds = await menu.bounding_box()
        assert bounds and bounds["y"] >= 0 and bounds["y"] + bounds["height"] <= 640
        active = menu.locator('[aria-selected="true"]')
        assert await active.evaluate(
            "e => { const p=e.closest('[role=listbox]').getBoundingClientRect(), r=e.getBoundingClientRect(); return r.top >= p.top && r.bottom <= p.bottom; }"
        )
        await field.press("Escape")
        await page.set_viewport_size({"width": 1440, "height": 900})
        await page.get_by_role("button", name="New agent", exact=True).click()
        assert await field.input_value() == "Make an agent that "
        # Header Connections and Chat/Map remain reachable with a large workspace.
        await page.get_by_role("button", name="Connections", exact=True).click()
        assert await page.evaluate("window.fixture.snapshot().page") == "resources"
        await mount({"count": 4})
        switch = page.get_by_role("tablist", name="Chat or map", exact=True)
        await switch.get_by_role("tab", name="Map", exact=True).click()
        await page.get_by_role("main", name="Your agents", exact=True).wait_for()
        await switch.get_by_role("tab", name="Map", exact=True).press("Home")
        assert (
            await switch.get_by_role("tab", name="Chat", exact=True).get_attribute("aria-selected")
            == "true"
        )
        await page.get_by_label("Message Mavo", exact=True).wait_for()
        assert not problems, problems
        assert not calls, calls
        await browser.close()
    print(
        "PASS: 10 theme/viewport combinations, sidebar, saved chats, suggestions, mentions, long input, attachments, pending/error/offline/loading states, 100-agent list and map navigation. No backend or paid AI requests."
    )


if __name__ == "__main__":
    asyncio.run(main())
