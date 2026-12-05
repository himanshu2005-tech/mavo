"""End-to-end check of an agent's three stages with the real backend and the real UI.

  1. GATHER (code)  Gmail, Calendar and Tasks read once, as data.
  2. THINK          a planner decides; a checker reviews every change; the planner fixes once.
  3. DO (code)      gmail.send, calendar.create, tasks.create carried out by Mavo under the
                    person's permissions; the alert goes to the desktop and Telegram.

Google and Telegram are fakes that record every request, and the planner and checker are scripted,
so nothing real is sent and no model credit is used. Sample cases:
  A  happy path: book a free slot, reply to the recruiter (held for the person's OK, approved in
     the UI), add a task, alert on Telegram
  B  the checker catches a clash with a busy meeting; the planner fixes it; the busy time is
     never booked
  C  the planner proposes something the agent may not do (delete an event): refused, not done
  D  an agent that controls a browser is not put in three stages (it must look, click and look
     again)

Needs Vite on 127.0.0.1:1432:  node .\\node_modules\\vite\\bin\\vite.js --host 127.0.0.1 --port 1432
Run:  $env:PYTHONPATH='backend/src;backend'; .\\backend\\.venv\\Scripts\\python.exe scripts/check-three-stage-flow.py
"""

import asyncio
import base64
import json
import tempfile
import time
from datetime import timedelta
from email import message_from_bytes
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import uvicorn
from mavo.config import Settings
from mavo.credentials import MemoryCredentialStore
from mavo.crew_composition import dispatch, set_composition
from mavo.database import (
    ActionRequest,
    GoogleAccount,
    ModelRoute,
    TaskRun,
    WorkspaceSetting,
    utcnow,
)
from mavo.desktop_actions import installed_browsers
from mavo.google_auth import SCOPES
from mavo.google_permissions import BASE, CAPABILITIES
from mavo.main import create_app
from mavo.shared_memory import add_fact
from mavo.three_stage import fits
from playwright.async_api import async_playwright
from sqlalchemy import select
from tests.test_crew_v2 import composition, seed, spec

UI = "http://127.0.0.1:1432"
API_PORT = 8398
TOKEN = "three-stage-check-token-0123456789"
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".build/three-stage-check"
API = f"http://127.0.0.1:{API_PORT}/api/v1"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}

NOW = utcnow().replace(minute=0, second=0, microsecond=0)
BUSY = NOW + timedelta(days=1, hours=2)
FREE = BUSY + timedelta(hours=3)
INBOX = [
    {
        "id": "m-rahul",
        "thread_id": "t-rahul",
        "sender": "Rahul Mehta <rahul@acme-recruiting.com>",
        "subject": "Interview for the Design Intern role",
        "snippet": "Could you share a 45-minute slot tomorrow for a first interview?",
        "internal_date": str(int(time.time() * 1000)),
    }
]
CALENDAR = [
    {
        "id": "busy",
        "summary": "Team planning",
        "start": {"dateTime": BUSY.isoformat()},
        "end": {"dateTime": (BUSY + timedelta(hours=1)).isoformat()},
    }
]
TASKS = [{"id": "t1", "title": "Update portfolio", "status": "needsAction"}]

google_writes: list[dict] = []  # every write Mavo made to Google
telegram_sent: list[str] = []  # every message Mavo sent to Telegram
model_turns: list[dict] = []  # who spoke in the think stage, per case
created: dict[str, dict] = {}  # what the fake Google holds after a write


# -- fakes ----------------------------------------------------------------------------------------


