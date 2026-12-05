"""Real sidebar UI against visual fixtures. No backend, credentials or inference.

Start isolated Vite on 1432, then run with backend/.venv/Scripts/python.exe.
"""

import argparse
import asyncio
from pathlib import Path
from urllib.parse import urlsplit

from mavo.desktop_actions import installed_browsers
from playwright.async_api import async_playwright


TEMPLATES = [
    "schedule",
    "communication",
    "computer",
    "coding",
    "health",
    "fitness",
    "learning",
    "research",
    "project",
    "files",
    "operator",
    "travel",
    "home",
    "wellbeing",
    "personal_admin",
]


def fixtures(template):
    crew = {
        "id": template,
        "name": template.replace("_", " ").title() + " Crew",
        "template_id": template,
        "status": "active",
        "is_running": True,
        "runtime_state": "working",
        "trigger_type": "interval",
        "configuration_plan": {"phase": "ready", "questions": [], "draft": None},
        "cycle": {
            "run_id": "visual-run",
            "status": "running",
            "started_at": "2026-11-16T05:30:00Z",
            "steps": [
                {"title": "Read authorized sources", "status": "done"},
                {"title": "Review the request and check permitted tools", "status": "running"},
            ],
            "thoughts": [
                {
                    "label": "Review",
                    "text": "Inspecting a long item at https://example.org/" + "item-" * 40,
                }
            ],
        },
    }
    runs = [
        {
            "id": "previous-" + str(i),
            "at": "2026-11-16T05:00:00Z",
            "state": state,
            "report": "# Source review\n\nThe source was checked; this is a visual fixture, not a real result.\n\n"
            "| Item | Outcome |\n|---|---|\n| Sample | A readable source-backed summary |\n\n"
            "```text\n" + "long-token-" * 40 + "\n```"
            if state == "done"
            else None,
            "error": None
            if state == "done"
            else "The source needs your attention before this can continue.",
            "cards": [],
            "calls": 2,
            "took": 12,
            "steps": [
                {"title": "A long step name that must wrap inside its details", "status": state}
            ],
        }
        for i, state in enumerate(["stopped", "failed", "needs", "done"])
    ]
    return crew, runs


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:1432")
    args = parser.parse_args()
    Path(".build").mkdir(exist_ok=True)
    errors, calls = [], []
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=next(iter(installed_browsers().values())), headless=True
        )
        context = await browser.new_context(
            viewport={"width": 1280, "height": 800},
            reduced_motion="reduce",
            timezone_id="Asia/Kolkata",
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
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(
            args.base_url.rstrip("/") + "/preview.html?view=activity-fixture&theme=dark"
        )
        await page.evaluate(
            "async () => { window.mountSidebar = (await import('/scripts/agent-activity-probe.tsx')).mountActivity; }"
        )
        checked = 0
        for width in [1280, 920, 640]:
            await page.set_viewport_size({"width": width, "height": 800})
            for template in TEMPLATES:
                crew, runs = fixtures(template)
                await page.evaluate("([crew,runs]) => window.mountSidebar(crew,runs)", [crew, runs])
                sidebar = page.get_by_role("complementary", name="What it does")
                await sidebar.get_by_role("heading", name="Activity", exact=True).wait_for()
                assert await sidebar.get_by_text("Recent activity", exact=True).is_visible()
                bounds = await sidebar.bounding_box()
                assert (
                    bounds
                    and bounds["width"] > 250
                    and bounds["x"] >= 0
                    and bounds["x"] + bounds["width"] <= width + 1
                )
                assert await sidebar.evaluate("e => e.scrollWidth <= e.clientWidth + 1"), (
                    template,
                    width,
                    "horizontal overflow",
                )
                assert await page.locator("#activity-probe").evaluate(
                    "e => e.scrollHeight <= e.clientHeight + 1"
                ), (template, width, "outer overflow")
                assert await sidebar.locator(".run > details[open] > summary .run-line").evaluate(
                    "e => getComputedStyle(e).display === 'none'"
                )
                assert await sidebar.locator(".lm-spin").evaluate(
                    "e => getComputedStyle(e).animationName === 'none'"
                )
                tool = sidebar.locator(".tool-tag").first
                await tool.locator("summary").evaluate("e => e.click()")
                assert await tool.get_by_text(
                    "Connect Calendar and grant read access before using this helper.",
                    exact=True,
                ).is_visible()
                assert await tool.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
                checked += 1
            await page.screenshot(path=f".build/agent-activity-{width}.png")
        crew, runs = fixtures("computer")
        crew["is_running"] = False
        await page.evaluate("([crew,runs]) => window.mountSidebar(crew,runs)", [crew, runs])
        await page.locator('.activity-state[data-state="stopped"]').wait_for()
        assert await page.locator(".lm-spin").count() == 0
        assert await page.locator('.room-map[data-live="true"]').count() == 0
        # Native details remain keyboard-operable, with real reports still present on opening.
        summary = page.locator(".run > details > summary").first
        await summary.focus()
        await page.keyboard.press("Enter")
        assert not await page.locator(".run > details").first.evaluate("e => e.open")
        await page.keyboard.press("Enter")
        assert await page.locator(".run > details").first.evaluate("e => e.open")
        await page.evaluate(
            "async () => (await import('/scripts/agent-activity-probe.tsx')).mountCatalog()"
        )
        catalog = page.get_by_role("region", name="Tools and action tags")
        toggle = catalog.get_by_role("button", name="Tools & action tags", exact=True)
        await toggle.click()
        await catalog.get_by_text("Find free calendar time", exact=True).wait_for()
        assert await catalog.get_by_text("Needs setup", exact=True).is_visible()
        await catalog.get_by_label("Find a tool", exact=True).fill("calendar")
        assert await catalog.get_by_text("Find free calendar time", exact=True).is_visible()
        assert not await catalog.get_by_text("Summarise", exact=True).count()
        await catalog.locator(".tool-tag > summary").click()
        assert await catalog.get_by_text(
            "Connect Calendar with read access.", exact=True
        ).is_visible()
        await catalog.get_by_label("Find a tool", exact=True).fill("not-installed")
        assert await catalog.get_by_text("No matching tools.", exact=True).is_visible()
        await toggle.focus()
        await page.keyboard.press("Enter")
        assert await toggle.get_attribute("aria-expanded") == "false"
        assert not calls, calls
        assert not errors, errors
        await browser.close()
    print(
        f"PASS: {checked} template/window combinations, stopped-state truth, keyboard details, "
        "tool-catalog search/setup/keyboard controls, reduced motion, no horizontal overflow; "
        "zero API/model calls."
    )


if __name__ == "__main__":
    asyncio.run(main())
