"""Finite line-first glass entrances, with real native input and no backend/provider access."""

import argparse
import asyncio
from pathlib import Path
from urllib.parse import urlsplit

from mavo.desktop_actions import installed_browsers
from playwright.async_api import async_playwright


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:1432")
    origin = parser.parse_args().url.rstrip("/")
    errors, requests = [], []
    Path(".build").mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=next(iter(installed_browsers().values())), headless=True
        )
        page = await browser.new_page(
            viewport={"width": 1440, "height": 960}, reduced_motion="no-preference"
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
        await page.goto(origin + "/preview.html?view=entrance-fixture&theme=dark")
        await page.evaluate(
            "async()=>{window.glass=await import('/scripts/glass-ui-probe.tsx');window.motion=await import('/src/lib/motionPreferences.ts');window.material=await import('/src/lib/materialPreferences.ts');window.scene=await import('/src/lib/sceneEntrance.ts');}"
        )

        async def mount():
            await page.evaluate("()=>{window.glass.restartEntrance();window.glass.mountGlass({motion:'subtle'});}")
            await page.locator(".home[data-glass-entrance=true]").wait_for()

        await mount()
        samples = await page.evaluate("""async()=>{
          const scene=document.querySelector('.home');
          const art=scene.querySelector(':scope>.glass-backdrop');
          window.sceneArt=art;
          const animations=scene.getAnimations({subtree:true}).filter(a=>['mavo-ribbon-unfurl','mavo-glass-arrive'].includes(a.animationName));
          window.sceneAnimations=animations;
          const samples=[];
          for(const t of [80,1000,2000]){
            for(const a of animations){a.pause();a.currentTime=t;}
            await new Promise(requestAnimationFrame);
            const clip=getComputedStyle(art).clipPath;
            const right=Number(clip.match(/inset\\(\\S+\\s+([\\d.]+)%/)?.[1]);
            samples.push({right,clip,panel:Number(getComputedStyle(scene.querySelector('.rooms-main')).opacity)});
          }
          return samples;
        }""")
        assert samples[0]["right"] > samples[1]["right"] > samples[2]["right"], samples
        assert all(s['panel'] == 0 for s in samples), samples  # Line first, no overlapping panes.
        stages = await page.evaluate("""async()=>{
          const scene=document.querySelector('.home'), result=[];
          for(const t of [2280,2440,2600,2760]){
            for(const a of window.sceneAnimations){a.currentTime=t;}
            await new Promise(requestAnimationFrame);
            result.push(['.home-bar','.rooms-rail','.rooms-main','.chat-composer'].map(s=>Number(getComputedStyle(scene.querySelector(s)).opacity)));
          }
          return result;
        }""")
        for index, opacities in enumerate(stages):
            assert all(value == 1 for value in opacities[:index]), stages
            assert 0 < opacities[index] < 1, stages
            assert all(value == 0 for value in opacities[index+1:]), stages
        await page.screenshot(path=".build/ribbon-entrance-progress.png")
        await page.evaluate("window.sceneAnimations.forEach(a=>a.finish())")
        await page.wait_for_function(
            "!document.querySelector('.home').hasAttribute('data-glass-entrance')"
        )
        # Typing updates the existing scene; it never restarts the entrance.
        field = page.get_by_label("Message Mavo", exact=True)
        await field.fill("Keep this native input immediate")
        assert await field.input_value() == "Keep this native input immediate"
        assert await page.evaluate(
            "window.sceneArt===document.querySelector('.home>.glass-backdrop')"
        )
        assert not await page.locator(".home[data-glass-entrance]").count()
        # An actual remount in the same application window must not replay startup.
        await page.evaluate("window.glass.mountGlass({motion:'subtle'})")
        await field.wait_for()
        assert not await page.locator('.home[data-glass-entrance]').count()

        # A pointer or keyboard focus makes all controls available before normal handlers.
        await mount()
        await field.focus()
        await page.wait_for_function(
            "!document.querySelector('.home').hasAttribute('data-glass-entrance')"
        )
        await field.press_sequentially("No waiting")
        assert await field.input_value() == "No waiting"
        await mount()
        await page.get_by_role("button", name="Settings", exact=True).click()
        await page.locator(".workspace-sheet").wait_for()
        assert await page.locator('.workspace-sheet>.glass-backdrop').evaluate("e=>getComputedStyle(e).animationName==='none'")
        assert not await page.locator(".home[data-glass-entrance]").count()
        await page.evaluate("window.motion.setMotionPreferences({mode:'off'})")
        assert not await page.locator("[data-glass-entrance]").count()
        await page.evaluate("window.motion.setMotionPreferences({mode:'subtle'})")
        assert not await page.locator(
            "[data-glass-entrance]"
        ).count()  # Do not replay on re-enable.

        await mount()
        await page.evaluate("window.material.setMaterial('solid')")
        assert not await page.locator("[data-glass-entrance]").count()
        await mount()
        await page.emulate_media(reduced_motion="reduce")
        await page.wait_for_function("!document.querySelector('[data-glass-entrance]')")
        await page.emulate_media(reduced_motion="no-preference")
        assert not await page.locator("[data-glass-entrance]").count()
        # New scenes under reduced motion show everything immediately.
        await page.emulate_media(reduced_motion="reduce")
        await page.evaluate("window.glass.mountGlass({motion:'subtle'})")
        await field.wait_for()
        assert not await page.locator("[data-glass-entrance]").count()
        # A real delayed local-service -> onboarding -> workspace handoff shares its
        # clock, including React StrictMode. It must not draw from the left twice.
        await page.emulate_media(reduced_motion='no-preference')
        await page.evaluate('window.glass.mountStartupFlow()')
        await page.locator('.startup-screen[data-glass-entrance=true]').wait_for()
        await page.wait_for_timeout(120)
        await page.evaluate('window.glass.releaseStartup()')
        await page.locator('.onboarding[data-glass-entrance=true]').wait_for()
        setup_offset = await page.locator('.onboarding').evaluate("e=>parseFloat(e.style.getPropertyValue('--scene-elapsed'))")
        assert setup_offset >= 100, setup_offset
        await page.wait_for_timeout(120)
        await page.evaluate('window.glass.releaseOnboarding()')
        await page.locator('.home[data-glass-entrance=true]').wait_for()
        workspace_offset = await page.locator('.home').evaluate("e=>parseFloat(e.style.getPropertyValue('--scene-elapsed'))")
        assert workspace_offset > setup_offset, (setup_offset, workspace_offset)
        assert await page.locator('.glass-backdrop[data-variant=workspace][data-reveal=true]').count() == 1
        await page.wait_for_function("!document.querySelector('[data-glass-entrance]')")
        assert await page.locator('.home .rooms-main').evaluate("e=>getComputedStyle(e).opacity==='1'")
        assert not await page.evaluate('window.glass.unexpectedCalls()')
        assert not errors, errors
        assert not requests, requests
        await browser.close()
    print(
        "PASS: line-first drawing, non-overlapping panel phases, no remount/typing replay, shared startup/onboarding/workspace clock under StrictMode, immediate interaction, Off/Solid/reduced motion; no API or model requests."
    )


if __name__ == "__main__":
    asyncio.run(main())
