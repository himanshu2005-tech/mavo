"""Map visual/interaction regression. No API, account, model or external requests."""

import asyncio
from pathlib import Path
from urllib.parse import urlsplit

from mavo.desktop_actions import installed_browsers
from playwright.async_api import async_playwright


async def main():
    origin = 'http://127.0.0.1:1432'
    errors, blocked = [], []
    Path('.build').mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=next(iter(installed_browsers().values())),headless=True)
        page = await browser.new_page(viewport={'width':1920,'height':1080},reduced_motion='reduce')
        page.on('pageerror',lambda error:errors.append(str(error)))
        async def fence(route):
            address=urlsplit(route.request.url)
            if address.netloc!=urlsplit(origin).netloc or '/api/' in address.path:
                blocked.append(address.path)
                await route.abort()
            else:
                await route.continue_()
        await page.route('**/*',fence)
        await page.goto(origin+'/preview.html?view=map-fixture&theme=dark')
        await page.evaluate("async()=>{window.mapStyle=await import('/scripts/map-style-probe.tsx')}")
        async def mount(**options):
            await page.evaluate('o=>window.mapStyle.mountMap(o)',options)
            # At large scales the LOD layer intentionally hides individual label cards.
            await page.locator('.home[data-view=map] .graph-agent').first.wait_for(state='attached' if options.get('count',2)>100 else 'visible')
            await page.wait_for_function("document.querySelector('.wire-connection')?.getAttribute('d')?.includes('C')")
            if options.get('chat',True):
                await page.wait_for_function("!document.querySelector('[aria-label=\"Message Mavo\"]').disabled")
        for theme in ('dark','light'):
            for width,height in ((1920,1080),(1440,900),(1100,740),(920,720),(768,640)):
                await page.set_viewport_size({'width':width,'height':height})
                await mount(theme=theme)
                assert not await page.locator('.chat-dock .chat-side').count()
                assert await page.locator('.chat-dock .chat-setup-inline').is_visible()
                for selector in ('.home','.home-body','.chat-dock','.chat-workspace','.chat-stage','.connections-body'):
                    assert await page.locator(selector).first.evaluate('e=>e.scrollWidth<=e.clientWidth+1'),(width,selector)
                assert await page.locator('.connection-row').first.evaluate('e=>e.getBoundingClientRect().height>=44')
                tabs = page.get_by_role('tablist', name='Chat or updates', exact=True)
                assert await tabs.evaluate("e=>getComputedStyle(e).backgroundColor==='rgba(0, 0, 0, 0)' && getComputedStyle(e).borderRadius==='0px'")
                for label in ['Updates', 'Chat']:
                    selected = tabs.get_by_role('tab', name=label, exact=True)
                    await selected.click()
                    assert await selected.get_attribute('aria-selected') == 'true'
                    assert await selected.evaluate("e=>getComputedStyle(e).boxShadow==='none' && getComputedStyle(e).backgroundImage==='none' && getComputedStyle(e).borderRadius==='3px' && e.getBoundingClientRect().height>=34")
                await tabs.get_by_role('tab', name='Chat', exact=True).focus()
                await page.keyboard.press('ArrowRight')
                assert await tabs.get_by_role('tab', name='Updates', exact=True).evaluate('e=>e===document.activeElement && e.tabIndex===0')
                await page.keyboard.press('Home')
                assert await tabs.get_by_role('tab', name='Chat', exact=True).evaluate('e=>e===document.activeElement && e.tabIndex===0')
                if width == 920:
                    await tabs.get_by_role('tab', name='Updates', exact=True).click()
                    await page.screenshot(path=f'.build/dock-tabs-{theme}.png', animations='disabled')
                    await tabs.get_by_role('tab', name='Chat', exact=True).click()
                if width in (1920,920):
                    await page.screenshot(path=f'.build/map-{theme}-{width}.png',animations='disabled')
            await page.set_viewport_size({'width':1440,'height':900})
            await mount(theme=theme,chat=False,count=14)
            await page.get_by_role('button',name='Zoom in',exact=True).click()
            await page.get_by_role('button',name='Zoom out',exact=True).click()
            await page.get_by_role('button',name='Fit to screen',exact=True).click()
            await page.get_by_role('button',name='Show connections',exact=True).click()
            assert await page.locator('.graph-canvas').get_attribute('data-links')=='false'
            await page.get_by_role('button',name='Show connections',exact=True).click()
            await page.locator('.graph-agent').filter(has=page.get_by_text('Daily Flow Planner',exact=True)).click()
            await page.locator('.graph-side').wait_for()
            assert await page.locator('.graph-agent[aria-pressed=true]').count()==1
        await mount(count=500,chat=False)
        assert await page.locator('.graph-agent:not(.graph-new)').count()==500
        assert await page.locator('.graph-canvas').get_attribute('data-many')=='true'
        assert not await page.locator('.graph-world').evaluate("e=>[...e.querySelectorAll('*')].some(n=>getComputedStyle(n).backdropFilter!=='none')")
        assert not errors,errors
        assert not blocked,blocked
        assert not await page.evaluate('window.mapStyle.unexpectedMapCalls()')
        print('PASS: 10 map/chat layouts, inline Crew setup, readable connection rows, zoom/fit/toggles, selection inspector, 500-Crew LOD, no per-node blur, zero external requests.')
        await browser.close()


if __name__=='__main__':
    asyncio.run(main())
