"""Window-level dialogs under real frosted drawers. Fixtures only, never live deletes."""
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
        browser = await p.chromium.launch(executable_path=next(iter(installed_browsers().values())), headless=True)
        page = await browser.new_page(reduced_motion='reduce')
        page.on('pageerror', lambda error: errors.append(str(error)))
        async def fence(route):
            url = urlsplit(route.request.url)
            if url.netloc != urlsplit(origin).netloc or '/api/' in url.path:
                blocked.append(url.path); await route.abort()
            else:
                await route.continue_()
        await page.route('**/*', fence)
        await page.goto(origin + '/preview.html?view=window-fixture')
        await page.evaluate("async()=>{window.w=await import('/scripts/window-overlays-probe.tsx')}")

        async def bounds(dialog):
            await dialog.wait_for()
            size = page.viewport_size
            box = await dialog.bounding_box()
            assert box and size and box['x'] >= -1 and box['y'] >= -1 and box['x']+box['width'] <= size['width']+1 and box['y']+box['height'] <= size['height']+1, box
            assert await dialog.evaluate('e=>e.scrollWidth<=e.clientWidth+1'), 'horizontal dialog overflow'
            layer = page.locator('.modal-layer').last
            assert await layer.evaluate('e=>e.parentElement===document.body')
            scrim = await layer.locator('.sheet-backdrop').bounding_box()
            assert scrim and scrim['x'] == 0 and scrim['y'] == 0 and scrim['width'] == size['width'] and scrim['height'] == size['height'], scrim

        for theme in ['dark', 'light']:
            for width, height in [(1920,1080),(1440,900),(1100,800),(920,700),(768,640)]:
                await page.set_viewport_size({'width':width,'height':height})
                await page.evaluate('t=>window.w.mountRoomWindows(t)', theme)
                await page.get_by_role('button', name='Its settings', exact=True).click()
                drawer = page.locator('.room-drawer')
                delete = drawer.get_by_role('button', name='Delete', exact=True)
                await delete.click()
                dialog = page.get_by_role('alertdialog', name='Delete Crew?')
                await bounds(dialog)
                cancel = dialog.get_by_role('button', name='Cancel', exact=True)
                confirm = dialog.get_by_role('button', name='Delete Crew', exact=True)
                await confirm.focus(); await page.keyboard.press('Tab')
                assert await cancel.evaluate('e=>e===document.activeElement')
                await page.keyboard.press('Shift+Tab')
                assert await confirm.evaluate('e=>e===document.activeElement')
                if width in [1440,768]:
                    await page.screenshot(path=f'.build/windows-delete-{theme}-{width}.png', animations='disabled')
                await cancel.click()
                assert await delete.evaluate('e=>e===document.activeElement')
                assert await drawer.is_visible()
                await delete.click(); await page.keyboard.press('Escape')
                assert not await page.get_by_role('alertdialog').count()
                assert await drawer.is_visible()
                await drawer.get_by_role('button', name='Edit', exact=True).click()
                edit = page.get_by_role('dialog', name='Edit Crew', exact=True)
                await bounds(edit)
                await edit.get_by_role('button', name='Close Crew form', exact=True).click()
                assert await drawer.is_visible()
                assert await drawer.evaluate('e=>e.scrollWidth<=e.clientWidth+1')
                await drawer.get_by_role('button', name='Expand workflow', exact=True).click()
                flow = page.get_by_role('dialog', name='How it works', exact=True)
                await flow.wait_for()
                assert await flow.evaluate('e=>e.parentElement===document.body && e.matches(":modal")')
                await page.keyboard.press('Escape')
                assert await drawer.is_visible()
                assert not await page.evaluate('window.w.windowStats().attempted')

            # Even a transformed, overflow-clipped tiny host cannot trap an app dialog.
            for width,height in [(1440,900),(768,640),(360,320)]:
                await page.set_viewport_size({'width':width,'height':height})
                await page.evaluate('t=>window.w.mountFilteredWindows(t)', theme)
                for kind, title in [('delete','Delete Crew?'),('rename','Rename chat'),('chat-delete','Delete chat?'),('builder','Create Crew')]:
                    trigger = page.get_by_role('button', name='Open '+kind, exact=True)
                    await trigger.click()
                    dialog = page.get_by_role('alertdialog' if kind=='delete' else 'dialog', name=title, exact=True)
                    # Natural builder assigns role=dialog to the scrim; measure its inner sheet.
                    await bounds(dialog.locator('.sheet') if kind=='builder' else dialog)
                    if kind=='builder':
                        await dialog.get_by_role('button', name='Discard', exact=True).click()
                        await bounds(page.get_by_role('alertdialog', name='Discard setup?', exact=True))
                        await page.keyboard.press('Escape')
                        assert await dialog.is_visible()
                        await page.keyboard.press('Escape')
                    else:
                        await page.keyboard.press('Escape')
                    assert not await page.locator('.modal-layer').count()
                    assert await trigger.evaluate('e=>e===document.activeElement')
                await page.get_by_role('button', name='Privacy policy', exact=True).click()
                await page.get_by_role('dialog', name='Privacy policy', exact=True).wait_for()
                await page.keyboard.press('Escape')
                assert not await page.locator('dialog[open]').count()
                assert not await page.evaluate('window.w.windowStats().attempted')

        # Busy/failure handling uses a held synthetic promise, not a real deletion.
        await page.get_by_role('button', name='Open delete', exact=True).click()
        dialog = page.get_by_role('alertdialog')
        await dialog.get_by_role('button', name='Delete Crew', exact=True).click()
        assert await dialog.get_by_role('button', name='Cancel', exact=True).is_disabled()
        await page.keyboard.press('Escape'); assert await dialog.is_visible()
        await page.evaluate('window.w.rejectFixtureDeletion()')
        await dialog.get_by_role('alert').wait_for()
        await dialog.get_by_role('button', name='Cancel', exact=True).click()
        assert await page.evaluate('window.w.windowStats().fakeDeletes') == 1
        assert not errors, errors
        assert not blocked, blocked
        print('PASS: 10 real room/drawer layouts; window-wide Delete/Edit, workflow and privacy readers, transformed-host rename/delete/builder, nested Escape, focus trapping/restoration, tiny windows, busy/failure handling; no live actions or external requests.')
        await browser.close()


asyncio.run(main())
