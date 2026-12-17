"""Let me do it first: the person's clicks are recorded in the page, shown back in plain words,
saved by the agent's job, and given to every run as its first actions."""

import asyncio
import time

import pytest

from mavo import show_steps

PAGE = """<!doctype html><html><body>
<nav><a href="#settings" id="nav-settings">Settings</a> <a href="#x">Docs</a></nav>
<button aria-label="Open billing">💳</button>
<select name="period"><option>Daily</option><option>Monthly</option></select>
<input name="q" placeholder="Search usage">
<form><input name="user"><input type="password" name="pw"></form>
<input type="email" name="mail">
</body></html>"""


def test_the_recorder_writes_steps_whose_selectors_find_the_same_things_again():
    """In a real browser: each click, choice and typing is recorded with a selector the agent's
    browser.click uses as is; nothing typed into a sign-in form or an email field is."""
    playwright = pytest.importorskip("playwright.async_api")

    async def run():
        async with playwright.async_playwright() as p:
            browser = None
            for channel in ("msedge", "chrome", None):  # the browser Mavo itself uses first
                try:
                    browser = await p.chromium.launch(channel=channel) if channel else await p.chromium.launch()
                    break
                except Exception:  # noqa: BLE001 - not installed here
                    continue
            if browser is None:
                pytest.skip("no browser installed")
            page = await browser.new_page()
            await page.route("https://portal.example.com/**", lambda r: r.fulfill(body=PAGE, content_type="text/html"))
            await page.goto("https://portal.example.com/home")
            await page.evaluate(show_steps.RECORDER)
            await page.click("#nav-settings")
            await page.click("button[aria-label='Open billing']")
            await page.select_option("select[name=period]", label="Monthly")
            await page.fill("[placeholder='Search usage']", "march")
            await page.fill("input[name=user]", "himanshu")
            await page.fill("input[name=pw]", "hunter2")
            await page.fill("input[type=email]", "me@example.com")
            await page.evaluate("document.activeElement.blur()")  # a change event fires
            raw = await page.evaluate(show_steps.COLLECT)
            import json

            steps = json.loads(raw)
            found = [(s["selector"], await page.locator(s["selector"]).count()) for s in steps if s.get("selector") and s["do"] != "skipped"]
            await browser.close()
            return steps, found

    steps, found = asyncio.run(run())
    kinds = [(s["do"], s.get("label")) for s in steps]
    assert ("click", "Settings") in kinds and ("click", "Open billing") in kinds
    assert any(s["do"] == "select" and s["value"] == "Monthly" for s in steps)
    assert any(s["do"] == "fill" and s["text"] == "march" for s in steps)
    typed = " ".join(str(s.get("text") or "") for s in steps)
    assert "hunter2" not in typed and "himanshu" not in typed and "me@example.com" not in typed
    assert sum(s["do"] == "skipped" for s in steps) >= 2
    assert found and all(n >= 1 for _, n in found), found  # every recorded selector finds its element


def test_steps_become_a_route_in_plain_words_and_first_actions():
    recording = {"steps": [
        {"do": "click", "selector": 'role=link[name="Settings"]', "label": "Settings", "url": "https://www.airouter.in/", "at": 1},
        {"do": "click", "selector": 'role=link[name="Settings"]', "label": "Settings", "url": "https://www.airouter.in/", "at": 2},
        {"do": "click", "selector": 'role=tab[name="Credits"]', "label": "Credits", "url": "https://www.airouter.in/settings", "at": 3},
        {"do": "click", "selector": "text=\"Ad\"", "label": "Ad", "url": "https://ads.other.com/", "at": 4},
        {"do": "skipped", "label": "Password", "url": "https://www.airouter.in/login", "at": 5},
    ]}
    steps = show_steps.route(recording, "https://www.airouter.in/", {"url": "https://www.airouter.in/settings/credits", "title": "Credits"})
    words = [show_steps.plain(s) for s in steps]
    assert words == [
        "Open airouter.in", "Click “Settings”", "Click “Credits”",
        "(Not recorded: what you typed in Password)", "Read this page: Credits",
    ]  # the repeat counted once, the other site's click dropped
    assert show_steps.needed_operations(steps) == ["browser.click"]
    told = show_steps.instructions([s for s in steps if s["do"] != "skipped"])
    assert '1. browser.open {"url": "https://www.airouter.in/"}' in told
    assert 'browser.click {"selector": "role=tab[name=\\"Credits\\"]"}' in told
    assert told.rstrip().endswith("so the person can show you again.")


