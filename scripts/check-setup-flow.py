"""End-to-end check of first-use setup with no account: the real backend and the real UI.

Two models (Mavo Core, and agents), a few questions, then the workspace, and a chat message
answered by the Mavo Core model. Uses a temporary workspace, an in-memory key store and a
fake local model server, so no real account, key or model credit is touched.

Needs Vite on 127.0.0.1:1432:  node .\\node_modules\\vite\\bin\\vite.js --host 127.0.0.1 --port 1432
Run:  $env:PYTHONPATH='backend/src'; .\\backend\\.venv\\Scripts\\python.exe scripts/check-setup-flow.py
"""

import asyncio
import json
import tempfile
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import uvicorn
from mavo.config import Settings
from mavo.credentials import MemoryCredentialStore
from mavo.desktop_actions import installed_browsers
from mavo.main import create_app
from playwright.async_api import async_playwright

UI = "http://127.0.0.1:1432"
API_PORT, MODEL_PORT = 8399, 11599
TOKEN = "setup-flow-check-token-0123456789"
ROOT = Path(__file__).resolve().parents[1]
CORE_REPLY = "Hello Himu, Mavo Core here."
asked: list[str] = []  # the models the fake server was asked to answer with
deleted: list[str] = []  # models Start over removed


class FakeModels(BaseHTTPRequestHandler):
    """Answers like a local Ollama: a model list, and chat replies."""

    def log_message(self, *_):
        return None

    def send(self, body: dict):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        names = ("core-model", "agent-model")
        self.send({"models": [{"name": n, "model": n, "size": 1} for n in names]})

    def do_DELETE(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        deleted.append(body["model"])
        self.send({})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        asked.append(body["model"])
        system = " ".join(
            m["content"] for m in body["messages"] if m["role"] == "system"
        )
        # A planning turn gets a decision; a route test gets any short answer.
        content = json.dumps({"reply": CORE_REPLY}) if len(system) > 200 else "OK"
        self.send({"message": {"role": "assistant", "content": content}, "done": True})


def start_backend(data_dir: Path):
    settings = Settings(
        _env_file=None,
        api_token=TOKEN,
        data_dir=data_dir,
        port=API_PORT,
        ollama_url=f"http://127.0.0.1:{MODEL_PORT}",
        workers_enabled=False,
        google_client_id=None,
        google_client_secret=None,
        allowed_origins=(UI,),
    )
    app = create_app(settings, credentials=MemoryCredentialStore())
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=API_PORT, log_level="warning")
    )
    threading.Thread(target=server.run, daemon=True).start()
    return server


