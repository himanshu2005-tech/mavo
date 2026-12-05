"""Real catalog layouts with registry metadata and fake APIs; no provider/model calls."""

import asyncio
from urllib.parse import urlsplit

from playwright.async_api import async_playwright

from mavo.action_registry import get_action
from mavo.desktop_actions import installed_browsers


async def main():
    origin = "http://127.0.0.1:1432"
    tags = []
    for key in ["calendar.create", "gmail.send", "files.delete"]:
        spec = get_action(key)
        tags.append({
            **spec.describe(), "label": spec.label, "description": spec.result_contract,
            "kind": "action", "uses_model": False, "available": key != "gmail.send",
            "blocked": "This Crew has not been granted email sending." if key == "gmail.send" else None,
        })
    failures, blocked = [], []
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=next(iter(installed_browsers().values())), headless=True
        )
        page = await browser.new_page(reduced_motion="reduce")
        page.on("pageerror", lambda error: failures.append(str(error)))

        async def fence(route):
            url = urlsplit(route.request.url)
            if url.netloc != urlsplit(origin).netloc or "/api/" in url.path:
                blocked.append(url.path)
                await route.abort()
            else:
                await route.continue_()

        await page.route("**/*", fence)
        await page.goto(origin + "/preview.html?view=contracts-fixture")
        await page.evaluate("async()=>{window.contracts=await import('/scripts/action-contracts-probe.tsx')}")
        for theme in ["dark", "light"]:
            for width, height in [(1440, 900), (768, 640), (360, 460)]:
                await page.set_viewport_size({"width": width, "height": height})
                await page.evaluate("x=>window.contracts.mountContracts(x.tags,x.theme)", {"tags": tags, "theme": theme})
                await page.get_by_role("button", name="Tools & action tags", exact=True).click()
                await page.locator(".tool-tag").first.wait_for()
                await page.locator(".tool-tag summary").first.click()
                opened = page.locator('.tool-tag[open]')
                await opened.get_by_text("Success means", exact=True).wait_for()
                assert await opened.get_by_text("If interrupted", exact=True).is_visible()
                assert await page.locator("#action-contracts-probe").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                search = page.get_by_label("Find a tool", exact=True)
                await search.fill("gmail.send")
                assert await page.locator(".tool-tag").count() == 1
                await page.locator(".tool-tag summary").click()
                assert await page.get_by_text("This Crew has not been granted email sending.", exact=True).is_visible()
                assert await page.get_by_role("switch").count() == 0
                await search.fill("files.delete")
                await page.locator(".tool-tag summary").click()
                await page.get_by_text("This action always needs your confirmation.", exact=True).wait_for()
                assert not await page.evaluate("window.contracts.unexpectedOperations()")
        assert not failures, failures
        assert not blocked, blocked
        await browser.close()
    print("PASS: registry-backed contracts, retries, mandatory confirmation, search, denied access and six theme/window layouts; no live actions or model calls.")


asyncio.run(main())