def test_pages_marked_on_the_way_stay_in_their_place_among_the_clicks():
    """Click, read, click, read: each page marked to read keeps its place in the route, so a page
    in the middle is never lost, and the last page is not read twice."""
    show_steps.RECORDING["c"] = {"steps": [], "visited": [], "marks": [], "started": 0}
    try:
        recording = show_steps.RECORDING["c"]
        recording["steps"].append({"do": "click", "selector": 'role=link[name="Usage"]', "label": "Usage", "url": "https://airouter.in/", "at": 1})
        show_steps.mark("c", {"url": "https://airouter.in/usage", "title": "Usage"})
        show_steps.mark("c", {"url": "https://airouter.in/usage", "title": "Usage"})  # pressed twice
        recording["steps"].append({"do": "click", "selector": 'role=link[name="Credits"]', "label": "Credits", "url": "https://airouter.in/usage", "at": 9e15})
        recording["marks"].append({"do": "read", "url": "https://airouter.in/credits", "label": "Credits", "at": 9.1e15})
        state = show_steps.state("c")
        assert state["count"] == 2 and state["reads"] == 2
        assert state["recent"] == ["Read this page: Usage", "Click “Credits”", "Read this page: Credits"]
        steps = show_steps.route(recording, "https://airouter.in/", {"url": "https://airouter.in/credits", "title": "Credits"})
        assert [show_steps.plain(s) for s in steps] == [
            "Open airouter.in", "Click “Usage”", "Read this page: Usage",
            "Click “Credits”", "Read this page: Credits",
        ]
    finally:
        show_steps.RECORDING.pop("c", None)


def test_mavo_walks_the_shown_route_itself_and_keeps_every_page_read():
    """The route is walked in code, each step an ordinary browser action under the rules: every
    marked page's text is kept for the agent, and a broken step stops the walk and says where."""
    import asyncio
    from types import SimpleNamespace

    steps = [
        {"do": "open", "url": "https://airouter.in/"},
        {"do": "read", "url": "https://airouter.in/", "label": "Home"},
        {"do": "click", "selector": 'role=link[name="Credits"]', "label": "Credits"},
        {"do": "read", "url": "https://airouter.in/credits", "label": "Credits"},
    ]

    class Actions:
        def __init__(self, fail_at=None):
            self.done, self.fail_at = [], fail_at

        def propose(self, draft, crew_id, generation):
            self.done.append(draft.operation)
            return {"id": str(len(self.done))}

        async def maybe_execute(self, action_id):
            if self.fail_at == int(action_id):
                return {"status": "failed", "error": "No such element"}
            n = int(action_id)
            return {"status": "completed", "result": {"url": f"https://airouter.in/{n}", "title": f"Page {n}", "view": f"Balance {n}"}}

    crew = SimpleNamespace(id="c", runtime_generation=1)
    actions = Actions()
    walked = asyncio.run(show_steps.replay(actions, crew, steps))
    assert actions.done == ["browser.open", "browser.read", "browser.click", "browser.read"]
    assert walked["failed_at"] is None and [p["text"] for p in walked["pages"]] == ["Balance 2", "Balance 4"]
    told = show_steps.replayed(walked, steps)
    assert "2 of 2 page(s)" in told and "Report from ALL of these pages" in told and "Balance 4" in told

    broken = asyncio.run(show_steps.replay(Actions(fail_at=3), crew, steps))
    assert broken["failed_at"] == 3 and broken["step"] == "Click “Credits”" and len(broken["pages"]) == 1
    told = show_steps.replayed(broken, steps)
    assert "THE SHOWN WAY BROKE at step 3" in told and "Balance 2" in told


