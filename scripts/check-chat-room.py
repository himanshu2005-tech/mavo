"""Consumer room controls and layouts with fixtures only; no real API or paid inference."""
import asyncio
from pathlib import Path
from urllib.parse import urlsplit

from mavo.desktop_actions import installed_browsers
from playwright.async_api import async_playwright


async def main():
    origin = "http://127.0.0.1:1432"
    blocked, errors = [], []
    Path(".build").mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=next(iter(installed_browsers().values())), headless=True)
        page = await browser.new_page(viewport={"width":1440,"height":900}, reduced_motion="reduce")
        page.on("pageerror", lambda error: errors.append(str(error)))
        async def fence(route):
            address = urlsplit(route.request.url)
            if address.netloc != urlsplit(origin).netloc or "/api/" in address.path:
                blocked.append(address.path)
                await route.abort()
            else:
                await route.continue_()
        await page.route("**/*", fence)
        await page.goto(origin+"/preview.html?view=room-fixture")
        await page.evaluate("async()=>{window.roomProbe=await import('/scripts/chat-room-probe.tsx')}")
        for theme in ("dark","light"):
            for width,height in ((1920,1080),(1440,900),(1000,760),(768,640)):
                await page.set_viewport_size({"width":width,"height":height})
                await page.evaluate("t=>window.roomProbe.mountRoom({widthTheme:t})", theme)
                await page.get_by_role("button",name="Stop this run",exact=True).wait_for()
                await page.get_by_role("article",name="Agent update").wait_for()
                assert await page.locator(".room-update").first.evaluate("e=>getComputedStyle(e).boxShadow==='none' && getComputedStyle(e).borderLeftWidth==='0px'")
                assert "Agent update" in await page.locator(".room-update > header").first.inner_text()
                assert await page.get_by_role("complementary",name="What it does").is_visible()
                assert await page.get_by_text("Activity",exact=True).is_visible()
                assert not await page.locator(".room .la-work-details").get_attribute("open")
                for selector in (".home", ".room", ".room-chat", ".ask-thread"):
                    assert await page.locator(selector).first.evaluate("e=>e.scrollWidth<=e.clientWidth+1"), (width,selector)
                assert await page.get_by_role("button",name="Its settings",exact=True).is_visible()
                await page.get_by_label("Disappearing messages for all chats").select_option("0")
                assert (await page.evaluate("window.roomProbe.roomStats()"))["retention"] == 0
                await page.get_by_label("Disappearing messages for all chats").select_option("24")
                await page.get_by_role("button",name="Stop this run",exact=True).click()
                await page.wait_for_function("window.roomProbe.roomStats().stops===1")
                await page.wait_for_function("!document.querySelector('[aria-label=\"Stop this run\"]')")
                assert await page.get_by_role("button",name="Stop",exact=True).is_visible()  # future schedule remains on
                if width == 1440:
                    await page.screenshot(path=f".build/chat-room-{theme}.png", animations="disabled")
                assert not (await page.evaluate("window.roomProbe.roomStats()"))["attempted"]
        await page.evaluate("window.roomProbe.mountRoom({daily:true})")
        await page.get_by_text("Time for breakfast.",exact=True).wait_for()
        assert not await page.get_by_label("Ask Daily Flow Planner").count()
        assert not errors, errors
        assert not blocked, blocked
        print("PASS: 8 restored room layouts, workflow/activity controls, scheduled cards, stop-run, expiry controls, no accent borders, zero account/API calls.")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
