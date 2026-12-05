"""Check actual bootstrap, offline policy reader and desktop menu using isolated fixtures.

Run isolated Vite on 1432 first. No API, account, model or external requests are allowed.
"""

import argparse
import asyncio
from pathlib import Path
from urllib.parse import urlsplit

from mavo.desktop_actions import installed_browsers
from playwright.async_api import async_playwright


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:1432")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    calls = []
    Path(".build").mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=next(iter(installed_browsers().values())), headless=True
        )
        for width in [60, 75, 90]:
            context = await browser.new_context(viewport={"width": width, "height": width})
            release = asyncio.Event()

            async def startup_fence(route, _request, *, released=release):
                url = urlsplit(route.request.url)
                if "/api/" in url.path or url.hostname not in {"localhost", "127.0.0.1"}:
                    calls.append(url.path)
                    await route.abort()
                elif url.path == "/src/main.tsx":
                    await released.wait()
                    await route.abort()
                else:
                    await route.continue_()

            await context.route("**/*", startup_fence)
            page = await context.new_page()
            await page.goto(base + "/?overlay=status", wait_until="domcontentloaded")
            await page.locator('#mavo-startup[data-overlay="status"]').wait_for()
            assert await page.locator(".startup-orb").is_visible()
            for element in ["html", "body", "#root"]:
                assert await page.locator(element).evaluate(
                    "e => e.scrollWidth <= innerWidth && e.scrollHeight <= innerHeight"
                ), (width, element, "startup overflow")
            release.set()
            await page.get_by_role("button", name="Reload Mavo desktop icon").wait_for()
            assert await page.locator("html").evaluate(
                "e => e.scrollWidth <= innerWidth && e.scrollHeight <= innerHeight"
            )
            await page.screenshot(path=f".build/desktop-startup-{width}.png", omit_background=True)
            await context.close()

        context = await browser.new_context(
            viewport={"width": 1280, "height": 800}, reduced_motion="reduce"
        )

        async def fence(route):
            url = urlsplit(route.request.url)
            if "/api/" in url.path or url.hostname not in {"localhost", "127.0.0.1"}:
                calls.append(url.path)
                await route.abort()
            else:
                await route.continue_()

        await context.route("**/*", fence)
        page = await context.new_page()
        await page.goto(base + "/preview.html?view=privacy-fixture&theme=dark")
        await page.evaluate(
            "async () => { window.privacyFixture = await import('/scripts/privacy-desktop-probe.tsx'); }"
        )
        for width in [1280, 920, 400]:
            await page.set_viewport_size({"width": width, "height": 800})
            await page.evaluate("() => window.privacyFixture.mountPrivacy()")
            trigger = page.get_by_role("button", name="Privacy policy", exact=True)
            await trigger.click()
            dialog = page.get_by_role("dialog", name="Privacy policy", exact=True)
            await dialog.wait_for()
            for _ in range(8):
                await page.keyboard.press("Tab")
                assert await dialog.evaluate("e => e.contains(document.activeElement)")
            assert await dialog.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
            bounds = await dialog.bounding_box()
            assert bounds and bounds["x"] >= 0 and bounds["x"] + bounds["width"] <= width
            reader = page.get_by_label("Privacy policy document", exact=True)
            assert await reader.evaluate("e => e.scrollHeight > e.clientHeight")
            await reader.evaluate("e => e.scrollTop = e.scrollHeight")
            await dialog.get_by_text("Contact and updates", exact=True).scroll_into_view_if_needed()
            await page.screenshot(path=f".build/privacy-policy-{width}.png")
            await page.keyboard.press("Escape")
            await dialog.wait_for(state="detached")
            assert await trigger.evaluate("e => e === document.activeElement")

        for width, height in [(248, 336), (220, 220), (320, 400)]:
            await page.set_viewport_size({"width": width, "height": height})
            await page.evaluate("() => window.privacyFixture.mountMenu()")
            await page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
            orb = page.get_by_role("button", name="Fixture Mavo icon")
            await orb.wait_for()
            bounds = await orb.bounding_box()
            await page.screenshot(path=f".build/desktop-menu-{width}.png", omit_background=True)
            assert bounds and bounds["x"] >= 0 and bounds["y"] >= 0
            assert (
                bounds["x"] + bounds["width"] <= width and bounds["y"] + bounds["height"] <= height
            )
            assert await page.locator("html").evaluate(
                "e => e.scrollWidth <= innerWidth && e.scrollHeight <= innerHeight"
            )
            assert await page.locator(".orb-menu").evaluate(
                "e => e.scrollWidth <= e.clientWidth + 1"
            )
        assert not calls, calls
        await browser.close()
    print(
        "PASS: compact startup/failure at 3 sizes, offline policy scrolling/Escape/focus at 3 widths, 3 bounded desktop menus; zero API/model calls."
    )


if __name__ == "__main__":
    asyncio.run(main())