def test_saving_the_steps_allows_only_those_clicks_on_that_site_for_its_browsing_member(client, auth, monkeypatch):
    from mavo import action_rules
    from mavo.database import CrewAgent, CrewInstance

    factory = client.app.state.crew_runtime.factory
    with factory() as session:
        session.add(CrewInstance(
            id="mon", name="Credit Monitor", template_id="operator", responsibilities="Check my AIRouter credits.",
            provider="ollama", model="m", status="active", is_running=True, trigger_type="interval",
            permissions=["model:invoke", "action:browser.open", "action:browser.read"],
            configuration_plan={"composition": {"agents": [{"key": "reader", "capabilities": ["action:browser.open"], "actions": ["browser.open"]}]}},
        ))
        session.add(CrewAgent(crew_id="mon", key="reader", name="Credit Sentinel", role="reads",
                              definition={"capabilities": ["action:browser.open", "action:browser.read"], "actions": ["browser.open", "browser.read"]}))
        session.add(CrewAgent(crew_id="mon", key="outcome", name="Outcome Steward", role="checks", definition={"capabilities": [], "actions": []}))
        session.commit()
    steps = [
        {"do": "open", "url": "https://www.airouter.in/"},
        {"do": "click", "selector": 'role=tab[name="Credits"]', "label": "Credits", "url": "https://www.airouter.in/settings"},
        {"do": "read", "url": "https://www.airouter.in/settings/credits", "label": "Credits"},
    ]
    monkeypatch.setattr(action_rules, "SHOWN", {"mon": steps})
    saved = client.post("/api/v1/crew/mon/drive/steps", headers=auth, json={"save": True}).json()
    assert saved["saved"] and saved["steps"][1] == "Click “Credits”"
    assert client.get("/api/v1/crew/mon/shown-steps", headers=auth).json()["steps"][0] == "Open airouter.in"
    rules = client.get("/api/v1/action-policies", headers=auth, params={"crew_id": "mon"}).json()["actions"]
    click = next(a["rule"] for a in rules if a["operation"] == "browser.click")
    assert click["enabled"] and click["mode"] == "restricted" and click["domains"] == ["www.airouter.in"]
    with factory() as session:
        crew = session.get(CrewInstance, "mon")
        assert "action:browser.click" in crew.permissions
        reader = session.query(CrewAgent).filter_by(crew_id="mon", key="reader").one()
        assert "action:browser.click" in reader.definition["capabilities"]
        assert "action:browser.click" in crew.configuration_plan["composition"]["agents"][0]["capabilities"]
        steward = session.query(CrewAgent).filter_by(crew_id="mon", key="outcome").one()
        assert steward.definition["capabilities"] == []  # it does not browse: nothing added
        assert show_steps.recall(session, crew)[-1]["do"] == "read"
    # Nothing left to save twice; Don't save keeps nothing.
    assert client.post("/api/v1/crew/mon/drive/steps", headers=auth, json={"save": True}).status_code == 404
    assert client.delete("/api/v1/crew/mon/shown-steps", headers=auth).status_code == 204
    assert client.get("/api/v1/crew/mon/shown-steps", headers=auth).json()["steps"] == []


def test_recording_needs_the_drive_window_open(client, auth, monkeypatch):
    from mavo import action_rules

    monkeypatch.setattr(action_rules, "DRIVING", {"crew_id": "c1", "name": "x", "started": time.monotonic()})
    refused = client.post("/api/v1/crew/c1/drive/record", headers=auth, json={"on": True})
    assert refused.status_code == 409 and "Let me drive" in refused.text
    assert client.post("/api/v1/crew/other/drive/record", headers=auth, json={"on": True}).status_code == 404


def test_recording_in_the_agents_own_browser_keeps_going_across_page_loads():
    """Let me drive opens the agent's own browser when it is free: the listener goes on each page
    and again after each load, so a click on the next page is recorded too."""
    playwright = pytest.importorskip("playwright.async_api")
    from types import SimpleNamespace

    first = '<a href="https://portal.example.com/settings">Settings</a>'
    second = '<button role="tab">Credits</button>'

    async def run():
        async with playwright.async_playwright() as p:
            browser = None
            for channel in ("msedge", "chrome", None):
                try:
                    browser = await p.chromium.launch(channel=channel) if channel else await p.chromium.launch()
                    break
                except Exception:  # noqa: BLE001
                    continue
            if browser is None:
                pytest.skip("no browser installed")
            context = await browser.new_context()

            async def serve(route):
                body = second if route.request.url.endswith("/settings") else first
                await route.fulfill(body=body, content_type="text/html")

            await context.route("https://portal.example.com/**", serve)
            page = await context.new_page()
            await page.goto("https://portal.example.com/")
            desktop = SimpleNamespace(context=context, user_window_port=None, user_window_open=lambda: False)
            show_steps.start("crew", desktop)
            await asyncio.sleep(1.2)
            await page.click("text=Settings")
            await page.wait_for_url("**/settings")
            await asyncio.sleep(1.2)
            await page.click("text=Credits")
            await asyncio.sleep(0.8)
            counted = show_steps.state("crew")["count"]
            recording = await show_steps.finish("crew", desktop)
            await browser.close()
            return counted, recording

    counted, recording = asyncio.run(run())
    labels = [s.get("label") for s in recording["steps"] if s.get("do") == "click"]
    assert "Settings" in labels and "Credits" in labels
    assert counted >= 1 and show_steps.state("crew") is None


