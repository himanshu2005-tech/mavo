"""Glass styling regression in Chromium. Fixtures only: no backend, sign-in or paid calls."""

import argparse
import asyncio
from pathlib import Path
from urllib.parse import urlsplit
from mavo.desktop_actions import installed_browsers
from playwright.async_api import async_playwright


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:1432")
    origin = parser.parse_args().url.rstrip("/")
    errors, requests = [], []
    Path(".build").mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=next(iter(installed_browsers().values())), headless=True
        )
        context = await browser.new_context(
            viewport={"width": 1440, "height": 960}, reduced_motion="reduce"
        )

        async def fence(route):
            address = urlsplit(route.request.url)
            if address.netloc != urlsplit(origin).netloc or "/api/" in address.path:
                requests.append(address.path)
                await route.abort()
            else:
                await route.continue_()

        await context.route("**/*", fence)
        page = await context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(origin + "/preview.html?view=glass-fixture&theme=dark")
        await page.evaluate("async()=>{window.glass=await import('/scripts/glass-ui-probe.tsx');}")
        for theme in ["dark", "light"]:
            await page.evaluate("theme=>window.glass.mountGlass({theme})", theme)
            await page.get_by_label("Message Mavo", exact=True).wait_for()
            assert await page.locator("html").get_attribute("data-lg-theme") == theme
            for width, height in [(1920, 1080), (1440, 960), (1280, 800), (920, 640), (768, 640)]:
                await page.set_viewport_size({"width": width, "height": height})
                for selector in [".home-bar", ".rooms-rail", ".rooms-main", ".composer"]:
                    el = page.locator(selector).first
                    assert await el.evaluate("e=>e.scrollWidth<=e.clientWidth+1"), selector
                    box = await el.bounding_box()
                    assert box and box["x"] >= 0 and box["x"] + box["width"] <= width + 1, (
                        selector,
                        box,
                    )
            await page.set_viewport_size({"width": 1440, "height": 960})
            for name in [
                "settings",
                "resources",
                "actions",
                "knowledge",
                "library",
                "timeline",
                "activity",
            ]:
                await page.evaluate("name=>window.glass.page(name)", name)
                await page.locator(".workspace-sheet").wait_for()
                assert await page.locator('.workspace-sheet > .glass-backdrop').count() == 1
                await page.locator(".workspace-body h1").first.wait_for()
                if name == 'actions':
                    await page.get_by_role('button', name='Set all', exact=True).click()
                    menu = page.get_by_role('menu', name='Set all actions', exact=True)
                    await menu.wait_for()
                    await menu.locator('button').first.focus()
                    await page.keyboard.press('Escape')
                    assert not await menu.count()
                    assert await page.locator('.workspace-sheet').is_visible()
                await page.wait_for_timeout(100)
                assert not await page.locator(".workspace-body [role=alert]").count(), (
                    await page.locator(".workspace-body").inner_text()
                )
                assert not await page.get_by_text("Something went wrong", exact=False).count()
                assert await page.locator(".workspace-sheet").evaluate(
                    "e=>e.scrollWidth<=e.clientWidth+1"
                )
                await page.screenshot(
                    path=f".build/glass-{theme}-{name}.png", animations="disabled"
                )
            await page.evaluate('window.glass.page("home")')
            await page.evaluate("window.glass.showSetup()")
            await page.locator('#glass-probe [aria-label="Crew setup"]').wait_for()
            await page.screenshot(path=f".build/glass-{theme}-setup.png", animations="disabled")
            for step in ["welcome", "providers", "resources"]:
                await page.evaluate("step=>window.glass.showOnboarding(step)", step)
                await page.get_by_label("Setup progress", exact=True).wait_for()
                await page.wait_for_timeout(100)
                assert not await page.locator("#glass-probe [role=alert]").count()
                await page.screenshot(
                    path=f".build/glass-{theme}-onboarding-{step}.png", animations="disabled"
                )
            await page.evaluate("window.glass.showDelete()")
            await page.get_by_role("alertdialog").wait_for()
            await page.get_by_role("button", name="Cancel", exact=True).click()
            assert not await page.get_by_role("alertdialog").count()
        # Real material controls: saved/reloaded, synchronized, and OS override is authoritative.
        await page.evaluate("window.glass.showMaterial()")
        await page.get_by_role("button", name="Solid", exact=True).click()
        assert await page.locator("html").get_attribute("data-material") == "solid"
        assert await page.evaluate("localStorage.getItem('mavo-material-v1')") == "solid"
        second = await context.new_page()
        await second.goto(origin + "/preview.html?view=glass-fixture&theme=dark")
        await second.evaluate(
            "async()=>{window.glass=await import('/scripts/glass-ui-probe.tsx');window.glass.showMaterial();}"
        )
        await second.get_by_role("button", name="Solid", exact=True).wait_for()
        assert await second.locator("html").get_attribute("data-material") == "solid"
        await second.reload()
        await second.evaluate(
            "async()=>{window.glass=await import('/scripts/glass-ui-probe.tsx');window.glass.showMaterial();}"
        )
        assert await second.locator("html").get_attribute("data-material") == "solid"
        await second.get_by_role("button", name="Glass", exact=True).click()
        await page.wait_for_function("document.documentElement.dataset.material==='glass'")
        await second.close()
        # Emulate reduced transparency at the OS/media level (not a provider permission).
        cdp = await context.new_cdp_session(page)
        await cdp.send(
            "Emulation.setEmulatedMedia",
            {"features": [{"name": "prefers-reduced-transparency", "value": "reduce"}]},
        )
        await page.wait_for_function("document.documentElement.dataset.material==='solid'")
        assert await page.get_by_role("button", name="Glass", exact=True).is_disabled()
        await cdp.send("Emulation.setEmulatedMedia", {"features": []})
        await page.wait_for_function("document.documentElement.dataset.material==='glass'")
        for width, height in [(470, 460), (360, 320)]:
            await page.set_viewport_size({"width": width, "height": height})
            await page.evaluate("window.glass.showToast()")
            body = page.get_by_role("region", name="Notification contents", exact=True)
            await body.wait_for()
            assert await body.evaluate("e=>e.scrollHeight>e.clientHeight")
            await body.evaluate("e=>e.scrollTop=e.scrollHeight")
            assert await body.evaluate("e=>e.scrollTop>0")
            assert await page.get_by_role("button", name="Done", exact=True).is_visible()
            assert await page.get_by_role("button", name="Full screen", exact=True).is_visible()
            await page.screenshot(path=f".build/glass-alert-{width}.png", animations="disabled")
        assert not errors, errors
        assert not requests, requests
        assert not await page.evaluate("window.glass.unexpectedCalls()"), await page.evaluate(
            "window.glass.unexpectedCalls()"
        )
        await browser.close()
    print(
        "PASS: dark/light, five desktop sizes, settings/resources/actions/library/knowledge/timeline/activity, three onboarding steps, Crew permissions, modal cancel, glass/solid persistence, OS reduced transparency, scrollable native alerts; zero external/API requests."
    )


if __name__ == "__main__":
    asyncio.run(main())
