"""Living Crew identities in real Chromium, isolated from accounts and inference."""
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
    errors, requests = [], []
    Path('.build').mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=next(iter(installed_browsers().values())), headless=True)
        page = await browser.new_page(viewport={'width': 1280, 'height': 1100}, reduced_motion='no-preference')
        page.on('pageerror', lambda e: errors.append(str(e)))

        async def fence(route):
            address = urlsplit(route.request.url)
            if address.netloc != urlsplit(origin).netloc or '/api/' in address.path:
                requests.append(address.path)
                await route.abort()
            else:
                await route.continue_()

        await page.route('**/*', fence)
        await page.goto(origin + '/preview.html?view=identity-fixture&theme=dark')
        await page.evaluate("async()=>{window.identities=await import('/scripts/crew-identity-probe.tsx');window.identities.mountIdentities();}")
        await page.locator('[data-gallery-count="8"]').wait_for()
        for theme in ['dark', 'light']:
            await page.evaluate('theme=>document.documentElement.dataset.theme=theme', theme)
            for n in range(1, 9):
                card = page.locator(f'[data-gallery-count="{n}"]')
                assert await card.locator('.crew-avatar').count() == 3
                for avatar in await card.locator('.crew-avatar').all():
                    assert await avatar.locator('.glyph-unit').count() == n
                    assert await avatar.locator('circle,filter,animate').count() == 0
                assert await card.locator('.crew-joins').count() == (0 if n == 1 else 3)
                # The parent's pieces use exactly the standalone member's outline and colour seed.
                seeds = await card.locator('.crew-avatar').first.locator('.glyph-unit').evaluate_all('(els)=>els.map(e=>e.dataset.seed)')
                individual = await card.locator('.agent-glyph .glyph-unit').evaluate_all('(els)=>els.map(e=>e.dataset.seed)')
                assert seeds == individual, (seeds, individual)
            await page.screenshot(path=f'.build/crew-identities-{theme}.png')
        working = page.locator('[data-gallery-state="working"] .glyph-body')
        stopped = page.locator('[data-gallery-state="stopped"] .glyph-body')
        assert await working.evaluate('e=>getComputedStyle(e).animationName') == 'glyph-work'
        assert await stopped.evaluate('e=>getComputedStyle(e).animationName') == 'none'
        await page.evaluate("async()=>{const f=await import('/src/lib/motionPreferences.ts');f.setMotionPreferences({mode:'off'});}")
        assert await working.evaluate('e=>getComputedStyle(e).animationName') == 'none'
        await page.evaluate("async()=>{const f=await import('/src/lib/motionPreferences.ts');f.setMotionPreferences({mode:'subtle'});}")
        await page.emulate_media(reduced_motion='reduce')
        assert await working.evaluate('e=>getComputedStyle(e).animationName') == 'none'
        await page.emulate_media(reduced_motion='no-preference')
        # Capture settled artwork, not an intermediate crossfade/theme transition.
        # Enabled, Off and OS motion behavior were checked independently above.
        await page.evaluate("async()=>{document.documentElement.dataset.theme='dark';const f=await import('/src/lib/motionPreferences.ts');f.setMotionPreferences({mode:'off'});}")
        await page.evaluate('window.identities.mountIdentityWorkspace()')
        await page.get_by_label('Message Mavo', exact=True).wait_for()
        for width, height in [(1920, 1080), (1280, 800), (768, 640)]:
            await page.set_viewport_size({'width': width, 'height': height})
            assert await page.locator('.rooms-rail .crew-avatar').count() == 5
            assert await page.locator('.rooms-rail').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
            await page.screenshot(path=f'.build/crew-identity-workspace-{width}.png', animations='disabled')
        # The rail keeps identities still until hovered/selected, working members excepted.
        await page.set_viewport_size({'width': 1280, 'height': 800})
        await page.get_by_role('tab', name='Map', exact=True).click()
        await page.locator('.graph-canvas .crew-avatar').first.wait_for()
        assert await page.locator('.graph-canvas .crew-avatar[data-member-count="8"]').count() == 1
        await page.evaluate("document.documentElement.dataset.theme='dark'")
        await page.screenshot(path='.build/crew-identity-map-dark.png', animations='disabled')
        await page.get_by_role('tablist', name='Chat or map', exact=True).get_by_role('tab', name='Chat', exact=True).click()
        await page.locator('.rooms-rail .room-row').filter(has=page.locator('.crew-avatar[data-planned="true"]')).click()
        await page.locator('.rooms-main .crew-avatar[data-member-count="4"]').first.wait_for()
        await page.screenshot(path='.build/crew-identity-draft-dark.png', animations='disabled')
        assert not errors, errors
        assert not requests, requests
        await browser.close()
    print('PASS: 1-8 members, stable composition, small sizes, both themes, real sidebar/map, stopped states, motion Off and reduced motion; zero backend/provider requests.')


if __name__ == '__main__':
    asyncio.run(main())