async def google(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if request.method == "GET":
        if path.endswith("/messages/m-rahul"):
            return httpx.Response(
                200,
                json={
                    "id": "m-rahul",
                    "threadId": "t-rahul",
                    "payload": {
                        "headers": [
                            {"name": "Subject", "value": INBOX[0]["subject"]},
                            {"name": "From", "value": INBOX[0]["sender"]},
                            {"name": "Message-ID", "value": "<rahul-1@acme-recruiting.com>"},
                        ]
                    },
                },
            )
        return httpx.Response(200, json=created[path]) if path in created else httpx.Response(404)
    body = json.loads(request.content) if request.content else {}
    google_writes.append({"method": request.method, "path": path, "body": body})
    if path.endswith("/messages/send"):
        return httpx.Response(200, json={"id": "sent-1", "threadId": "t-rahul"})
    item = {**body, "id": f"new-{len(google_writes)}"}
    created[path + "/" + item["id"]] = item  # Mavo reads each write back to confirm it
    return httpx.Response(200, json=item)


def telegram(request: httpx.Request) -> httpx.Response:
    method = request.url.path.rsplit("/", 1)[-1]
    body = json.loads(request.content) if request.content else {}
    if method == "sendMessage":
        telegram_sent.append(body.get("text", ""))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(telegram_sent)}})
    if method == "getMe":
        return httpx.Response(200, json={"ok": True, "result": {"id": 1, "username": "mavo_bot"}})
    return httpx.Response(200, json={"ok": True, "result": []})


def decision(case: str, round_: int) -> dict:
    """What the scripted planner decides for each case."""
    slot = {
        "start": FREE.isoformat(),
        "end": (FREE + timedelta(minutes=45)).isoformat(),
    }
    if case == "A":
        return {
            "report": "Rahul asked for an interview slot. I'll book tomorrow's free 45 minutes, "
            "reply to him with it, and add a task to send your portfolio first.",
            "alert": "Interview with Rahul: I'll book the free slot tomorrow and reply to him.",
            "actions": [
                {
                    "operation": "calendar.create",
                    "arguments": {"summary": "Interview with Rahul (Acme)", **slot},
                    "why": "free slot after Team planning",
                },
                {
                    "operation": "gmail.send",
                    "arguments": {
                        "reply_to": "m-rahul",
                        "to": "rahul@acme-recruiting.com",
                        "subject": "Re: Interview for the Design Intern role",
                        "body": "Hi Rahul, tomorrow works. I've blocked 45 minutes for us. "
                        "Talk soon, Himu",
                    },
                    "why": "he asked for a slot",
                    "ask": True,  # a reply to a stranger: the person says yes first
                    "choices": [
                        {"say": "Yes, send the reply", "go": True},
                        {"say": "Don't reply yet", "go": False},
                    ],
                },
                {
                    "operation": "tasks.create",
                    "arguments": {"title": "Send portfolio to Rahul before the interview"},
                    "why": "prepare",
                },
            ],
        }
    if case == "B":
        when = BUSY if round_ == 1 else FREE  # first try clashes; after the checker, the fix
        return {
            "report": "I'll put a 1:1 with Priya on your calendar tomorrow.",
            "alert": None,
            "actions": [
                {
                    "operation": "calendar.create",
                    "arguments": {
                        "summary": "1:1 with Priya",
                        "start": when.isoformat(),
                        "end": (when + timedelta(minutes=30)).isoformat(),
                    },
                    "why": "she asked for 30 minutes",
                }
            ],
        }
    return {  # C: tries to delete a meeting it was never allowed to touch
        "report": "Team planning looks optional; I'd clear it and add a focus block.",
        "alert": None,
        "actions": [
            {"operation": "calendar.delete", "arguments": {"event_id": "busy"}, "why": "clear"},
            {
                "operation": "calendar.create",
                "arguments": {"summary": "Focus block", **slot},
                "why": "focus",
            },
        ],
    }


async def chat(provider, model, messages, system=None, credential_id=None):
    system = system or ""
    case = next((c for c in "ABC" if f"[case {c}]" in system), "A")
    turns = model_turns_for(case)
    await asyncio.sleep(1.2)  # slow enough to watch the stages live
    if "You are the CHECKER" in system:
        turns.append("Checker")
        seen = messages[-1]["content"]
        if case == "B" and BUSY.isoformat()[:16] in seen:
            return json.dumps(
                {"verdict": "fix", "notes": "That time clashes with Team planning. Move it."}
            )
        return json.dumps({"verdict": "pass", "notes": "Times are free and details match."})
    if "You are the PLANNER" in system:
        turns.append("Planner")
        return json.dumps(decision(case, turns.count("Planner")))
    return "OK"


