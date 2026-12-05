"""Browser QA for the production React download site. No desktop API or paid AI access."""

import argparse
import asyncio
from pathlib import Path
from urllib.parse import urlsplit

from mavo.desktop_actions import installed_browsers
from playwright.async_api import async_playwright


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:1435")
    args = parser.parse_args()
    base = args.url.rstrip("/")
    errors, unexpected = [], []
    Path(".build").mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=next(iter(installed_browsers().values())), headless=True
        )
        page = await browser.new_page(
            viewport={"width": 1440, "height": 1000}, reduced_motion="reduce"
        )
        page.on("pageerror", lambda error: errors.append(str(error)))

        async def fence(route):
            url = urlsplit(route.request.url)
            if (
                url.hostname != urlsplit(base).hostname
                or url.port != urlsplit(base).port
                or "/api/" in url.path
            ):
                unexpected.append(url.path)
                await route.abort()
            else:
                await route.continue_()

        await page.route("**/*", fence)
        response = await page.goto(base)
        assert response and response.status == 200
        assert await page.locator('meta[http-equiv="Content-Security-Policy"]').count() == 1
        for width in [1440, 1024, 768, 390, 320]:
            await page.set_viewport_size({"width": width, "height": 900})
            assert await page.locator("html").evaluate("e => e.scrollWidth <= innerWidth + 1"), (
                width
            )
            await page.get_by_role("tab", name="Stay curious").click()
            assert (
                await page.get_by_role("tabpanel")
                .get_by_text("Keep your curiosity going.", exact=True)
                .is_visible()
            )
            tab = page.get_by_role("tab", name="Stay curious")
            await tab.focus()
            await page.keyboard.press("ArrowRight")
            assert (
                await page.get_by_role("tab", name="Everyday things").get_attribute("aria-selected")
                == "true"
            )
            await page.get_by_role("tab", name="My day").click()
            await page.evaluate("scrollTo(0,0)")
            await page.screenshot(path=f".build/mavo-site-{width}.png", full_page=True)
        await page.get_by_role("link", name="Get Mavo for Windows", exact=True).click()
        await page.get_by_text(
            "The public Windows installer hasn’t been published yet.", exact=False
        ).wait_for()
        assert not await page.locator('a[href*="/releases/download/"]').count()
        await page.get_by_role("link", name="Privacy", exact=True).first.click()
        await page.get_by_role("heading", name="Privacy, in plain sight.").wait_for()
        assert "hello.mavodev@gmail.com" in await page.locator("main").inner_text()
        await page.locator("nav").get_by_role("link", name="Get Mavo").click()
        await page.locator("#download-title").wait_for()
        await page.locator(".faq-section summary").filter(
            has_text="Do I need a cloud AI subscription?"
        ).click()
        assert await page.get_by_text(
            "No. Mavo supports local models through Ollama, plus bring-your-own-key cloud routes.",
            exact=False,
        ).is_visible()
        assert not errors, errors
        assert not unexpected, unexpected
        await browser.close()
    print(
        "PASS: 5 responsive sizes, accessible example tabs, real release state, policy, navigation and FAQ; no API/model calls."
    )


if __name__ == "__main__":
    asyncio.run(main())
