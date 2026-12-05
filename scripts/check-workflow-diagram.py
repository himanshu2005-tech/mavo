"""Real responsive workflow layout, connectors and reader; fixtures only, no account access."""

import asyncio
from pathlib import Path
from urllib.parse import urlsplit

from mavo.desktop_actions import installed_browsers
from playwright.async_api import async_playwright


async def main():
    origin = "http://127.0.0.1:1432"
    errors, requests = [], []
    Path(".build").mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=next(iter(installed_browsers().values())), headless=True
        )
        page = await browser.new_page(
            viewport={"width": 1280, "height": 1000}, reduced_motion="reduce"
        )
        page.on("pageerror", lambda e: errors.append(str(e)))

        async def fence(route):
            address = urlsplit(route.request.url)
            if address.netloc != urlsplit(origin).netloc or "/api/" in address.path:
                requests.append(address.path)
                await route.abort()
            else:
                await route.continue_()

        await page.route("**/*", fence)
        await page.goto(origin + "/preview.html?view=workflow-fixture&theme=dark")
        await page.evaluate(
            "async()=>{window.flow=await import('/scripts/workflow-diagram-probe.tsx')}"
        )

        async def mount(**options):
            await page.evaluate("o=>window.flow.mount(o)", options)
            await page.wait_for_function("document.querySelector('.wf-lines path[data-edge]')")
            await page.evaluate(
                "()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))"
            )

        async def validate(selector=".workflow-view"):
            result = await page.locator(selector).evaluate("""el=>{
              const b=el.getBoundingClientRect();
              const cards=[...el.querySelectorAll('[data-node]')];
              const paths=[...el.querySelectorAll('path[data-edge]')];
              const bad=[];
              for(const path of paths){
                const [from,to]=path.dataset.edge.split('>');
                const svg=path.ownerSVGElement.getBoundingClientRect();
                for(const node of cards){
                  if([from,to].includes(node.dataset.node))continue;
                  const r=node.getBoundingClientRect();
                  for(let i=0;i<=60;i++){
                    const pt=path.getPointAtLength(path.getTotalLength()*i/60);
                    const x=pt.x+svg.left,y=pt.y+svg.top;
                    if(x>r.left+1&&x<r.right-1&&y>r.top+1&&y<r.bottom-1){bad.push(path.dataset.edge);break;}
                  }
                }
              }
              return {bad,overflow:el.scrollWidth>el.clientWidth+1,
                small:cards.some(n=>n.getBoundingClientRect().width<140),
                fonts:[...el.querySelectorAll('.wf-title')].map(n=>parseFloat(getComputedStyle(n).fontSize)),
                edgeCount:paths.length, cards:cards.length,
                escaped:cards.some(n=>{const r=n.getBoundingClientRect();return r.left<b.left-1||r.right>b.right+1})};
            }""")
            assert not result["bad"], result
            assert not result["overflow"] and not result["escaped"], result
            assert not result["small"], result
            assert min(result["fonts"]) >= 13, result
            return result

        for theme in ("dark", "light"):
            for width in (260, 320, 420, 600, 900):
                await mount(width=width, theme=theme)
                result = await validate()
                assert result["cards"] == 8 and result["edgeCount"] == 7, result
                assert not await page.locator(".wf-dot").count()
                if theme == "dark" and width in (320, 420, 900):
                    await page.screenshot(path=f".build/workflow-{width}.png", full_page=True)
            await mount(width=420, theme=theme, many=True)
            await validate()
            expand = page.get_by_role("button", name="Expand workflow")
            await expand.click()
            dialog = page.get_by_role("dialog")
            await dialog.wait_for()
            await validate(".wf-dialog-scroll")
            await page.screenshot(path=f".build/workflow-expanded-{theme}.png")
            assert await dialog.get_by_role("button", name="Close workflow").evaluate(
                "e=>e===document.activeElement"
            )
            await page.keyboard.press("Shift+Tab")
            assert await dialog.evaluate("e=>e.contains(document.activeElement)")
            await page.keyboard.press("Escape")
            await dialog.wait_for(state="detached")
            assert await expand.evaluate("e=>e===document.activeElement")

        # Details and live state use actual input props, never inferred timer activity.
        await mount(width=420, state="working")
        assert await page.get_by_text("Working", exact=True).count() == 1
        assert not await page.locator(".wf-dot").count()  # OS reduced motion wins.
        before = await page.locator(".wf").bounding_box()
        await page.get_by_role("button", name="Agent Reads it").click()
        await page.get_by_text("Works out who wrote", exact=False).wait_for()
        await validate()
        after = await page.locator(".wf").bounding_box()
        assert after["height"] > before["height"]
        await page.emulate_media(reduced_motion="no-preference")
        await page.wait_for_function("document.querySelector('.wf-dot')")
        await mount(width=420, state="blocked")
        assert await page.get_by_text("Blocked", exact=True).count() == 1
        assert not await page.locator(".wf-dot").count()
        await mount(width=320, solid=True)
        await validate()

        # Every explicit expansion animates the reader, real diagram lines and row reveal.
        # It is a presentation entrance, not a fake live-work animation.
        await mount(width=420)
        for _ in range(2):
            await page.get_by_role("button", name="Expand workflow").click()
            await page.wait_for_function("document.querySelector('.wf-dialog path[data-edge]')")
            sample = await page.evaluate("""()=>{
              const dialog=document.querySelector('.wf-dialog');
              const animations=dialog.getAnimations({subtree:true});
              const reader=animations.find(a=>a.animationName==='wf-reader-open');
              const draw=animations.find(a=>a.animationName==='wf-connection-draw');
              const names=animations.map(a=>a.animationName);
              for(const a of animations)a.pause();
              reader.currentTime=0;draw.currentTime=0;
              const before={opacity:getComputedStyle(dialog).opacity,line:getComputedStyle(draw.effect.target).strokeDashoffset};
              reader.currentTime=reader.effect.getTiming().duration;draw.currentTime=draw.effect.getTiming().duration;
              const after={opacity:getComputedStyle(dialog).opacity,line:getComputedStyle(draw.effect.target).strokeDashoffset};
              for(const a of animations)a.finish();
              return {names,before,after};
            }""")
            assert {"wf-reader-open", "wf-step-arrive", "wf-connection-draw"} <= set(
                sample["names"]
            ), sample
            assert float(sample["before"]["opacity"]) < float(sample["after"]["opacity"]), sample
            assert float(sample["before"]["line"].removesuffix("px")) > float(
                sample["after"]["line"].removesuffix("px")
            ), sample
            await validate(".wf-dialog-scroll")
            await page.keyboard.press("Escape")
        # Turning Motion Off or the OS reduced-motion preference takes effect immediately.
        await page.get_by_role("button", name="Expand workflow").click()
        await page.evaluate(
            "async()=>{const m=await import('/src/lib/motionPreferences.ts');m.setMotionPreferences({mode:'off'})}"
        )
        assert not await page.locator(".wf-dialog").evaluate(
            "e=>e.getAnimations({subtree:true}).some(a=>a.playState==='running')"
        )
        await page.keyboard.press("Escape")
        await page.emulate_media(reduced_motion="reduce")
        await page.get_by_role("button", name="Expand workflow").click()
        assert not await page.locator(".wf-dialog").evaluate(
            "e=>e.getAnimations({subtree:true}).some(a=>a.playState==='running')"
        )
        await page.keyboard.press("Escape")

        await page.emulate_media(reduced_motion="no-preference")
        await page.evaluate("window.flow.mount({folded:true})")
        await page.wait_for_function("document.documentElement.dataset.motion==='on'")
        await page.get_by_text("Show workflow", exact=True).click()
        await page.wait_for_function("document.querySelector('.setup-how path[data-edge]')")
        assert await page.locator(".setup-how").evaluate(
            "e=>e.getAnimations({subtree:true}).some(a=>a.animationName==='wf-connection-draw')"
        )
        await page.evaluate(
            "document.querySelector('.setup-how').getAnimations({subtree:true}).forEach(a=>a.finish())"
        )
        await validate()

        # Real window resize plus expanded reader at phone-scale desktop window.
        await page.emulate_media(reduced_motion="reduce")
        await page.set_viewport_size({"width": 360, "height": 640})
        await mount(width=420)
        await validate()
        await page.get_by_role("button", name="Expand workflow").click()
        await validate(".wf-dialog-scroll")
        await page.keyboard.press("Escape")
        # The adaptive journal reuses this real graph; only recorded live work lights up.
        await page.set_viewport_size({"width": 1280, "height": 1000})
        for width in (260, 420, 900):
            await page.evaluate(
                "o=>window.flow.mount(o)",
                {"width": width, "adaptive": True, "state": "blocked", "correction": True},
            )
            await page.get_by_text("Task-only approach", exact=False).click()
            await page.wait_for_function("document.querySelector('.wf-lines path[data-edge]')")
            result = await validate()
            assert result["cards"] == 3 and result["edgeCount"] == 2, result
            assert await page.get_by_text("Blocked", exact=True).count() == 1
            assert not await page.locator(".wf-dot").count()
            await page.get_by_text("Why the approach changed", exact=True).click()
            assert await page.get_by_text("Version 2: The exact sender", exact=False).is_visible()
            await page.get_by_text("Adjusted for this task", exact=False).click()
            assert await page.get_by_text("Use the end time checked as free.", exact=True).is_visible()
            assert await page.locator(".act-correction").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
            await page.get_by_role("button", name="Expand workflow").click()
            await validate(".wf-dialog-scroll")
            await page.keyboard.press("Escape")
        assert not errors, errors
        assert not requests, requests
        print(
            "PASS: 10 theme/width layouts, large branching graph, obstacle-free connectors, details reflow, replayed reader/line/step and accordion entrances, Motion Off/OS reduced motion, live/blocked states, modal focus/Escape, small-window reader, three adaptive journal/correction sizes; zero external requests."
        )
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