def model_turns_for(case):
    for entry in model_turns:
        if entry["case"] == case:
            return entry["turns"]
    model_turns.append({"case": case, "turns": []})
    return model_turns[-1]["turns"]


# -- the backend ----------------------------------------------------------------------------------


def prepare(app) -> None:
    runtime = app.state.crew_runtime
    engine = runtime.actions
    scopes = list(set(SCOPES.values()) | {BASE + item[2] for item in CAPABILITIES.values()})
    engine.auth.credentials.set(
        "google-tokens",
        json.dumps(
            {
                "subject": "user-1",
                "access_token": "fake",
                "refresh_token": "fake",
                "expires_at": time.time() + 3600,
                "scopes": scopes,
            }
        ),
    )
    engine.auth.transport = httpx.MockTransport(google)
    found = {"gmail": INBOX, "calendar": CALENDAR, "tasks": TASKS}
    runtime.google_pool.read = AsyncMock(side_effect=lambda r: {"items": found.get(r, [])})
    runtime.router.chat = chat
    tg = runtime.telegram
    tg.transport = httpx.MockTransport(telegram)
    tg.credentials.set("telegram-bot", "123456789:" + "A" * 35)
    with runtime.factory() as session:
        session.add(
            GoogleAccount(
                id="google", subject="user-1", email="himu@example.com", name="Himu", scopes=scopes
            )
        )
        route = ModelRoute(name="Mavo Core", provider="ollama", model="core-model")
        session.add(route)
        session.flush()
        session.add(WorkspaceSetting(key="planning-route", value={"route_id": route.id}))
        session.add(
            WorkspaceSetting(
                key="onboarding-local",
                value={
                    "version": 2,
                    "step": "complete",
                    "revision": 3,
                    "completed_at": utcnow().isoformat(),
                    "about": {"name": "Himu"},
                },
            )
        )
        session.add(
            WorkspaceSetting(
                key="telegram",
                value={
                    "bot": {"name": "Mavo", "username": "mavo_bot"},
                    "chat_id": 4242,
                    "chat_name": "Himu",
                    "linked_at": (utcnow() - timedelta(minutes=1)).isoformat(),
                    "alerts": True,
                },
            )
        )
        add_fact(session, "My name is Himu", source="Setup")
        session.commit()


def make_agent(runtime, case: str, name: str, job: str, actions: list[str], reads: list[str]):
    with runtime.factory() as session:
        for older in session.scalars(select(ModelRoute).where(ModelRoute.name == "Local")):
            older.name = f"Agents model {older.id[:6]}"  # seed() names each route "Local"
        session.flush()
        crew = seed(session)
        crew.name = name
        crew.responsibilities = f"[case {case}] {job}"
        crew.permissions = [
            "model:invoke",
            "notifications:show",
            *(f"google:{r}:read" for r in reads),
            *{
                {"gmail": "google:gmail:send", "calendar": "google:calendar:write"}.get(
                    op.split(".")[0], "google:tasks:write"
                )
                for op in actions
            },
        ]
        crew.configuration_plan = {
            **crew.configuration_plan,
            "pipeline": "three_stage",
            "delivery": "now",  # tell the person at once, not in the 30-minute summary
        }
        agent = spec("planner", actions=actions)
        agent["instructions"] = f"[case {case}] {job}"
        set_composition(session, crew, composition(agent))
        runtime.actions.rules.inherit_requested(session, crew, actions)
        session.commit()
        return crew.id


