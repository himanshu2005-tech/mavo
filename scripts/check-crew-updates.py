"""Real update card with fake APIs and network fences: no Google writes/model calls."""
import asyncio
from urllib.parse import urlsplit

from playwright.async_api import async_playwright

from mavo.desktop_actions import installed_browsers


async def main():
    origin="http://127.0.0.1:1432"
    errors,blocked=[],[]
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path=next(iter(installed_browsers().values())),headless=True)
        page=await browser.new_page(reduced_motion="reduce")
        page.on("pageerror",lambda error:errors.append(str(error)))
        async def fence(route):
            url=urlsplit(route.request.url)
            if url.netloc!=urlsplit(origin).netloc or "/api/" in url.path:
                blocked.append(url.path);await route.abort()
            else: await route.continue_()
        await page.route("**/*",fence)
        await page.goto(origin+"/preview.html?view=crew-update-fixture")
        await page.evaluate("async()=>{window.review=await import('/scripts/crew-update-probe.tsx')}")
        for theme in ["dark","light"]:
            for width,height in [(1440,900),(768,640),(360,520)]:
                await page.set_viewport_size({"width":width,"height":height})
                await page.evaluate("t=>window.review.mountReview(t)",theme)
                await page.get_by_role("button",name="Every time",exact=True).wait_for()
                assert not await page.get_by_role("heading",name="Required access",exact=True).count()
                await page.get_by_role("button",name="Every time",exact=True).click()
                await page.get_by_text("Every day at 21:20 · Local time",exact=True).wait_for()
                update=page.get_by_role("button",name="Update Crew",exact=True)
                assert await update.is_disabled()
                await page.get_by_role("checkbox",name="Calendar: Create, edit, or delete events",exact=True).check()
                assert await update.is_disabled()
                await page.get_by_label("calendar.create access",exact=True).select_option("unrestricted",force=True)
                assert await update.is_enabled()
                await update.click()
                await page.get_by_role("heading",name="Crew updated",exact=True).wait_for()
                assert await page.get_by_role("button",name="Run now",exact=True).is_visible()
                sent=await page.evaluate("window.review.calls")
                assert len(sent)==1 and sent[0]["scope"]=="persistent"
                assert sent[0]["grants"]==["google:calendar:read","google:calendar:write"]
                assert await page.locator("#crew-update-probe").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                assert not await page.evaluate("window.review.unexpectedOperations()")
        await page.evaluate("window.review.mountReview('dark',false)")
        await page.get_by_role("button",name="Once",exact=True).click()
        await page.get_by_text("Next run only. Your recurring instructions and schedule stay unchanged.",exact=True).wait_for()
        assert await page.get_by_role("button",name="Connect required account access",exact=True).is_visible()
        assert await page.get_by_role("button",name="Update Crew",exact=True).is_disabled()
        assert not errors,errors
        assert not blocked,blocked
        await browser.close()
    print("PASS: scope before permissions, explicit grants + action policy, saved review, consent blocker, six theme/window layouts; no live writes or AI calls.")


asyncio.run(main())
