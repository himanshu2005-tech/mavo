"""Real React editor, fake versioned APIs. No live workspace or paid/provider calls."""
import asyncio
from urllib.parse import urlsplit

from playwright.async_api import async_playwright

from mavo.desktop_actions import installed_browsers


async def main():
    origin = "http://127.0.0.1:1432"
    errors, blocked = [], []
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=next(iter(installed_browsers().values())), headless=True
        )
        page = await browser.new_page(reduced_motion="reduce")
        page.on("pageerror", lambda error: errors.append(str(error)))

        async def fence(route):
            url = urlsplit(route.request.url)
            if url.netloc != urlsplit(origin).netloc or "/api/" in url.path:
                blocked.append(url.path)
                await route.abort()
            else:
                await route.continue_()

        await page.route("**/*", fence)
        await page.goto(origin + "/preview.html?view=instructions-fixture")
        await page.evaluate("async()=>{window.editor=await import('/scripts/agent-instructions-probe.tsx')}")
        for theme in ["dark", "light"]:
            for width, height in [(1440, 900), (768, 640), (360, 520)]:
                await page.set_viewport_size({"width":width,"height":height})
                await page.evaluate("t=>window.editor.mountInstructions(t)", theme)
                text = page.get_by_role("textbox", name="Instructions", exact=True)
                await text.fill("Read recent mail, summarize it and ask before changing anything.")
                await page.get_by_role("button",name="Next run only",exact=True).click()
                await page.get_by_role("button",name="Save instructions",exact=True).click()
                await page.get_by_text("Ready for the next run only",exact=True).wait_for()
                await page.get_by_role("button",name="Run now",exact=True).click()
                sent = await page.evaluate("window.editor.operations")
                assert sent[0]["scope"] == "run" and sent[-1] == "run", sent
                await page.get_by_role("button",name="All future runs",exact=True).click()
                await text.fill("A permanent, reviewed prompt " * 30)
                await page.get_by_role("button",name="Save instructions",exact=True).click()
                await page.get_by_text("Saved for all future runs",exact=True).wait_for()
                assert await page.locator("#instructions-probe").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                assert await page.locator(".configuration-instructions p").first.evaluate("e=>getComputedStyle(e).display") == "block"
                await page.get_by_role("button",name="Close",exact=True).click()
                assert await page.locator(".agent-instructions-reveal").get_attribute("inert") is not None
                assert not await page.evaluate("window.editor.unexpectedOperations()")
        await page.evaluate("window.editor.mountInstructions('dark',true)")
        await page.get_by_role("textbox",name="Instructions",exact=True).fill("Apply after the active run")
        await page.get_by_role("button",name="Save instructions",exact=True).click()
        await page.get_by_text("Saved — applies after the current run",exact=True).wait_for()
        assert await page.get_by_role("button",name="Run now",exact=True).is_disabled()
        await page.evaluate("window.editor.finishPending()")
        await page.get_by_text("Saved for all future runs",exact=True).wait_for(timeout=8000)
        assert await page.get_by_role("button",name="Run now",exact=True).is_enabled()
        await page.evaluate("async()=>{window.room=await import('/scripts/chat-room-probe.tsx')}")
        await page.locator("#instructions-probe").evaluate("e=>e.style.display='none'")
        for width, height in [(1440,900),(768,640)]:
            await page.set_viewport_size({"width":width,"height":height})
            await page.evaluate("window.room.mountRoom()")
            await page.get_by_role("button",name="Instructions",exact=True).click()
            await page.get_by_role("textbox",name="Instructions",exact=True).wait_for()
            for selector in [".room", ".room-head", ".room-chat"]:
                assert await page.locator(selector).evaluate("e=>e.scrollWidth<=e.clientWidth+1"), selector
            await page.screenshot(path=f".build/instructions-room-{width}.png")
            geometry = await page.locator(".ask-box").evaluate("e=>({bottom:e.getBoundingClientRect().bottom,height:document.documentElement.clientHeight})")
            assert geometry["bottom"] <= geometry["height"]+1, (width,geometry)
            await page.get_by_role("button",name="Close",exact=True).click()
            assert not (await page.evaluate("window.room.roomStats()")).get("attempted")
        assert not errors, errors
        assert not blocked, blocked
        await browser.close()
    print("PASS: scoped save, visible canonical prompt, Run now, deferred refresh, closed-panel focus and six window/theme layouts; no live API calls.")


asyncio.run(main())