def test_an_agent_paused_by_a_drive_a_restart_cut_short_is_on_again(client):
    from datetime import timedelta

    from mavo.action_rules import resume_drives
    from mavo.database import CrewInstance, utcnow

    factory = client.app.state.crew_runtime.factory
    when = utcnow() + timedelta(hours=1)
    with factory() as session:
        session.add(CrewInstance(
            id="mon2", name="Monitor", template_id="operator", responsibilities="x", provider="ollama",
            model="m", status="active", is_running=False, runtime_state="stopped", trigger_type="interval",
            permissions=[], configuration_plan={"user_paused": True, "paused_for_drive": {"next_run_at": when.isoformat()}},
        ))
        session.commit()
        assert resume_drives(session) == 1
        crew = session.get(CrewInstance, "mon2")
        assert crew.is_running and "paused_for_drive" not in crew.configuration_plan
        assert abs((crew.next_run_at.replace(tzinfo=None) - when.replace(tzinfo=None)).total_seconds()) < 1


def test_an_agent_gets_the_text_of_the_saved_file_its_task_is_about(tmp_path, monkeypatch):
    """Asked to use "my saved hackathon brief", a helper saw only file names and looked for the
    PDF on the computer twenty times. The file's text now comes with the task, and files.read
    by its name gives the text too."""
    import mavo.knowledge_files as kf
    from mavo.local_files import read_file

    monkeypatch.setattr(kf, "ACTIVE", tmp_path)
    brief = kf.add(tmp_path, "hackathon-brief.txt", b"Kickoff: Friday 11 December 2026, 10 AM at T-Hub.")
    kf.describe(tmp_path, brief["id"], "Campus hackathon participant brief")
    kf.add(tmp_path, "photo.png", b"\x89PNG not text")
    block = kf.files_block(tmp_path, "From my saved hackathon brief, which dates must I not miss?")
    assert "TEXT OF THE SAVED FILE hackathon-brief.txt" in block and "Friday 11 December" in block
    assert "TEXT OF THE SAVED FILE photo.png" not in block
    assert "TEXT OF" not in kf.files_block(tmp_path, "Summarise my inbox")  # not about a file
    assert "TEXT OF THE SAVED FILE hackathon-brief.txt" in kf.files_block(tmp_path, "read the pdf I saved")
    rule = {"enabled": True, "mode": "restricted", "folders": [str(tmp_path / "work")]}
    (tmp_path / "work").mkdir()
    got = read_file({"path": "C:/Users/x/Documents/hackathon-brief.txt", "max_chars": 100}, rule)
    assert got["path"] == "saved file: hackathon-brief.txt" and "T-Hub" in got["text"]


def test_a_note_allowed_with_no_folder_of_its_own_goes_to_the_workplace(tmp_path):
    """Save the hackathon dates as a note: notes.write was on, with no folder, and failed with
    "Choose the folders this may use first"."""
    from types import SimpleNamespace

    from mavo.desktop_actions import DesktopActions

    me = SimpleNamespace(check=lambda: None, active_tasks=set(), projects=SimpleNamespace(default_root=tmp_path))
    action = SimpleNamespace(operation="notes.write", crew_id=None,
                             arguments={"path": "Hackathon dates.md", "text": "Fri 11 Dec, 10 AM: kickoff", "mode": "create"})
    rule = {"enabled": True, "mode": "unrestricted", "folders": []}
    asyncio.run(DesktopActions.perform(me, action, rule))
    assert (tmp_path / "Hackathon dates.md").read_text(encoding="utf-8").startswith("Fri 11 Dec")