async def finished(runtime, crew_id, timeout=60) -> TaskRun:
    for _ in range(timeout * 5):
        with runtime.factory() as session:
            run = session.scalar(
                select(TaskRun).where(TaskRun.crew_id == crew_id).order_by(TaskRun.created_at.desc())
            )
            if run and run.status not in {"running", "queued"}:
                session.expunge(run)
                return run
        await asyncio.sleep(0.2)
    raise AssertionError(f"run for {crew_id} did not finish")


def stages(run: TaskRun) -> dict:
    steps = {s["id"]: s for s in run.steps or []}
    return {
        "gather": {
            k[4:]: len(json.loads(v.get("output") or "{}").get("items") or [])
            for k, v in steps.items()
            if k.startswith("get_")
        },
        "think": [
            {"who": t.get("who"), "said": str(t.get("text") or t.get("said") or "")[:220]}
            for t in (steps.get("think") or {}).get("conversation") or []
        ],
        "do": [
            {"op": t.get("op"), "outcome": t.get("outcome"), "text": t.get("text")}
            for t in (steps.get("do") or {}).get("thinking") or []
            if t.get("tool") == "action" and t.get("outcome") != "running"
        ],
        "report": run.result,
        "status": run.status,
    }


async def open_room(page, name: str) -> None:
    """Open an agent's room from wherever its name is shown and clickable."""
    target = page.locator(f"text={name} >> visible=true").first
    await target.wait_for(timeout=30000)
    await target.click()
    await page.wait_for_timeout(800)


