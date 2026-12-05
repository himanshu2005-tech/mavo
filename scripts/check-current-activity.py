"""Activity attention must reflect current runtime state, not historical tool failures."""

import asyncio
from urllib.parse import urlsplit

from mavo.desktop_actions import installed_browsers
from playwright.async_api import async_playwright


async def main():
    origin = "http://127.0.0.1:1432"
    errors, requests = [], []
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=next(iter(installed_browsers().values())), headless=True
        )
        page = await browser.new_page(viewport={"width": 1200, "height": 900}, reduced_motion="reduce")
        page.on("pageerror", lambda e: errors.append(str(e)))

        async def fence(route):
            address = urlsplit(route.request.url)
            if address.netloc != urlsplit(origin).netloc or "/api/" in address.path:
                requests.append(address.path)
                await route.abort()
            else:
                await route.continue_()

        await page.route("**/*", fence)
        await page.goto(origin + "/preview.html?view=current-activity-fixture&theme=dark")
        await page.evaluate("async()=>{window.activity=await import('/scripts/activity-current-probe.tsx')}")

        async def mount(real=False):
            await page.evaluate("real=>window.activity.mount(real)", real)
            await page.get_by_role("button", name="Refresh", exact=True).wait_for()
            await page.wait_for_function("!document.querySelector('.happened-bar>button').disabled")

        await mount()
        attention = page.get_by_role("region", name="Needs attention")
        assert await attention.locator(".trouble").count() == 1
        assert "Calendar authorization is required" in await attention.inner_text()
        assert "_agent_removed" not in await attention.inner_text()
        await page.get_by_role("button", name="Current problems", exact=True).click()
        assert await page.locator(".happened-day li").count() == 1
        assert "Google was disconnected" not in await page.locator(".happened").inner_text()
        await page.evaluate("window.activity.resolve()")
        await attention.wait_for(state="detached")
        await page.get_by_text("No current problems.", exact=True).wait_for()
        await page.get_by_role("button", name="Everything", exact=True).click()
        assert await page.locator(".happened-day li").count() == 2  # audit history preserved

        await mount()
        await page.evaluate("window.activity.remove()")
        await attention.wait_for(state="detached")
        # A failed refresh is visible; it cannot quietly turn unavailable data into success.
        await page.evaluate("window.activity.failRefresh()")
        await page.get_by_role("button", name="Refresh", exact=True).click()
        await page.get_by_role("alert").wait_for()
        assert "Fixture offline" in await page.get_by_role("alert").inner_text()
        assert await page.locator(".happened-day li").count() == 2
        assert "Everything worked" not in await page.locator(".happened").inner_text()

        await mount(True)
        await page.evaluate("window.activity.delayRefresh()")
        await page.get_by_role("button", name="Refresh", exact=True).click()
        await page.evaluate("window.activity.remove();window.activity.finishRefresh()")
        await page.wait_for_function("!document.querySelector('.happened-bar>button').disabled")
        assert not await attention.count()  # late snapshot must not restore deleted Crew

        await mount(True)
        await page.evaluate("window.activity.delayRefresh()")
        await page.get_by_role("button", name="Refresh", exact=True).click()
        await page.evaluate("window.activity.switchAccount();window.activity.finishRefresh()")
        await page.get_by_text("Nothing yet. What your agents do will show up here.", exact=True).wait_for()
        assert not await attention.count()
        assert not await page.locator(".happened-day li").count()
        assert not errors, errors
        assert not requests, requests
        print("PASS: current-only blockers/filter, immediate recovery/deletion, preserved audit history, visible refresh failure, late deletion/account-switch fencing; zero external requests.")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
