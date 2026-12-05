"""Regression for the real history popover, including long names and toolbar CSS.

Uses isolated UI fixtures. No real Mavo backend, account, Crew or model calls.
"""
import asyncio
from pathlib import Path
from urllib.parse import urlsplit

from mavo.desktop_actions import installed_browsers
from playwright.async_api import async_playwright


async def main():
    origin = "http://127.0.0.1:1432"
    errors, blocked = [], []
    Path(".build").mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=next(iter(installed_browsers().values())),headless=True)
        page = await browser.new_page(viewport={"width":1920,"height":1080},reduced_motion="reduce")
        page.on("pageerror",lambda error:errors.append(str(error)))
        async def fence(route):
            url = urlsplit(route.request.url)
            if url.netloc != urlsplit(origin).netloc or "/api/" in url.path:
                blocked.append(url.path)
                await route.abort()
            else:
                await route.continue_()
        await page.route("**/*",fence)
        await page.goto(origin+"/preview.html?view=history-fixture")
        await page.evaluate("async()=>{window.fixture=await import('/scripts/workspace-refinement-probe.tsx');window.app=(await import('/src/store/app.ts')).useAppStore;window.api=(await import('/src/lib/api.ts')).api;}")
        async def mount(theme, map_view=False, count=60):
            await page.evaluate("""({theme,map,count})=>{
              document.documentElement.dataset.theme=theme;
              window.fixture.mountWorkspace({history:true,map});
              const seed=window.app.getState().conversations[0];
              const chats=Array.from({length:count},(_,i)=>({...seed,id:'history-'+i,title:'Plan '+i+' — '+'Check my mail and plan the day with travel and preparation. '.repeat(8)}));
              window.api.coreConversations=async()=>chats;
              window.app.setState({conversations:chats,activeConversationId:chats[0]?.id??null,chatOpen:true});
            }""", {"theme":theme,"map":map_view,"count":count})
            await page.wait_for_function("!document.querySelector('[aria-label=\"Message Mavo\"]').disabled")
            await page.get_by_role("button",name="Chats",exact=True).click()
            await page.locator(".chat-history-pop").wait_for()
        for theme in ("dark","light"):
            for map_view in (False,True):
                for width,height in ((1920,1080),(1440,900),(920,720),(768,640)):
                    await page.set_viewport_size({"width":width,"height":height})
                    await mount(theme,map_view)
                    for selector in (".chat-history-pop", ".chat-history-pop .chat-history", ".chat-history-pop .chat-history-list"):
                        assert await page.locator(selector).evaluate("e=>e.scrollWidth<=e.clientWidth+1"), (theme,map_view,width,selector)
                    box=await page.locator(".chat-history-pop").bounding_box()
                    assert box and box["x"]>=0 and box["x"]+box["width"]<=width+1
                    row=page.locator(".chat-history-pop .chat-history-row").first
                    await row.hover()
                    assert await row.locator(".chat-history-select").evaluate("e=>getComputedStyle(e).display==='flex' && !e.hasAttribute('title')")
                    assert await row.locator(".chat-history-title").evaluate("e=>getComputedStyle(e).textOverflow==='ellipsis' && e.clientWidth>50 && e.scrollWidth>e.clientWidth")
                    assert await page.locator(".chat-history-pop .chat-history-new").evaluate("e=>getComputedStyle(e).display==='flex'")
                    row_box=await row.bounding_box()
                    for button in await row.locator(".chat-history-tools button").all():
                        button_box=await button.bounding_box()
                        assert button_box and row_box and button_box["x"]+button_box["width"]<=row_box["x"]+row_box["width"]+1
                    assert await page.locator(".chat-history-list").evaluate("e=>e.scrollHeight>e.clientHeight")
                    if width==768 and not map_view:
                        await page.screenshot(path=f".build/chat-history-{theme}-768.png",animations="disabled")
                    await page.keyboard.press("Escape")
                    assert not await page.locator(".chat-history-pop").count()
                    assert await page.get_by_role("button",name="Chats",exact=True).evaluate("e=>e===document.activeElement")
                    assert not await page.evaluate("window.fixture.snapshot().attempted")
        for count in (0,1):
            await mount("dark",count=count)
            assert await page.locator(".chat-history-pop .chat-history-row").count()==count
            assert await page.locator(".chat-history-pop").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
            await page.locator(".chat-history-pop .chat-history-new").click()
            assert not await page.locator(".chat-history-pop").count()
        assert not errors,errors
        assert not blocked,blocked
        print("PASS: 16 room/map theme-size combinations, 60 long chat titles, visible controls, vertical-only scrolling, Escape/focus, empty/single history, zero API calls.")
        await browser.close()


if __name__=="__main__":
    asyncio.run(main())