async def main():
    models = ThreadingHTTPServer(("127.0.0.1", MODEL_PORT), FakeModels)
    threading.Thread(target=models.serve_forever, daemon=True).start()
    data = Path(tempfile.mkdtemp(prefix="mavo-setup-check-"))
    server = start_backend(data)
    api = f"http://127.0.0.1:{API_PORT}/api/v1"
    headers = {"Authorization": f"Bearer {TOKEN}"}
    async with httpx.AsyncClient(timeout=30) as http:
        for _ in range(100):
            try:
                if (
                    await http.get(f"{api}/session", headers=headers)
                ).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.2)
    output = ROOT / ".build/setup-flow-check"
    output.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            executable_path=next(iter(installed_browsers().values())), headless=True
        )
        context = await browser.new_context(viewport={"width": 1280, "height": 900})
        await context.add_init_script(
            "window.__TAURI_INTERNALS__={invoke:async c=>c==='backend_config'?"
            f"{{base_url:'http://127.0.0.1:{API_PORT}',token:'{TOKEN}'}}:null,"
            "transformCallback:()=>1,unregisterCallback:()=>{}};"
            "window.__TAURI_EVENT_PLUGIN_INTERNALS__={unregisterListener:()=>{}};"
            "localStorage.setItem('mavo-theme','dark');"
        )
        page = await context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("dialog", lambda dialog: asyncio.ensure_future(dialog.accept()))
        await page.goto(UI)

        # 1. No sign-in: setup opens straight at the models.
        await page.get_by_role("heading", name="Choose your models").wait_for(
            timeout=30000
        )
        assert await page.get_by_text("Sign in", exact=False).count() == 0
        assert await page.get_by_role("button", name="Continue").is_disabled()
        await page.screenshot(path=str(output / "1-models.png"))

        async def add_model(role_title: str, model: str):
            section = page.locator(
                ".model-role", has=page.get_by_role("heading", name=role_title)
            )
            await (
                section.get_by_role("button", name="Add")
                .or_(section.get_by_role("button", name="Add a model"))
                .first.click()
            )
            await section.get_by_label("Provider").select_option("ollama")
            await section.locator("form input[role=combobox]").fill(model)
            await section.locator("form").evaluate("f => f.requestSubmit()")
            await section.get_by_text("Works", exact=False).wait_for(timeout=30000)

        # 2. Mavo Core gets one model; agents get another.
        await add_model("Mavo Core", "core-model")
        agents = page.locator(".model-role[data-role=agents]")
        await agents.get_by_label("Same as Mavo Core").uncheck()
        await add_model("Your agents", "agent-model")
        await page.screenshot(path=str(output / "2-models-chosen.png"))
        await page.get_by_role("button", name="Continue").click()

        # 3. Optional connections: Google, GitHub and Mavo News, skippable.
        await page.get_by_role("heading", name="Connect your accounts").wait_for()
        await page.wait_for_timeout(1500)
        stage = page.locator(".ob-stage")
        for card in ("GitHub connection", "Mavo News"):
            await stage.locator(f'section[aria-label="{card}"]').wait_for(timeout=15000)
        assert await stage.get_by_role("button", name="Connect Google").count() == 1
        await stage.locator('section[aria-label="Mavo News"]').scroll_into_view_if_needed()
        await page.screenshot(path=str(output / "3-connect.png"), full_page=True)
        assert await page.get_by_role("button", name="Continue").is_enabled()
        await page.get_by_role("button", name="Continue").click()

        # 4. The questions; Finish needs a name.
        await page.get_by_role("heading", name="A little about you").wait_for()
        assert await page.get_by_role("button", name="Finish").is_disabled()
        await page.get_by_placeholder("Your name, as you sign emails").fill("Himu")
        await page.get_by_placeholder("Your city").fill("Hyderabad")
        await page.screenshot(path=str(output / "4-about.png"))
        await page.get_by_role("button", name="Finish").click()
        await page.locator(".onboarding").wait_for(state="detached", timeout=30000)
        await page.wait_for_timeout(1500)
        await page.screenshot(path=str(output / "5-workspace.png"))
        await page.reload()
        await page.wait_for_timeout(2000)
        assert await page.locator(".onboarding").count() == 0, (
            "setup came back after a reload"
        )
        await browser.close()

    async with httpx.AsyncClient(timeout=120, headers=headers) as http:
        state = (await http.get(f"{api}/onboarding")).json()
        routes = {r["id"]: r["model"] for r in (await http.get(f"{api}/routes")).json()}
        core = (await http.get(f"{api}/orchestration/planner")).json()["route_id"]
        agent = (await http.get(f"{api}/orchestration/agents-model")).json()["route_id"]
        status = (await http.get(f"{api}/core/status")).json()
        asked.clear()
        turn = await http.post(
            f"{api}/core/turn", json={"message": "Hi", "request_id": str(uuid.uuid4())}
        )
        turn_models = list(asked)  # the models that answered the chat
        # Start over: everything revoked and deleted, setup from the first step again.
        over = await http.post(f"{api}/start-over", json={"confirm": "start over"})
        after = (await http.get(f"{api}/onboarding")).json()
        routes_after = (await http.get(f"{api}/routes")).json()
        crew_after = (await http.get(f"{api}/crew")).json()
    assert state["step"] == "complete" and state["about"]["name"] == "Himu", state
    assert routes[core] == "core-model" and routes[agent] == "agent-model", (
        routes,
        core,
        agent,
    )
    assert status["connected"] and status["model"] == "core-model", status
    assert turn.status_code == 200, turn.text
    assert CORE_REPLY in json.dumps(turn.json()), turn.text
    assert turn_models and set(turn_models) == {"core-model"}, (
        turn_models
    )  # the chat used Mavo Core's model
    assert over.status_code == 200 and over.json()["left"] == [], over.text
    assert after["step"] == "providers" and "about" not in after, after
    assert routes_after == [] and crew_after == [], (routes_after, crew_after)
    assert set(deleted) == {"all-minilm", "nomic-embed-text", "mxbai-embed-large"}, (
        deleted
    )
    assert not errors, errors
    server.should_exit = True
    models.shutdown()
    print(
        json.dumps(
            {
                "no_sign_in": "passed",
                "core_and_agent_models": "passed",
                "questions_saved": "passed",
                "setup_complete_survives_reload": "passed",
                "chat_answered_by_core_model": "passed",
                "connect_step_offers_google_github_news": "passed",
                "start_over_resets_everything": "passed",
                "screenshots": str(output),
            }
        )
    )


asyncio.run(main())
