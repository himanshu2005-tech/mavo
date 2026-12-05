"""Let me do it first: while the person drives Mavo's browser, the clicks, choices and typing that
get them to the page become the agent's steps, replayed on every run after.

The agent used to find its own way to the page on every run (which menu, which tab), at a model
call or more each time, and on a site it found hard (a dashboard behind menus) it often never got
there. Shown once, it repeats the same steps.

Recording is the person's choice (a switch on the floating bot), because it attaches a small
listener to the page, which the sign-in window otherwise never does: strict sites (Google) refuse a
sign-in in a remote-controlled browser. So it only listens while recording is on, and it does that
the quiet way: a script added to the page writes each step into the page's own session storage,
and Mavo collects them over the browser's local debug channel. It does not use the debugger hooks
a site can notice (Runtime.enable, bindings).

Never recorded: anything typed into a password, code or email field, or into any field of a form
that has a password in it. The person sees every step, in plain words, before it is saved."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import time
import urllib.request
from urllib.parse import urlsplit

from mavo.database import WorkspaceSetting, utcnow

logger = logging.getLogger(__name__)

STORE = "__mavo_steps"
MAX_STEPS = 25

# Runs in the page. Writes each step to sessionStorage (kept across same-site page loads, so a
# click that opens the next page is not lost); Mavo collects and clears them.
RECORDER = r"""
(() => {
  if (window.__mavoRecorder) { window.__mavoRecorder.on = true; return; }
  const rec = window.__mavoRecorder = { on: true };
  const KEY = "__mavo_steps";
  const quote = s => '"' + String(s).replace(/\\/g, "\\\\").replace(/"/g, '\\"') + '"';
  const clean = s => String(s || "").replace(/\s+/g, " ").trim();
  const push = step => {
    if (!rec.on) return;
    try {
      const list = JSON.parse(sessionStorage.getItem(KEY) || "[]");
      list.push(Object.assign({ at: Date.now(), url: location.href }, step));
      sessionStorage.setItem(KEY, JSON.stringify(list.slice(-40)));
    } catch (e) { /* storage blocked: nothing recorded */ }
  };
  const stableId = id => id && /^[A-Za-z][\w-]{1,40}$/.test(id) && !/\d{4,}/.test(id);
  const roleOf = el => {
    const r = el.getAttribute("role");
    if (r) return r;
    const tag = el.tagName.toLowerCase();
    if (tag === "a" && el.hasAttribute("href")) return "link";
    if (tag === "button" || (tag === "input" && /^(submit|button|reset)$/.test(el.type))) return "button";
    if (tag === "select") return "combobox";
    if (tag === "summary") return "button";
    if (tag === "input" && el.type === "checkbox") return "checkbox";
    if (tag === "input" && el.type === "radio") return "radio";
    return "";
  };
  const field = el => /^(input|select|textarea)$/i.test(el.tagName) && !/^(submit|button|reset)$/i.test(el.type || "");
  // A field is named by its label, never by its contents (a list read "Daily Monthly").
  const nameOf = el => clean(field(el)
    ? (el.getAttribute("aria-label") || (el.labels && el.labels[0] && el.labels[0].innerText) || "")
    : (el.getAttribute("aria-label") || el.getAttribute("title") || el.innerText || el.value || el.getAttribute("alt") || "")).slice(0, 80);
  const selectorFor = el => {
    const role = roleOf(el), name = nameOf(el);
    if (role && name) return { selector: "role=" + role + "[name=" + quote(name) + "]", label: name };
    if (stableId(el.id)) return { selector: "#" + el.id, label: name || el.id };
    const field = el.getAttribute("name");
    if (field && /^(input|select|textarea)$/i.test(el.tagName)) return { selector: el.tagName.toLowerCase() + "[name=" + quote(field) + "]", label: el.getAttribute("placeholder") || field };
    const ph = el.getAttribute("placeholder");
    if (ph) return { selector: "[placeholder=" + quote(ph) + "]", label: ph };
    if (name) return { selector: "text=" + quote(name), label: name };
    return null;
  };
  const sensitive = el => {
    const type = (el.getAttribute("type") || "").toLowerCase();
    const auto = (el.getAttribute("autocomplete") || "").toLowerCase();
    const words = ((el.name || "") + " " + (el.id || "")).toLowerCase();
    if (/password|email|tel/.test(type)) return true;
    if (/password|one-time-code|username|email|cc-/.test(auto)) return true;
    if (/pass|otp|code|pin|card|cvv|ssn|secret|token/.test(words)) return true;
    const form = el.form || el.closest("form");
    return !!(form && form.querySelector("input[type=password]"));
  };
  const CLICKABLE = "a[href],button,summary,[role=button],[role=link],[role=tab],[role=menuitem],[role=option],[role=checkbox],[role=radio],input[type=submit],input[type=button],input[type=checkbox],input[type=radio],label";
  document.addEventListener("click", e => {
    const el = e.target && e.target.closest && e.target.closest(CLICKABLE);
    if (!el) return;
    const where = selectorFor(el);
    if (where) push({ do: "click", selector: where.selector, label: where.label });
  }, true);
  document.addEventListener("change", e => {
    const el = e.target;
    if (!el || !el.tagName) return;
    const tag = el.tagName.toLowerCase();
    const where = selectorFor(el);
    if (!where) return;
    if (tag === "select") {
      const option = el.options[el.selectedIndex];
      push({ do: "select", selector: where.selector, label: where.label, value: option ? clean(option.text) : el.value });
    } else if (tag === "textarea" || (tag === "input" && !/^(checkbox|radio|file|hidden|submit|button|reset|image|range|color)$/.test((el.getAttribute("type") || "").toLowerCase()))) {
      // Sign-in fields are named in the review as left out, never with what was typed.
      if (sensitive(el)) { push({ do: "skipped", label: where.label }); return; }
      if (!/^(text|search|number|url|date|)$/.test((el.getAttribute("type") || "").toLowerCase()) && tag !== "textarea") return;
      push({ do: "fill", selector: where.selector, label: where.label, text: String(el.value).slice(0, 200) });
    }
  }, true);
})();
"""

COLLECT = (
    "(() => { try { const s = sessionStorage.getItem('__mavo_steps');"
    " sessionStorage.removeItem('__mavo_steps'); return s || '[]'; } catch (e) { return '[]'; } })()"
)
STOP = "(() => { if (window.__mavoRecorder) window.__mavoRecorder.on = false; })()"

RECORDING: dict[str, dict] = {}  # crew id -> {"steps": [...], "visited": [...], "task": Task}


def steps_key(job: str) -> str:
    words = " ".join(str(job or "").casefold().split())
    return "shown_steps:" + hashlib.sha256(words.encode()).hexdigest()[:40]


def _targets(port: int) -> list[dict]:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as response:  # noqa: S310 - loopback only
        return [
            t
            for t in json.loads(response.read().decode())
            if t.get("type") == "page" and str(t.get("url") or "").startswith(("https://", "http://"))
        ]


async def _page_call(ws_url: str, calls: list[tuple[str, dict]]) -> list[dict]:
    """A few commands on one page over the browser's local debug channel, then it lets go."""
    import websockets

    from mavo.session_keeper import _call

    results = []
    async with websockets.connect(ws_url, max_size=4_000_000, open_timeout=3) as socket_:
        for number, (method, params) in enumerate(calls, start=1):
            results.append(await _call(socket_, number, method, params))
    return results


async def _install(target: dict) -> None:
    await _page_call(
        target["webSocketDebuggerUrl"],
        [
            ("Page.addScriptToEvaluateOnNewDocument", {"source": RECORDER}),
            ("Runtime.evaluate", {"expression": RECORDER}),
        ],
    )


async def _collect(target: dict, final: bool = False) -> list[dict]:
    calls = [("Runtime.evaluate", {"expression": COLLECT, "returnByValue": True})]
    if final:
        calls.append(("Runtime.evaluate", {"expression": STOP}))
    out = await _page_call(target["webSocketDebuggerUrl"], calls)
    value = ((out[0] or {}).get("result") or {}).get("value") or "[]"
    try:
        steps = json.loads(value)
    except ValueError:
        return []
    return [s for s in steps if isinstance(s, dict)]


async def _watch(crew_id: str, port: int) -> None:
    """Every second: the listener on each page (new tabs and pages too), its steps collected, and
    the page in front noted as visited."""
    installed: set[str] = set()
    while crew_id in RECORDING:
        try:
            targets = await asyncio.to_thread(_targets, port)
        except Exception:  # noqa: BLE001 - the window closed or is starting
            targets = []
        recording = RECORDING.get(crew_id)
        if recording is None:
            break
        for target in targets:
            try:
                if target["id"] not in installed:
                    await _install(target)
                    installed.add(target["id"])
                recording["steps"].extend(await _collect(target))
            except Exception:  # noqa: BLE001 - a page mid-load: next second
                installed.discard(target["id"])
        if targets:
            front = {"url": targets[0]["url"], "title": str(targets[0].get("title") or "")}
            if not recording["visited"] or recording["visited"][-1]["url"] != front["url"]:
                recording["visited"].append({**front, "at": time.time() * 1000})
        await asyncio.sleep(1)


async def _watch_context(crew_id: str, context) -> None:
    """The same, in the agent's own browser (Let me drive opens that one when it is free): the
    listener is put on each page, and again after each page load."""
    hooked: dict = {}

    def hook(page):
        if page in hooked:
            return

        def again(_=None, page=page):
            if crew_id in RECORDING and not page.is_closed():
                asyncio.ensure_future(page.evaluate(RECORDER))

        page.on("domcontentloaded", again)
        hooked[page] = again
        again()

    try:
        while crew_id in RECORDING:
            recording = RECORDING.get(crew_id)
            if recording is None:
                break
            for page in list(context.pages):
                if page.is_closed() or not page.url.startswith(("https://", "http://")):
                    continue
                hook(page)
                try:
                    raw = await page.evaluate(COLLECT)
                    recording["steps"].extend(
                        s for s in json.loads(raw or "[]") if isinstance(s, dict)
                    )
                except Exception:  # noqa: BLE001 - mid-navigation: next time
                    pass
            await asyncio.sleep(0.5)
    finally:
        for page, handler in hooked.items():
            with contextlib.suppress(Exception):
                page.remove_listener("domcontentloaded", handler)


def start(crew_id: str, desktop) -> dict:
    port = getattr(desktop, "user_window_port", None)
    context = getattr(desktop, "context", None)
    stop_now(crew_id)
    if port and desktop.user_window_open():
        watcher = _watch(crew_id, port)
    elif context is not None:
        watcher = _watch_context(crew_id, context)
    else:
        raise ValueError("Open Mavo's browser first: press Let me drive.")
    recording = {"steps": [], "visited": [], "started": time.time(), "context": context}
    RECORDING[crew_id] = recording
    recording["task"] = asyncio.get_running_loop().create_task(watcher)
    return state(crew_id)


async def finish(crew_id: str, desktop) -> dict | None:
    """Recording ends: the last steps are collected, the listener switched off."""
    recording = RECORDING.pop(crew_id, None)
    if recording is None:
        return None
    task = recording.get("task")
    if task:
        task.cancel()
        with contextlib.suppress(BaseException):
            await task
    port = getattr(desktop, "user_window_port", None)
    context = recording.get("context")
    if context is not None:
        for page in list(context.pages):
            with contextlib.suppress(Exception):
                if not page.is_closed():
                    raw = await page.evaluate(COLLECT)
                    recording["steps"].extend(
                        s for s in json.loads(raw or "[]") if isinstance(s, dict)
                    )
                    await page.evaluate(STOP)
    elif port:
        try:
            for target in await asyncio.to_thread(_targets, port):
                with contextlib.suppress(Exception):
                    recording["steps"].extend(await _collect(target, final=True))
        except Exception:  # noqa: BLE001
            pass
    return recording


def stop_now(crew_id: str) -> None:
    recording = RECORDING.pop(crew_id, None)
    if recording and recording.get("task"):
        recording["task"].cancel()
    context = (recording or {}).get("context")
    if context is not None:
        for page in list(context.pages):
            with contextlib.suppress(Exception):
                if not page.is_closed():
                    asyncio.ensure_future(page.evaluate(STOP))


def state(crew_id: str) -> dict | None:
    recording = RECORDING.get(crew_id)
    if recording is None:
        return None
    return {"recording": True, "count": len(clicks_of(recording["steps"]))}


def clicks_of(steps: list[dict]) -> list[dict]:
    return [s for s in steps if s.get("do") in {"click", "select", "fill"}]


def route(recording: dict, start_url: str, final: dict | None) -> list[dict]:
    """The recorded steps as the agent will repeat them: open where it started, each click,
    choice and typing in order (a click repeated straight after itself counted once), then read
    the page that was in front at Read. Steps on another site than the start are dropped."""
    home = urlsplit(start_url).hostname or ""
    site = ".".join(home.split(".")[-2:])
    ordered = sorted(recording.get("steps") or [], key=lambda s: s.get("at") or 0)
    out: list[dict] = [{"do": "open", "url": start_url}]
    for step in ordered:
        if step.get("do") not in {"click", "select", "fill", "skipped"}:
            continue
        host = urlsplit(str(step.get("url") or "")).hostname or ""
        if site and not host.endswith(site):
            continue
        kept = {
            k: step.get(k)
            for k in ("do", "selector", "label", "value", "text", "url")
            if step.get(k)
        }
        if kept.get("do") != "skipped" and not str(kept.get("selector") or "").strip():
            continue
        if out and {k: v for k, v in out[-1].items() if k != "url"} == {
            k: v for k, v in kept.items() if k != "url"
        }:
            continue
        out.append(kept)
    if final and final.get("url"):
        out.append({"do": "read", "url": final["url"], "label": final.get("title") or ""})
    return out[: MAX_STEPS + 2]


def plain(step: dict) -> str:
    """One step as the person reads it."""
    label = str(step.get("label") or "").strip()
    match step.get("do"):
        case "open":
            return "Open " + (urlsplit(step["url"]).hostname or step["url"]).removeprefix("www.")
        case "click":
            return f"Click “{label}”" if label else "Click"
        case "select":
            return f"Choose “{step.get('value', '')}”" + (f" in {label}" if label else "")
        case "fill":
            return f"Type “{step.get('text', '')}”" + (f" in {label}" if label else "")
        case "skipped":
            return f"(Not recorded: what you typed in {label or 'a sign-in field'})"
        case "read":
            return "Read this page" + (f": {label}" if label else "")
    return str(step.get("do"))


OPERATION = {"open": "browser.open", "click": "browser.click", "select": "browser.select",
             "fill": "browser.fill", "read": "browser.read"}


def needed_operations(steps: list[dict]) -> list[str]:
    return sorted({OPERATION[s["do"]] for s in steps if s.get("do") in {"click", "select", "fill"}})


def save(session, crew, steps: list[dict]) -> dict:
    """Kept by the agent's job (as found pages are), so its helpers and every run after see it."""
    from mavo.found_pages import jobs_of

    kept = [s for s in steps if s.get("do") != "skipped"]
    value = {"steps": kept, "at": utcnow().isoformat()}
    for job in jobs_of(session, crew):
        row = session.get(WorkspaceSetting, steps_key(job))
        if row is None:
            session.add(WorkspaceSetting(key=steps_key(job), value=value))
        else:
            row.value = value
    return value


def recall(session, crew) -> list[dict]:
    from mavo.found_pages import jobs_of

    for job in jobs_of(session, crew):
        row = session.get(WorkspaceSetting, steps_key(job)) if job.strip() else None
        steps = (row.value or {}).get("steps") if row is not None else None
        if steps:
            return steps
    return []


def forget(session, crew) -> None:
    from mavo.found_pages import jobs_of

    for job in jobs_of(session, crew):
        row = session.get(WorkspaceSetting, steps_key(job))
        if row is not None:
            session.delete(row)


def instructions(steps: list[dict]) -> str:
    """For the agent's prompt: the shown steps as the actions to take first, in one step."""
    lines = []
    for n, step in enumerate(steps, start=1):
        operation = OPERATION.get(step.get("do"))
        if not operation:
            continue
        if step["do"] == "open":
            args = {"url": step["url"]}
        elif step["do"] == "read":
            args = {}
        else:
            args = {"selector": step["selector"]}
            if step["do"] == "select":
                args["option"] = step.get("value", "")
            if step["do"] == "fill":
                args["text"] = step.get("text", "")
        lines.append(f"{n}. {operation} {json.dumps(args)}")
    return (
        "\nTHE PERSON SHOWED YOU THE WAY ONCE (their own clicks, recorded). Do exactly these as "
        "your first actions, all in one step, then report from the page the last one reads:\n"
        + "\n".join(lines)
        + "\nIf a step fails or the answer is not on that page, find the way yourself as above "
        "and say in your report that the shown steps no longer work, so the person can show "
        "you again."
    )


def give_browsers(session, crew, operations: list[str]) -> None:
    """The members that browse for this agent (they may open pages) may also do the shown
    clicks: a helper only gets what its own definition lists, so the parent's new permission
    alone left its Credit Sentinel refused at the first recorded click."""
    from mavo.database import CrewAgent

    if not operations:
        return
    grants = ["action:" + op for op in operations]
    browsing = set()
    for agent in session.query(CrewAgent).filter(CrewAgent.crew_id == crew.id):
        definition = dict(agent.definition or {})
        if "action:browser.open" not in (definition.get("capabilities") or []):
            continue
        browsing.add(agent.key)
        definition["capabilities"] = sorted({*definition.get("capabilities", []), *grants})
        definition["actions"] = sorted({*definition.get("actions", []), *operations})
        agent.definition = definition
    if not browsing:
        return

    def widened(composition):
        agents = []
        for spec in composition.get("agents") or []:
            if spec.get("key") in browsing:
                spec = {
                    **spec,
                    "capabilities": sorted({*spec.get("capabilities", []), *grants}),
                    "actions": sorted({*spec.get("actions", []), *operations}),
                }
            agents.append(spec)
        return {**composition, "agents": agents}

    # Both copies: the team in use, and the one in its setup that Mavo may apply again.
    plan = dict(crew.configuration_plan or {})
    if isinstance(plan.get("composition"), dict):
        plan["composition"] = widened(plan["composition"])
    draft = plan.get("draft")
    if isinstance(draft, dict) and isinstance(draft.get("composition"), dict):
        plan["draft"] = {**draft, "composition": widened(draft["composition"])}
    crew.configuration_plan = plan
