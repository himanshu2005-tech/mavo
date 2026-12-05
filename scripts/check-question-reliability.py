"""Reply routing/error/retry tests with fake APIs. No live agents, accounts or credits."""
import asyncio
from urllib.parse import urlsplit
from mavo.desktop_actions import installed_browsers
from playwright.async_api import async_playwright


async def main():
    origin = 'http://127.0.0.1:1432'
    errors, blocked = [], []
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=next(iter(installed_browsers().values())), headless=True)
        page = await browser.new_page(reduced_motion='reduce')
        page.on('pageerror', lambda error: errors.append(str(error)))
        async def fence(route):
            url = urlsplit(route.request.url)
            if url.netloc != urlsplit(origin).netloc or '/api/' in url.path:
                blocked.append(url.path); await route.abort()
            else: await route.continue_()
        await page.route('**/*', fence)
        await page.goto(origin + '/preview.html?view=question-fixture')
        await page.evaluate("async()=>{window.q=await import('/scripts/question-reliability-probe.tsx')}")
        for theme in ['dark','light']:
            for width,height in [(1440,900),(768,640),(360,460)]:
                await page.set_viewport_size({'width':width,'height':height})
                await page.evaluate('t=>window.q.mountQuestions(t)', theme)
                # Sections without explicit landmarks need their aria-label locator.
                task = page.locator('section[aria-label="Task date"]')
                await task.get_by_role('alert').wait_for()
                assert 'offline' in await task.inner_text()
                assert 'no longer' not in await task.inner_text()
                await page.evaluate('window.q.reconnectTask()')
                await task.get_by_role('button', name='Retry loading question', exact=True).click()
                answer = task.get_by_label('Your answer', exact=True)
                await answer.wait_for(); await answer.fill('25 November')
                await task.locator('form').evaluate('f=>{f.requestSubmit();f.requestSubmit();}')
                assert await answer.is_disabled()
                assert len((await page.evaluate('window.q.questionStats()'))['requests']) == 1
                await page.evaluate('window.q.failTaskReply()')
                await task.get_by_role('alert').wait_for()
                assert await answer.input_value() == '25 November'
                await page.evaluate('window.q.allowTaskReply()')
                await task.get_by_role('button', name='Send', exact=True).click()
                await task.get_by_text('Answer saved.', exact=True).wait_for()
                stats = await page.evaluate('window.q.questionStats()')
                assert stats['acknowledgements'] == ['date']
                assert stats['requests'][-1] == {'kind':'task','run':'test-run','step':'date','text':'25 November'}
                crew = page.locator('section[aria-label="Crew question"]')
                await crew.get_by_label('Your answer', exact=True).fill('Evening')
                await crew.get_by_role('button', name='Send', exact=True).click()
                await crew.get_by_role('button', name='Refresh questions', exact=True).wait_for()
                assert (await page.evaluate('window.q.questionStats()'))['acknowledgements'] == ['date']
                assert await page.locator('#questions-probe').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
                assert not stats['attempted']
        # A late response to q1 must not reset or acknowledge the newly displayed q2.
        await page.evaluate("window.q.mountQuestions('dark');window.q.holdReminder()")
        crew = page.locator('section[aria-label="Crew question"]')
        await crew.get_by_label('Your answer', exact=True).fill('Old answer')
        await crew.get_by_role('button', name='Send', exact=True).click()
        await page.evaluate("window.q.changeQuestion('q2')")
        await page.wait_for_function("document.querySelector('section[aria-label=\"Crew question\"] input').value===''")
        await crew.get_by_label('Your answer', exact=True).fill('New answer')
        await page.evaluate("window.q.resolveReminder('q1')")
        assert await crew.get_by_label('Your answer', exact=True).input_value() == 'New answer'
        assert not (await page.evaluate('window.q.questionStats()'))['acknowledgements']
        await page.evaluate('window.q.allowReminder()')
        await crew.get_by_role('button', name='Send', exact=True).click()
        await crew.get_by_text('Answer saved.', exact=True).wait_for()
        assert (await page.evaluate('window.q.questionStats()'))['acknowledgements'] == ['q2']
        assert not errors, errors
        assert not blocked, blocked
        print('PASS: needs-you tasks, offline load/retry, retained reply drafts, duplicate-submit lock, exact step routing, stale alerts not treated as success, late responses isolated by question ID, both themes and three sizes; no live actions or model calls.')
        await browser.close()


asyncio.run(main())
