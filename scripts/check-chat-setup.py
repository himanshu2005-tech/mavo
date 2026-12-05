"""Real general-chat layout regression, isolated from backend and AI providers."""
import argparse
import asyncio
from pathlib import Path
from urllib.parse import urlsplit

from mavo.desktop_actions import installed_browsers
from playwright.async_api import async_playwright


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:1432')
    origin = parser.parse_args().url.rstrip('/')
    errors, blocked = [], []
    Path('.build').mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=next(iter(installed_browsers().values())), headless=True)
        page = await browser.new_page(reduced_motion='reduce')
        page.on('pageerror', lambda error: errors.append(str(error)))

        async def fence(route):
            address = urlsplit(route.request.url)
            if address.netloc != urlsplit(origin).netloc or '/api/' in address.path:
                blocked.append(address.path)
                await route.abort()
            else:
                await route.continue_()

        await page.route('**/*', fence)
        await page.goto(origin + '/preview.html?view=refinement-fixture&theme=dark')
        await page.evaluate("async () => { window.setupFixture = await import('/scripts/chat-setup-probe.tsx'); }")
        for theme in ['dark', 'light']:
            await page.evaluate('t => document.documentElement.dataset.theme = t', theme)
            for width, height in [(1920, 1080), (1440, 900), (1100, 800), (920, 700), (768, 640)]:
                await page.set_viewport_size({'width': width, 'height': height})
                # Single-item array binding used to disappear without a primary ID.
                await page.evaluate('() => window.setupFixture.mountSetupWorkspace({batchOnly:true})')
                await page.get_by_label('Message Mavo', exact=True).wait_for()
                await page.wait_for_function("[...document.querySelectorAll('[aria-label=\"Crew setup\"]')].some(e => e.checkVisibility())")
                side = page.get_by_role('complementary', name='Agents in this chat')
                inline = page.locator('.chat-setup-inline')
                assert await side.is_visible() == (width >= 1100), (theme, width, 'sidebar')
                assert await inline.is_visible() == (width < 1100), (theme, width, 'inline')
                panel = side if width >= 1100 else inline
                assert await page.get_by_label('Crew setup', exact=True).count() == 1
                assert await panel.get_by_role('heading', name='Inbox Curator').count() == 1
                assert 'Which sources should I use?' in await panel.inner_text()
                if width >= 1100:
                    chat = await page.locator('.chat-stage').bounding_box()
                    box = await side.bounding_box()
                    assert chat and box and box['x'] >= chat['x'] + chat['width'] - 1
                    assert box['width'] >= 250 and box['x'] + box['width'] <= width
                await page.evaluate('() => window.setupFixture.refineSetup()')
                await panel.get_by_role('heading', name='Inbox Pulse').wait_for()
                assert 'Every 30 min' in await panel.inner_text(), (theme, width)
                assert 'Read inbox headers' in await panel.inner_text()
                assert 'Read email contents' in await panel.inner_text()
                assert not await panel.get_by_role('heading', name='Inbox Curator').count()
                for selector in ['.rooms-main', '.chat-workspace', '.chat-stage', '.composer']:
                    assert await page.locator(selector).first.evaluate('e => e.scrollWidth <= e.clientWidth + 1'), (width, selector)
                assert await panel.evaluate('e => e.scrollWidth <= e.clientWidth + 1'), (width, 'panel overflow')
                await page.screenshot(path=f'.build/chat-setup-{theme}-{width}.png', animations='disabled')
                # Another conversation must not inherit the draft from the previous one.
                await page.evaluate("() => window.setupFixture.switchChat('research')")
                await page.wait_for_function("!document.querySelector('.chat-side')")
                assert not await page.get_by_label('Crew setup', exact=True).count()
                await page.evaluate("() => window.setupFixture.switchChat('planning')")
                await panel.get_by_role('heading', name='Inbox Pulse').wait_for()
                await page.evaluate('() => window.setupFixture.removeDraft()')
                await page.wait_for_function("!document.querySelector('.chat-side')")
                snapshot = await page.evaluate('window.setupFixture.setupSnapshot()')
                assert snapshot == {'attempted': [], 'status': 'draft', 'crews': 0}, snapshot
        # Changing window size should move, not hide or duplicate, the current setup.
        await page.evaluate('() => window.setupFixture.mountSetupWorkspace()')
        for width in [1440, 900, 1920]:
            await page.set_viewport_size({'width': width, 'height': 900})
            await page.wait_for_function("right => !!document.querySelector('.chat-side') === right", arg=width >= 1100)
            assert await page.get_by_label('Crew setup', exact=True).count() == 1
        assert await page.evaluate('window.setupFixture.setupSnapshot().attempted') == []
        assert not errors, errors
        assert not blocked, blocked
        print('PASS: 10 general-chat layouts, right-hand setup, compact inline fallback, live name/schedule/access refinement, array-only bindings, chat isolation, removed drafts, no activation or external calls.')
        await browser.close()


asyncio.run(main())
