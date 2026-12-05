"""Borderless/frosted workspace QA. Isolated fixtures; never deletes a real chat."""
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
        page = await browser.new_page(reduced_motion='reduce')
        page.on('pageerror', lambda error: errors.append(str(error)))

        async def fence(route):
            url = urlsplit(route.request.url)
            if url.netloc != urlsplit(origin).netloc or '/api/' in url.path:
                requests.append(url.path)
                await route.abort()
            else:
                await route.continue_()

        await page.route('**/*', fence)
        await page.goto(origin + '/preview.html?view=refinement-fixture&theme=dark')
        await page.evaluate("async()=>{window.f=await import('/scripts/chat-setup-probe.tsx');window.material=await import('/src/lib/materialPreferences.ts');window.material.startMaterialPreferences();window.material.setMaterial('glass');}")
        for theme in ['dark', 'light']:
            await page.evaluate('t=>document.documentElement.dataset.theme=t', theme)
            for width, height in [(1920, 1080), (1440, 900), (1100, 800), (920, 700), (768, 640)]:
                await page.set_viewport_size({'width': width, 'height': height})
                await page.evaluate('()=>{window.f.mountSetupWorkspace();window.f.refineSetup();}')
                await page.get_by_label('Crew setup', exact=True).wait_for()
                assert await page.locator('.rooms-main').evaluate("e=>getComputedStyle(e,'::before').backdropFilter.includes('blur(26px)') && getComputedStyle(e).opacity==='1' && getComputedStyle(e,'::before').pointerEvents==='none'")
                for selector in ['.home-bar', '.rooms-main', '.rooms-rail', '.chat-side', '.setup', '.setup fieldset', '.chat-retention select', '.composer']:
                    for el in await page.locator(selector).all():
                        assert await el.evaluate("e=>['Top','Right','Bottom','Left'].every(s=>getComputedStyle(e)['border'+s+'Color']==='rgba(0, 0, 0, 0)')"), (theme, width, selector)
                assert await page.locator('.rooms-main').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
                assert await page.locator('.message-user').first.evaluate("e=>getComputedStyle(e).backdropFilter==='none'")
                retention = page.locator('.chat-retention select')
                await page.wait_for_function("document.querySelector('.chat-retention select')?.options.length===2")
                assert not await page.locator('.chat-retention svg').count()
                assert await retention.evaluate("e=>getComputedStyle(e).borderRadius==='4px' && getComputedStyle(e,'::picker-icon').display==='none'")
                await retention.click()
                assert await retention.evaluate("e=>getComputedStyle(e,'::picker(select)').borderRadius==='4px'")
                if width == 1440:
                    await page.screenshot(path=f'.build/quiet-retention-{theme}.png', animations='disabled')
                await page.keyboard.press('Escape')
                await page.get_by_role('button', name='Chats', exact=True).click()
                menu = page.locator('.chat-history-pop')
                await menu.wait_for()
                assert await menu.evaluate("e=>getComputedStyle(e).borderTopColor==='rgba(0, 0, 0, 0)' && getComputedStyle(e).backdropFilter.includes('blur')")
                await menu.get_by_role('button', name='Delete Plan the week ahead', exact=True).click()
                dialog = page.get_by_role('dialog', name='Delete chat?')
                await dialog.wait_for()
                scrim = await page.locator('.sheet-backdrop').bounding_box()
                assert scrim and abs(scrim['x']) < 1 and abs(scrim['y']) < 1 and abs(scrim['width'] - width) < 1 and abs(scrim['height'] - height) < 1, scrim
                danger = dialog.get_by_role('button', name='Delete chat', exact=True)
                for hovered in [False, True]:
                    if hovered:
                        await danger.hover()
                    contrast = await danger.evaluate("""e=>{
                      const s=getComputedStyle(e),ctx=document.createElement('canvas').getContext('2d');
                      const lum=c=>{ctx.clearRect(0,0,1,1);ctx.fillStyle=c;ctx.fillRect(0,0,1,1);return [...ctx.getImageData(0,0,1,1).data].slice(0,3).map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4;}).reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0);};
                      const a=lum(s.color),b=lum(s.backgroundColor);return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
                    }""")
                    assert contrast >= 4.5, (theme, hovered, contrast)
                await page.screenshot(path=f'.build/borderless-delete-{theme}-{width}.png', animations='disabled')
                await dialog.get_by_role('button', name='Cancel', exact=True).click()
                if await menu.is_visible():
                    await page.keyboard.press('Escape')
                await page.screenshot(path=f'.build/borderless-workspace-{theme}-{width}.png', animations='disabled')
                assert await page.evaluate('window.f.setupSnapshot().attempted') == []
        # Keep keyboard navigation perceptible without reintroducing decorative borders.
        control = page.get_by_label('Disappear messages', exact=True)
        if not await control.count():
            control = page.locator('.chat-retention select')
        await control.focus()
        await page.keyboard.press('Tab')
        await page.keyboard.press('Shift+Tab')
        assert await control.evaluate("e=>getComputedStyle(e).outlineStyle!=='none'")
        await page.evaluate("window.material.setMaterial('solid')")
        assert await page.locator('.rooms-main').evaluate("e=>getComputedStyle(e,'::before').display==='none'")
        assert await page.locator('.rooms-main').evaluate("e=>getComputedStyle(e).backdropFilter==='none' && !getComputedStyle(e).backgroundColor.includes('rgba')")
        await page.evaluate("window.material.setMaterial('glass')")
        cdp = await page.context.new_cdp_session(page)
        await cdp.send('Emulation.setEmulatedMedia', {'features': [{'name': 'prefers-reduced-transparency', 'value': 'reduce'}]})
        assert await page.locator('.rooms-main').evaluate("e=>getComputedStyle(e).backdropFilter==='none'")
        assert await page.locator('.rooms-main').evaluate("e=>getComputedStyle(e,'::before').display==='none'")
        await cdp.send('Emulation.setEmulatedMedia', {'features': []})
        await page.emulate_media(forced_colors='active')
        assert await control.evaluate("e=>getComputedStyle(e).borderTopColor!=='rgba(0, 0, 0, 0)'")
        assert await page.locator('.rooms-main').evaluate("e=>getComputedStyle(e).backdropFilter==='none'")
        assert not errors, errors
        assert not requests, requests
        print('PASS: 10 themed/responsive borderless layouts, actual main-pane blur, menus/permissions, readable normal/hover delete controls, keyboard focus, solid/reduced-transparency/forced-color fallbacks; no external or deletion requests.')
        await browser.close()


asyncio.run(main())
