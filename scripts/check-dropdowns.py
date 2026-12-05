"""Mavo menu styling and behavior, synthetic fixtures only; no account/API calls."""
import asyncio
from pathlib import Path
from urllib.parse import urlsplit

from mavo.desktop_actions import installed_browsers
from playwright.async_api import async_playwright


async def main():
    origin="http://127.0.0.1:1432"
    errors,blocked=[],[]
    Path('.build').mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path=next(iter(installed_browsers().values())),headless=True)
        page=await browser.new_page(viewport={"width":1440,"height":960},reduced_motion='reduce')
        page.on('pageerror',lambda error:errors.append(str(error)))
        async def fence(route):
            address=urlsplit(route.request.url)
            if address.netloc!=urlsplit(origin).netloc or '/api/' in address.path:
                blocked.append(address.path);await route.abort()
            else:
                await route.continue_()
        await page.route('**/*',fence)
        await page.goto(origin+'/preview.html?view=dropdown-fixture')
        await page.evaluate("async()=>{window.menus=await import('/scripts/dropdowns-probe.tsx')}")
        assert await page.evaluate("CSS.supports('appearance','base-select')"),'This browser needs a current customizable-select engine for this visual test.'
        async def mount(**options):
            await page.evaluate('o=>window.menus.mountMenus(o)',options)
            await page.get_by_role('combobox',name='browser.open access',exact=True).wait_for()
        for theme in ('dark','light'):
            for width,height in ((1440,960),(920,740),(768,640)):
                await page.set_viewport_size({"width":width,"height":height})
                await mount(theme=theme)
                access=page.get_by_role('combobox',name='browser.open access',exact=True)
                assert await access.evaluate("e=>getComputedStyle(e).appearance==='base-select'")
                await access.click()
                await page.locator('select:open').wait_for()
                assert await access.evaluate("e=>getComputedStyle(e,'::picker(select)').borderRadius==='4px'")
                assert await access.evaluate("e=>getComputedStyle(e,'::picker-icon').display==='none'")
                assert await access.locator('option:checked').evaluate("e=>getComputedStyle(e,'::checkmark').display==='none'")
                assert await access.evaluate("e=>getComputedStyle(e,'::picker(select)').transitionDuration==='0s'")
                await page.get_by_role('option',name='Allow with limits',exact=True).click()
                assert await access.input_value()=='restricted'
                assert (await page.evaluate('window.menus.menuStats()'))['changes']==1
                await access.focus();await access.press('Space');await page.keyboard.press('Escape')
                assert not await page.locator('select:open').count()
                assert await access.evaluate('e=>e===document.activeElement')
                assert await page.get_by_role('combobox',name='Disabled connection',exact=True).is_disabled()
                route=page.get_by_role('combobox',name='Agent connection',exact=True)
                await route.click()
                assert await route.locator('option').nth(1).evaluate("e=>getComputedStyle(e).minHeight==='36px'")
                if width==1440:
                    await page.screenshot(path=f'.build/mavo-dropdown-{theme}.png',animations='disabled')
                await page.keyboard.press('Escape')
                await route.select_option('long-99')
                assert await route.evaluate('e=>e.scrollWidth<=e.clientWidth+1'),(theme,width,'long selected route')
                for selector in ('#menus-fixture','.menus-fixture','select'):
                    assert await page.locator(selector).first.evaluate('e=>e.scrollWidth<=e.clientWidth+1'),(theme,width,selector)
                model=page.get_by_role('combobox',name='Model ID',exact=True)
                await model.fill('example/model-17')
                await page.get_by_role('listbox',name='Model suggestions',exact=True).wait_for()
                await model.press('ArrowDown');await model.press('Enter')
                assert await model.input_value()=='example/model-17'
                assert (await page.evaluate('window.menus.menuStats()'))['submits']==0
                assert not await page.get_by_role('listbox',name='Model suggestions',exact=True).count()
                toggle=model.locator('..').get_by_role('button',name='Choose a model',exact=True)
                await toggle.click()
                await page.get_by_role('listbox',name='Model suggestions',exact=True).wait_for()
                await toggle.click()
                assert not await page.get_by_role('listbox',name='Model suggestions',exact=True).count()
                await model.fill('model-179')
                await page.get_by_role('option',name='example/model-179',exact=True).click()
                assert await model.input_value()=='example/model-179'
                await model.fill('custom/private-id')
                await page.get_by_text('No matching suggestions.',exact=False).wait_for()
                await model.press('Escape')
                await page.get_by_role('button',name='Save model',exact=True).click()
                assert (await page.evaluate('window.menus.menuStats()'))['submits']==1
                assert await page.locator('#model-fixture output').inner_text()=='custom/private-id'
                # The popup remains inside the viewport when its anchor is near the bottom.
                low=page.get_by_role('combobox',name='Low model',exact=True)
                await low.scroll_into_view_if_needed();await low.fill('example/')
                popup=page.get_by_role('listbox',name='Model suggestions',exact=True)
                await popup.wait_for();box=await popup.bounding_box()
                assert box and box['x']>=0 and box['x']+box['width']<=width+1 and box['y']>=0 and box['y']+box['height']<=height+1
                await page.get_by_role('option',name='example/model-1',exact=True).click()
                assert await low.input_value()=='example/model-1'
                assert not await page.evaluate('window.menus.menuStats().calls')
        # Required form validation still prevents submission of an empty model.
        await mount(solid=True,motion=False)
        await page.get_by_role('button',name='Save model',exact=True).click()
        assert (await page.evaluate('window.menus.menuStats()'))['submits']==0
        assert not await page.get_by_role('combobox',name='Model ID',exact=True).evaluate('e=>e.checkValidity()')
        await page.keyboard.press('Escape')
        await page.get_by_role('combobox',name='Agent connection',exact=True).click()
        assert await page.get_by_role('combobox',name='Agent connection',exact=True).evaluate("e=>getComputedStyle(e,'::picker(select)').backdropFilter==='none'")
        await page.keyboard.press('Escape')
        # Changing a member route must not activate its parent card's Enter handler.
        member=page.get_by_role('combobox',name='Model for',exact=False).first
        await member.scroll_into_view_if_needed();await member.focus();await member.press('Space')
        await page.keyboard.press('ArrowDown');await page.keyboard.press('Enter')
        assert (await page.evaluate('window.menus.menuStats()'))['selections']==0
        await page.get_by_role('button',name='Add',exact=True).click()
        upstream=page.get_by_role('combobox',name='Choose an upstream Crew',exact=True)
        await upstream.click()
        await page.get_by_role('option',name='Source Crew',exact=True).click()
        assert (await page.evaluate('window.menus.menuStats()'))['upstreamChanges']==1
        await page.emulate_media(forced_colors='active')
        await page.get_by_role('combobox',name='Agent connection',exact=True).scroll_into_view_if_needed()
        await page.get_by_role('combobox',name='Agent connection',exact=True).click()
        assert await page.get_by_role('combobox',name='Agent connection',exact=True).evaluate("e=>getComputedStyle(e,'::picker(select)').borderTopStyle==='solid'")
        await page.keyboard.press('Escape')
        await page.emulate_media(forced_colors='none',reduced_motion='no-preference')
        await mount(motion=True)
        animated=page.get_by_role('combobox',name='Agent connection',exact=True)
        await animated.click()
        assert await animated.evaluate("e=>getComputedStyle(e,'::picker(select)').transitionDuration.split(',').some(v=>parseFloat(v)>0)")
        await page.keyboard.press('Escape')
        # Exiting picker visuals must not intercept the next user click.
        assert await animated.evaluate("e=>getComputedStyle(e,'::picker(select)').pointerEvents==='none'")
        assert not errors,errors
        assert not blocked,blocked
        print('PASS: 6 themed/responsive menu layouts, native keyboard/change/disabled behavior, 100-route scrolling, editable model selection and custom IDs, required validation, viewport bounds, solid/reduced-motion/high-contrast modes, member keyboard isolation; no account/API calls.')
        await browser.close()


if __name__=='__main__':
    asyncio.run(main())
