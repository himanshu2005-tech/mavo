"""Real motion/input controls against isolated UI fixtures. No accounts or inference."""

import argparse
import asyncio
from pathlib import Path
from urllib.parse import urlsplit

from mavo.desktop_actions import installed_browsers
from playwright.async_api import async_playwright


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:1432")
    args = parser.parse_args()
    base = args.url.rstrip("/")
    Path(".build").mkdir(exist_ok=True)
    errors, requests = [], []
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=next(iter(installed_browsers().values())), headless=True
        )
        context = await browser.new_context(
            viewport={"width": 1280, "height": 800}, reduced_motion="no-preference"
        )

        async def fence(route):
            address = urlsplit(route.request.url)
            if address.netloc != urlsplit(base).netloc or "/api/" in address.path:
                requests.append(address.path)
                await route.abort()
            else:
                await route.continue_()

        await context.route("**/*", fence)
        page = await context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(base + "/preview.html?view=motion-fixture&theme=dark")
        await page.evaluate(
            "async () => { window.fixture=await import('/scripts/workspace-refinement-probe.tsx'); window.fixture.mountWorkspace({count:100}); }"
        )
        field = page.get_by_label("Message Mavo", exact=True)
        await page.wait_for_function(
            "!document.querySelector('[aria-label=\"Message Mavo\"]').disabled"
        )
        assert await page.locator("html").get_attribute("data-motion") == "on"
        await page.evaluate("""() => {
          window.letterStarts=[];
          window.typingFeedbackSeen=false;
          document.addEventListener('input',e=>{if(e.target.closest?.('.composer')?.dataset.typing==='true')window.typingFeedbackSeen=true;});
          document.addEventListener('animationstart',e=>{if(e.animationName==='mavo-letter-form')window.letterStarts.push(e.target.textContent);});
        }""")
        await field.focus()
        await field.press_sequentially("Need an internship", delay=1)
        await page.wait_for_function("window.letterStarts.length > 0")
        await field.press("A")
        await page.wait_for_function("window.letterStarts.includes('A')")
        await field.press("Backspace")
        assert await page.locator(".letter-formation").count() == 0
        assert await page.locator(".mention-mirror").text_content() == "Need an internship\n"
        assert await field.input_value() == "Need an internship"
        assert await page.evaluate("window.fixture.snapshot().input") == "Need an internship"
        assert await field.evaluate("e => e.selectionStart === e.value.length")
        assert await field.evaluate("e => getComputedStyle(e).outlineStyle === 'none'")
        assert await page.locator(".composer").evaluate(
            "e => getComputedStyle(e).outlineStyle !== 'none'"
        )
        # Check feedback when the native input fired, not after unrelated assertions:
        # the intentionally brief 280ms highlight may have expired on a busy machine.
        assert await page.evaluate("window.typingFeedbackSeen")
        await page.screenshot(path=".build/interface-motion-typing.png")
        # Native undo/redo and editing selections must retain the exact text.
        await field.press("Control+z")
        assert await field.input_value() != "Need an internship"
        await field.press("Control+y")
        assert await field.input_value() == "Need an internship"
        await field.evaluate("e => { e.setSelectionRange(8,18); }")
        await field.press_sequentially("job")
        assert await field.input_value() == "Need an job"
        # Real composition input; feedback neither cancels it nor transforms the text.
        composed = await field.evaluate("""e => {
          e.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true,data:'న'}));
          Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(e,'నమస్తే');
          const input=new InputEvent('input',{bubbles:true,data:'నమస్తే',inputType:'insertCompositionText',isComposing:true});
          e.dispatchEvent(input);
          e.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true,data:'నమస్తే'}));
          return input.defaultPrevented;
        }""")
        assert not composed
        assert await page.locator(".letter-formation").count() == 0
        assert await field.input_value() == "నమస్తే"
        assert await page.evaluate("window.fixture.snapshot().input") == "నమస్తే"

        # A new room mounts on the next frame, not after the outgoing fade. Old controls are inert.
        await page.evaluate("window.fixture.changeMotion({pace:'calm'})")
        for name in ["Morning Brief", "Reading Desk"]:
            result = await page.evaluate("""async name => {
              [...document.querySelectorAll('.rooms-rail .room-row')].find(e=>e.getAttribute('aria-label')?.startsWith(name+':')).click();
              await new Promise(requestAnimationFrame);
              return {name:document.querySelector('.room-swap:not([inert]) .room-head h2')?.textContent,
                exitsSafe:[...document.querySelectorAll('.room-swap[aria-hidden=true]')].every(e=>e.inert)};
            }""", name)
            assert result == {"name": name, "exitsSafe": True}, result
        await page.get_by_role("navigation", name="Rooms", exact=True).get_by_role("button", name="Mavo — Make and change agents, ask anything", exact=True).click()
        await field.wait_for()

        await page.evaluate("window.fixture.showMotionControls()")
        controls = page.get_by_label("Motion settings", exact=True)
        await controls.get_by_label("Speed", exact=True).select_option("calm")
        assert (
            await page.locator("html").evaluate("e => e.style.getPropertyValue('--motion-control')")
            == "200ms"
        )
        await controls.get_by_label("Typing feedback", exact=False).uncheck()
        await page.evaluate("window.fixture.hideMotionControls()")
        await field.fill("No typing animation")
        assert await page.locator(".composer").get_attribute("data-typing") is None
        assert await page.locator(".letter-formation").count() == 0
        await page.evaluate("window.fixture.showMotionControls()")
        await controls.get_by_label("Reveal new replies", exact=False).uncheck()
        await page.evaluate("window.fixture.showReply()")
        assert (
            await page.locator("#reply-motion-probe").text_content()
            == "A complete, accessible reply. " * 10
        )
        assert await page.locator("#reply-motion-probe .type-caret").count() == 0
        await page.evaluate("window.fixture.showMotionControls()")
        await controls.get_by_role("button", name="Off", exact=True).click()
        assert await page.locator("html").get_attribute("data-motion") == "off"
        assert await controls.get_by_label("Speed", exact=True).is_disabled()
        assert await controls.get_by_role("button", name="Subtle", exact=True).is_enabled()
        assert await controls.get_by_role("button", name="Off", exact=True).evaluate(
            "e => getComputedStyle(e).transitionDuration === '0s'"
        )
        await page.evaluate("window.fixture.hideMotionControls()")
        await field.fill("Immediate typing with motion off")
        assert await field.input_value() == "Immediate typing with motion off"
        assert await page.locator(".composer").get_attribute("data-typing") is None

        # Preferences survive a reload; no server or credential is involved.
        await page.reload()
        await page.evaluate(
            "async () => { window.fixture=await import('/scripts/workspace-refinement-probe.tsx'); window.fixture.mountWorkspace(); }"
        )
        await field.wait_for()
        assert await page.locator("html").get_attribute("data-motion") == "off"
        assert await page.evaluate("window.fixture.motionState().preferences.pace") == "calm"

        # Another Mavo window changing the same local preference updates this one immediately.
        sibling = await context.new_page()
        await sibling.goto(base + "/preview.html?view=motion-fixture&theme=dark")
        await sibling.evaluate(
            "localStorage.setItem('mavo-motion-v1', JSON.stringify({mode:'subtle',pace:'quick',typing:true,replies:true}))"
        )
        await page.wait_for_function("document.documentElement.dataset.motion === 'on'")
        await sibling.close()
        await page.emulate_media(reduced_motion="reduce")
        await page.wait_for_function("document.documentElement.dataset.motion === 'off'")
        await page.evaluate("window.fixture.showMotionControls()")
        await controls.get_by_text(
            "Windows reduced motion is enabled. Animations are paused."
        ).wait_for()
        await controls.get_by_role("button", name="Subtle", exact=True).click()
        assert await page.locator("html").get_attribute("data-motion") == "off"
        await page.emulate_media(reduced_motion="no-preference")
        await page.wait_for_function("document.documentElement.dataset.motion === 'on'")
        await page.screenshot(path=".build/interface-motion-settings.png")
        await page.evaluate("window.fixture.hideMotionControls()")
        assert await page.evaluate("window.fixture.snapshot().attempted") == []
        assert not errors, errors
        assert not requests, requests
        await browser.close()
    print(
        "PASS: native typing/selection/undo/redo/IME, focus and feedback, live controls, reply reveal, Off, reload persistence, cross-window sync and Windows reduced motion. No API/model requests."
    )


if __name__ == "__main__":
    asyncio.run(main())
