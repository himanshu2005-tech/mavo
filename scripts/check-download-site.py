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
        pages = ["/", "/tour/", "/connections/", "/download/", "/privacy/"]
        for path in pages:
            response = await page.goto(base + path)
            assert response and response.status == 200, path
            assert await page.locator('meta[http-equiv="Content-Security-Policy"]').count() == 1
            for width in [1440, 1024, 768, 390, 320]:
                await page.set_viewport_size({"width": width, "height": 900})
                assert await page.locator("html").evaluate(
                    "e => e.scrollWidth <= innerWidth + 1"
                ), (path, width)
            await page.set_viewport_size({"width": 1440, "height": 1000})
            name = path.strip("/") or "home"
            await page.screenshot(path=f".build/mavo-site-{name}.png", full_page=True)
            # Every app picture says it is an illustration.
            for caption in await page.locator(".app-figure figcaption").all_inner_texts():
                assert "illustration" in caption.lower(), (path, caption)

        # The tour: accessible tabs, by click and by keyboard.
        await page.goto(base + "/tour/")
        await page.get_by_role("tab", name="Rules").click()
        assert await page.get_by_role("tabpanel").get_by_role(
            "heading", name="Every action, in plain words."
        ).is_visible()
        await page.get_by_role("tab", name="Rules").focus()
        await page.keyboard.press("ArrowDown")
        assert await page.get_by_role("tab", name="Results").get_attribute("aria-selected") == "true"

        # What it can do: both lists.
        await page.goto(base + "/connections/")
        assert await page.get_by_role("heading", name="Notion").is_visible()
        await page.get_by_role("tab", name="On this computer").click()
        assert await page.get_by_role("heading", name="Notes", exact=True).is_visible()

        # Home → download: the real release state, never a pretend installer.
        await page.goto(base)
        await page.get_by_role("link", name="Get Mavo for Windows").first.click()
        await page.get_by_text(
            "The public Windows installer hasn’t been published yet.", exact=False
        ).wait_for()
        assert not await page.locator('a[href*="/releases/download/"]').count()
        await page.locator(".faq-section summary").filter(
            has_text="Do I need a cloud AI subscription?"
        ).click()
        assert await page.get_by_text("No. Mavo runs local models through Ollama", exact=False).is_visible()

        # Privacy, and the old one-page link still lands there.
        await page.goto(base + "/#privacy")
        await page.get_by_role("heading", name="Privacy, in plain sight.").wait_for()
        assert "hello.mavodev@gmail.com" in await page.locator("main").inner_text()
        assert not errors, errors
        assert not unexpected, unexpected
        await browser.close()
    print(
        "PASS: 5 pages at 5 sizes, labelled illustrations, tour tabs, action lists, real release state, policy and FAQ; no API/model calls."
    )


if __name__ == "__main__":
    asyncio.run(main())