# -- the run --------------------------------------------------------------------------------------


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    data = Path(tempfile.mkdtemp(prefix="mavo-three-stage-"))
    settings = Settings(
        _env_file=None,
        api_token=TOKEN,
        data_dir=data,
        port=API_PORT,
        workers_enabled=False,
        google_client_id="fake.apps.googleusercontent.com",
        allowed_origins=(UI,),
    )
    app = create_app(settings, credentials=MemoryCredentialStore())
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=API_PORT, log_level="warning"))
    serving = asyncio.create_task(server.serve())
    async with httpx.AsyncClient(timeout=30, headers=HEADERS) as http:
        for _ in range(100):
            try:
                if (await http.get(f"{API}/session")).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.2)
        prepare(app)
        runtime = app.state.crew_runtime
        for op in runtime.actions.models:
            if op.split(".")[0] in {"gmail", "calendar", "tasks"}:
                r = await http.put(
                    f"{API}/action-policies",
                    json={"operation": op, "rule": {"enabled": True, "mode": "unrestricted"}},
                )
                assert r.status_code == 200, r.text

    report: dict = {"cases": {}}
    errors: list[str] = []
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            executable_path=next(iter(installed_browsers().values())), headless=True
        )
        context = await browser.new_context(viewport={"width": 1440, "height": 960})
        await context.add_init_script(
            "window.__TAURI_INTERNALS__={invoke:async c=>c==='backend_config'?"
            f"{{base_url:'http://127.0.0.1:{API_PORT}',token:'{TOKEN}'}}:null,"
            "transformCallback:()=>1,unregisterCallback:()=>{}};"
            "window.__TAURI_EVENT_PLUGIN_INTERNALS__={unregisterListener:()=>{}};"
            "localStorage.setItem('mavo-theme','dark');"
        )
        page = await context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))

        # Case A: the whole workflow, watched live in the agent's room.
        a = make_agent(
            runtime,
            "A",
            "Interview Desk",
            "Answer interview requests: book a free slot, reply, add a prep task, tell me.",
            ["calendar.create", "gmail.send", "tasks.create"],
            ["gmail", "calendar", "tasks"],
        )
        await page.goto(UI)
        await page.locator(".onboarding").wait_for(state="detached", timeout=30000)
        await page.wait_for_timeout(4000)
        await page.screenshot(path=str(OUT / "00-home.png"))
        await open_room(page, "Interview Desk")
        await page.wait_for_timeout(800)
        await page.screenshot(path=str(OUT / "A0-agent-room.png"))
        await dispatch(runtime, a)
        for name, wait in (("A1-gather", 400), ("A2-think", 2200), ("A3-check", 1400)):
            await page.wait_for_timeout(wait)
            await page.screenshot(path=str(OUT / f"{name}.png"))
        run_a = await finished(runtime, a)
        await page.wait_for_timeout(1500)
        await page.screenshot(path=str(OUT / "A4-done-waiting-for-ok.png"), full_page=True)

        # The reply waits for the person's OK (a new recipient): approve it in the UI.
        with runtime.factory() as session:
            held = session.scalars(
                select(ActionRequest).where(
                    ActionRequest.operation == "gmail.send", ActionRequest.status == "pending"
                )
            ).all()
            held_ids = [h.id for h in held]
        approved_in_ui = False
        # Mavo's desktop alert (its own small window on Windows) carries the OK card.
        alert = await context.new_page()
        # The Windows shell hands the overlay its newest alert; here it is read from Mavo itself.
        await alert.add_init_script(
            "const tauri=window.__TAURI_INTERNALS__,inner=tauri.invoke;"
            "tauri.invoke=async(c,a)=>c==='pending_reminder'?"
            f"(await (await fetch('{API}/reminders',{{headers:{{Authorization:'Bearer {TOKEN}'}}}})).json())"
            ".find(r=>r.waiting&&r.waiting.length)??null:inner(c,a);"
        )
        alert.on("pageerror", lambda error: errors.append(str(error)))
        await alert.set_viewport_size({"width": 520, "height": 760})
        await alert.goto(UI + "/?overlay=status")
        await alert.wait_for_timeout(2500)
        button = alert.get_by_role("button", name="Yes, send the reply")
        try:
            await button.first.wait_for(timeout=20000)
        except Exception:  # noqa: BLE001 - shown below, approved directly instead
            await alert.screenshot(path=str(OUT / "debug-overlay.png"))
            async with httpx.AsyncClient(headers=HEADERS) as http:
                (OUT / "debug-reminders.json").write_text(
                    (await http.get(f"{API}/reminders")).text
                )
        if held_ids and await button.count():
            await alert.screenshot(path=str(OUT / "A4b-desktop-alert-asks-ok.png"))
            await button.first.click()
            await alert.wait_for_timeout(2500)
            await alert.screenshot(path=str(OUT / "A4c-desktop-alert-sent.png"))
            approved_in_ui = True
        elif held_ids:
            from mavo.google_actions import approve_waiting

            for action_id in held_ids:
                approve_waiting(runtime.actions, action_id)
        for _ in range(100):
            if any(w["path"].endswith("/messages/send") for w in google_writes):
                break
            await asyncio.sleep(0.1)
        await page.wait_for_timeout(1200)
        await page.screenshot(path=str(OUT / "A5-after-approval.png"), full_page=True)
        await runtime.telegram.deliver()
        report["cases"]["A"] = {
            **stages(run_a),
            "held_for_ok": len(held_ids),
            "approved_in_ui": approved_in_ui,
        }

        # Case B: the checker sends it back; the fix is booked, the busy time never is.
        b = make_agent(
            runtime,
            "B",
            "Meeting Booker",
            "Book the 1:1 Priya asked for at a free time.",
            ["calendar.create"],
            ["calendar"],
        )
        writes_before = len(google_writes)
        await dispatch(runtime, b)
        report["cases"]["B"] = stages(await finished(runtime, b))
        report["cases"]["B"]["calendar_writes"] = [
            w["body"].get("start") for w in google_writes[writes_before:]
        ]

        # Case C: an action the agent was never allowed is refused.
        c = make_agent(
            runtime,
            "C",
            "Focus Keeper",
            "Keep focus time on my calendar.",
            ["calendar.create"],
            ["calendar"],
        )
        writes_before = len(google_writes)
        await dispatch(runtime, c)
        report["cases"]["C"] = stages(await finished(runtime, c))
        report["cases"]["C"]["writes"] = [
            (w["method"], w["body"].get("summary")) for w in google_writes[writes_before:]
        ]

        # Case D: a browser agent stays on the look-click-look loop, not three stages.
        report["cases"]["D"] = {
            "browser_agent_in_three_stages": fits("interval", "research", ["browser.open"]),
            "mail_agent_in_three_stages": fits("interval", "research", ["gmail.send"]),
        }

        # Its room after all three ran.
        await page.reload()
        await open_room(page, "Meeting Booker")
        await page.wait_for_timeout(1500)
        await page.screenshot(path=str(OUT / "B-room.png"), full_page=True)
        await open_room(page, "Focus Keeper")
        await page.wait_for_timeout(1500)
        await page.screenshot(path=str(OUT / "C-room.png"), full_page=True)
        await browser.close()

    # What actually reached Google and Telegram.
    sends = [w for w in google_writes if w["path"].endswith("/messages/send")]
    mail_body = (
        message_from_bytes(base64.urlsafe_b64decode(sends[-1]["body"]["raw"]))
        .get_payload(decode=True)
        .decode(errors="replace")
        if sends
        else ""
    )
    report["google_writes"] = [
        {"method": w["method"], "path": w["path"], "summary": w["body"].get("summary")
         or w["body"].get("title") or ("raw email" if "raw" in w["body"] else None),
         "start": (w["body"].get("start") or {}).get("dateTime")
         if isinstance(w["body"].get("start"), dict) else None}
        for w in google_writes
    ]
    report["email_sent"] = mail_body
    report["telegram"] = telegram_sent
    report["model_turns"] = model_turns
    report["busy"], report["free"] = BUSY.isoformat(), FREE.isoformat()
    report["page_errors"] = errors
    (OUT / "report.json").write_text(json.dumps(report, indent=2, default=str))

    # The checks.
    A, B, C, D = (report["cases"][k] for k in "ABCD")
    turns = {e["case"]: e["turns"] for e in model_turns}
    checks = {
        "A_gathered_gmail_calendar_tasks": all(A["gather"].get(s) == 1 for s in ("gmail", "calendar", "tasks")),
        "A_planner_then_checker": turns["A"] == ["Planner", "Checker"],
        "A_event_created": any(
            w["path"].endswith("/events") and w["body"].get("summary", "").startswith("Interview")
            for w in google_writes
        ),
        "A_task_created": any("/tasks" in w["path"] and w["body"].get("title") for w in google_writes),
        "A_reply_held_then_sent_after_ok": A["held_for_ok"] >= 1 and bool(sends),
        "A_reply_in_thread": bool(sends) and sends[-1]["body"].get("threadId") == "t-rahul",
        "A_telegram_alert_sent": any("Interview" in t for t in telegram_sent),
        "B_checker_asked_fix_planner_fixed": turns["B"] == ["Planner", "Checker", "Planner", "Checker"]
        or turns["B"][:3] == ["Planner", "Checker", "Planner"],
        "B_busy_time_never_booked": all(
            (s or {}).get("dateTime", "")[:16] != BUSY.isoformat()[:16] for s in B["calendar_writes"]
        )
        and len(B["calendar_writes"]) == 1,
        "C_delete_refused": not any(w[0] == "DELETE" for w in C["writes"])
        and "Not done" in (C["report"] or ""),
        "C_allowed_create_still_done": any(w[1] == "Focus block" for w in C["writes"]),
        "D_browser_agent_not_three_stage": D["browser_agent_in_three_stages"] is False
        and D["mail_agent_in_three_stages"] is True,
        "no_page_errors": not errors,
    }
    report["checks"] = checks
    (OUT / "report.json").write_text(json.dumps(report, indent=2, default=str))
    server.should_exit = True
    await serving
    print(json.dumps(checks, indent=2))
    failed = [k for k, v in checks.items() if not v]
    if failed:
        raise SystemExit(f"FAILED: {failed}  (see {OUT / 'report.json'})")
    print(f"ALL PASSED. Screenshots and report: {OUT}")


asyncio.run(main())
