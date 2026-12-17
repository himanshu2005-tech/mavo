"""The person's Telegram bot, against a fake Telegram: never the real one, never a real token."""

import asyncio
import json
from datetime import timedelta

import httpx

from mavo.database import CrewInstance, ReminderEvent, utcnow
from mavo.telegram import plain
from tests.test_planner import planning  # noqa: F401

TOKEN = "123456789:" + "A" * 35
ME = 777


def fake_telegram(bridge):
    """Records what Mavo sent; `inbox` holds the updates Telegram would hand back next."""
    state = {"sent": [], "inbox": [], "calls": []}

    async def handler(request: httpx.Request):
        method = request.url.path.rsplit("/", 1)[-1]
        body = json.loads(request.content or b"{}")
        state["calls"].append(method)
        if TOKEN not in request.url.path:
            return httpx.Response(401, json={"ok": False, "error_code": 401})
        if method == "getMe":
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": {"id": 1, "first_name": "Mavo", "username": "my_mavo_bot"},
                },
            )
        if method == "getUpdates":
            updates, state["inbox"] = state["inbox"], []
            return httpx.Response(200, json={"ok": True, "result": updates})
        if method == "sendMessage":
            state["sent"].append(body)
            return httpx.Response(
                200, json={"ok": True, "result": {"message_id": 100 + len(state["sent"])}}
            )
        return httpx.Response(200, json={"ok": True, "result": True})

    bridge.transport = httpx.MockTransport(handler)
    return state


def message(text, chat=ME, update_id=[0], reply_to=None):  # noqa: B006 - a counter
    update_id[0] += 1
    msg = {"chat": {"id": chat}, "from": {"first_name": "Asha"}, "text": text}
    if reply_to:
        msg["reply_to_message"] = {"message_id": reply_to}
    return {"update_id": update_id[0], "message": msg}


def linked(client, auth):
    runtime = client.app.state.crew_runtime
    bridge = runtime.telegram
    tg = fake_telegram(bridge)
    bad = client.put("/api/v1/telegram/token", headers=auth, json={"token": "not a token at all"})
    assert bad.status_code == 400 and "BotFather" in bad.json()["detail"]
    status = client.put("/api/v1/telegram/token", headers=auth, json={"token": TOKEN}).json()
    assert status["connected"] and not status["linked"]
    assert status["link_url"].startswith("https://t.me/my_mavo_bot?start=")
    code = status["link_code"]
    assert len(code) == 6 and code.isdigit()  # easy to type on a phone
    # Start pressed on the phone, without the code: told what to send, not linked.
    tg["inbox"] = [message("/start")]
    asyncio.run(bridge.tick(0))
    assert not bridge.status()["linked"]
    assert "send the 6-digit code shown in Mavo" in tg["sent"][-1]["text"]
    wrong = "000000" if code != "000000" else "111111"
    tg["inbox"] = [message(wrong)]
    asyncio.run(bridge.tick(0))
    assert not bridge.status()["linked"] and "not right" in tg["sent"][-1]["text"]
    # Typed with a space, as people do: linked.
    tg["inbox"] = [message(code[:3] + " " + code[3:])]
    asyncio.run(bridge.tick(0))
    assert bridge.status()["linked"] and bridge.status()["chat_name"] == "Asha"
    assert "Linked." in tg["sent"][-1]["text"]
    assert bridge.status()["link_code"] is None  # used up
    assert TOKEN not in json.dumps(bridge.status())  # the token is never shown
    return runtime, bridge, tg


def add_crew(runtime, name="Momentum Spark"):
    with runtime.factory() as session:
        crew = CrewInstance(
            name=name,
            template_id="research",
            responsibilities="Motivate me.",
            provider="ollama",
            model="m",
            status="active",
            permissions=["model:invoke", "notifications:show"],
            configuration_plan={},
            trigger_type="interval",
            is_running=True,
        )
        session.add(crew)
        session.commit()
        return crew.id


def test_linking_needs_the_one_time_code_and_strangers_are_ignored(client, auth):
    runtime, bridge, tg = linked(client, auth)
    before = len(tg["sent"])
    tg["inbox"] = [message("@Momentum Spark hi", chat=12345)]
    asyncio.run(bridge.tick(0))
    assert len(tg["sent"]) == before  # nobody else gets a reply


def test_permission_alert_grant_uses_same_authority_and_rejects_replay(client, auth):
    from mavo.orchestration import MissingCapability, request_capability

    runtime, bridge, tg = linked(client, auth)
    crew_id = add_crew(runtime, "Space Guardian")
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        request_capability(
            session,
            crew,
            MissingCapability(
                capability="device:read",
                setup="grant",
                explanation="Read storage counters",
            ),
        )
        session.commit()
    asyncio.run(bridge.deliver())
    alert = tg["sent"][-1]
    data = alert["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    assert data.startswith("g:") and len(data.encode()) <= 64
    query = {"id": "callback", "data": data, "message": {"chat": {"id": ME}}}
    asyncio.run(bridge.choice({**query, "message": {"chat": {"id": 9999}}}))
    with runtime.factory() as session:
        assert "device:read" not in session.get(CrewInstance, crew_id).permissions
    asyncio.run(bridge.choice(query))
    with runtime.factory() as session:
        assert "device:read" in session.get(CrewInstance, crew_id).permissions
        assert "action:terminal.run" not in session.get(CrewInstance, crew_id).permissions
    asyncio.run(bridge.choice(query))
    assert "already resolved" in tg["sent"][-1]["text"]


def test_a_tagged_message_talks_to_that_agent_and_a_late_answer_follows(client, auth):
    runtime, bridge, tg = linked(client, auth)
    crew_id = add_crew(runtime)
    add_crew(runtime, "Signal Inbox Brief")
    asked = []
    answers = {"q1": {"id": "q1", "answer": "", "pending": True}}

    async def ask(crew, payload):
        asked.append((crew, payload.question))
        return {"id": "q1", "kind": "question", "answer": "", "pending": True}

    runtime.ask_crew = ask
    runtime.ask_items = lambda crew: [answers["q1"]]
    tg["inbox"] = [message("@momentumspark give me a quote")]
    asyncio.run(bridge.tick(0))
    assert asked == [(crew_id, "give me a quote")]
    assert "Working on it" in tg["sent"][-1]["text"]
    answers["q1"] = {"id": "q1", "answer": r"\textbf{Keep going.}", "pending": False}
    asyncio.run(bridge.tick(0))
    assert tg["sent"][-1]["text"] == "<b>Momentum Spark</b>\n<b>Keep going.</b>"
    # Untagged messages now go to Core, without guessing an agent.
    from unittest.mock import AsyncMock

    runtime.planner.turn = AsyncMock(return_value={"reply": "A small step matters."})

    async def core_turn():
        tg["inbox"] = [message("give me a quote")]
        await bridge.tick(0)
        await asyncio.gather(*list(bridge.jobs))

    asyncio.run(core_turn())
    assert runtime.planner.turn.call_args.args[0].message == "give me a quote"
    assert "small step" in tg["sent"][-1]["text"]


def test_alerts_go_to_telegram_once_when_chosen_and_questions_answer_from_there(client, auth):
    runtime, bridge, tg = linked(client, auth)
    crew_id = add_crew(runtime)
    now = utcnow()
    with runtime.factory() as session:
        session.add(
            ReminderEvent(
                crew_id=crew_id,
                crew_name="Momentum Spark",
                kind="crew_update",
                message=r"\textbf{Small steps.}",
                scheduled_for=now,
                local_date=now.date().isoformat(),
                status="pending",
                deduplication_key="a1",
            )
        )
        crew = session.get(CrewInstance, crew_id)
        question = ReminderEvent(
            crew_id=crew_id,
            crew_name="Momentum Spark",
            kind="question",
            message="Which theme today?",
            scheduled_for=now,
            local_date=now.date().isoformat(),
            status="pending",
            deduplication_key="q1",
        )
        session.add(question)
        session.flush()
        crew.observation = {"desk_asks": {question.id: {"choices": ["Focus", "Rest"]}}}
        session.add(
            ReminderEvent(
                crew_id=crew_id,
                crew_name="Later",
                kind="crew_update",
                message="Not yet",
                scheduled_for=now + timedelta(hours=1),
                local_date=now.date().isoformat(),
                status="pending",
                deduplication_key="later",
            )
        )
        session.commit()
        question_id = question.id
    asyncio.run(bridge.tick(0))
    asyncio.run(bridge.tick(0))  # twice: still sent once
    alerts = [m for m in tg["sent"] if "Momentum Spark" in m["text"]]
    assert [m["text"].split("\n")[1] for m in alerts] == [
        "<b>Small steps.</b>",
        "Which theme today?",
    ]
    buttons = alerts[1]["reply_markup"]["inline_keyboard"]
    assert [b[0]["text"] for b in buttons] == ["Focus", "Rest"]
    assert not [m for m in tg["sent"] if "Not yet" in m["text"]]  # not due yet
    # Pressing a choice answers it, as the desktop alert would.
    tg["inbox"] = [
        {
            "update_id": 999,
            "callback_query": {
                "id": "cb",
                "data": buttons[1][0]["callback_data"],
                "message": {"chat": {"id": ME}},
            },
        }
    ]
    asyncio.run(bridge.tick(0))
    with runtime.factory() as session:
        asks = session.get(CrewInstance, crew_id).observation["desk_asks"]
        assert asks[question_id]["answer"] == "Rest"
    # Turned off, nothing more goes.
    client.put("/api/v1/telegram/alerts", headers=auth, json={"on": False})
    with runtime.factory() as session:
        session.add(
            ReminderEvent(
                crew_id=crew_id,
                crew_name="Momentum Spark",
                kind="crew_update",
                message="Quiet now",
                scheduled_for=utcnow(),
                local_date=now.date().isoformat(),
                status="pending",
                deduplication_key="a2",
            )
        )
        session.commit()
    asyncio.run(bridge.tick(0))
    assert not [m for m in tg["sent"] if "Quiet now" in m["text"]]


def test_disconnecting_forgets_the_token_and_the_chat(client, auth):
    runtime, bridge, tg = linked(client, auth)
    assert client.delete("/api/v1/telegram", headers=auth).status_code == 204
    assert bridge.credentials.get("telegram-bot") is None
    assert client.get("/api/v1/telegram", headers=auth).json()["connected"] is False


def test_reports_read_cleanly_in_telegram():
    text = (
        r"\section{Inbox}"
        "\n"
        r"\begin{itemize}"
        "\n"
        r"\item \textbf{From:} Ravi <ravi@x>"
        "\n"
        r"\end{itemize}"
        "\n"
        r"Spent \$5 \& more."
    )
    assert plain(text) == "<b>Inbox</b>\n\n• <b>From:</b> Ravi &lt;ravi@x&gt;\nSpent $5 &amp; more."


def test_an_old_code_or_many_guesses_link_nothing(client, auth):
    runtime = client.app.state.crew_runtime
    bridge = runtime.telegram
    tg = fake_telegram(bridge)
    code = client.put("/api/v1/telegram/token", headers=auth, json={"token": TOKEN}).json()[
        "link_code"
    ]
    with bridge.factory() as session:  # 31 minutes later
        value = bridge.state(session)
        value["code_until"] = (utcnow() - timedelta(minutes=1)).isoformat()
        bridge.save(session, value)
    assert client.get("/api/v1/telegram", headers=auth).json()["code_expired"] is True
    tg["inbox"] = [message(code)]
    asyncio.run(bridge.tick(0))
    assert not bridge.status()["linked"] and "expired" in tg["sent"][-1]["text"]
    code = client.post("/api/v1/telegram/code", headers=auth).json()["link_code"]
    wrong = "000000" if code != "000000" else "111111"
    tg["inbox"] = [message(wrong, chat=55) for _ in range(5)] + [message(code, chat=55)]
    asyncio.run(bridge.tick(0))
    assert not bridge.status()["linked"]  # five wrong guesses, and that chat is ignored
    tg["inbox"] = [message(code)]
    asyncio.run(bridge.tick(0))
    assert bridge.status()["linked"]  # the person's own chat still links


def test_an_agent_asked_to_send_on_telegram_goes_there_and_the_planner_knows_telegram(client, auth):
    """'Send on my telegram too' was answered "Telegram delivery isn't supported": the planner
    was never told the person's bot was linked."""
    from mavo.coordinator_contract import PlannerContext, coordinator_prompt
    from mavo.resource_pool import brief

    runtime, bridge, tg = linked(client, auth)
    with runtime.factory() as session:
        pool = brief(session, runtime)
    assert pool[0] == {
        "id": "telegram",
        "name": "Telegram",
        "connected": True,
        "level": "all alerts",
        "readable": False,
        "actions": [],
    }
    prompt = coordinator_prompt(PlannerContext(local_time="2026-11-16T09:00:00+05:30"))
    assert "requested_telegram true" in prompt and "Never say Telegram is not supported" in prompt
    client.put("/api/v1/telegram/alerts", headers=auth, json={"on": False})
    chosen, other = add_crew(runtime, "Inbox Rhythm"), add_crew(runtime, "Quiet One")
    now = utcnow()
    with runtime.factory() as session:
        session.get(CrewInstance, chosen).configuration_plan = {
            "draft": {"requested_telegram": True}
        }
        for crew_id, text in ((chosen, "Digest ready"), (other, "Not for Telegram")):
            session.add(
                ReminderEvent(
                    crew_id=crew_id,
                    crew_name="x",
                    kind="crew_update",
                    message=text,
                    scheduled_for=now,
                    local_date=now.date().isoformat(),
                    status="pending",
                    deduplication_key=text,
                )
            )
        session.commit()
    asyncio.run(bridge.tick(0))
    texts = " ".join(m["text"] for m in tg["sent"])
    assert "Digest ready" in texts and "Not for Telegram" not in texts


def test_the_telegram_switch_on_an_agent_is_saved(client, auth):
    runtime = client.app.state.crew_runtime
    crew_id = add_crew(runtime, "Inbox Rhythm")
    with runtime.factory() as session:
        session.get(CrewInstance, crew_id).configuration_plan = {"draft": {"name": "x"}}
        session.commit()
    on = client.post(f"/api/v1/crew/{crew_id}/telegram", headers=auth, json={"on": True})
    assert on.status_code == 200
    assert on.json()["configuration_plan"]["draft"]["requested_telegram"] is True
    off = client.post(f"/api/v1/crew/{crew_id}/telegram", headers=auth, json={"on": False}).json()
    assert off["configuration_plan"]["draft"]["requested_telegram"] is False
    assert (
        client.post("/api/v1/crew/nope/telegram", headers=auth, json={"on": True}).status_code
        == 404
    )


def test_remind_you_goes_where_the_person_chose(client, auth):
    """One action, user.remind: desktop and Telegram when both are on, only the one that is."""
    from mavo.crew_workers import reaches_person

    runtime, bridge, tg = linked(client, auth)
    workers = runtime  # the worker runtime is the crew runtime
    both = add_crew(runtime, "Both")
    with runtime.factory() as session:
        crew = session.get(CrewInstance, both)
        assert reaches_person(workers, crew)
        assert workers.remind_user(crew, "Stand up and stretch.") == ["your desktop", "Telegram"]
    asyncio.run(bridge.tick(0))
    assert any("Stand up and stretch." in m["text"] for m in tg["sent"])
    with runtime.factory() as session:
        event = session.query(ReminderEvent).filter(ReminderEvent.crew_id == both).one()
        assert event.status == "pending"  # the desktop shows it too
    # Telegram only: the desktop never sees it, Telegram does.
    client.put("/api/v1/telegram/alerts", headers=auth, json={"on": False})
    only_tg = add_crew(runtime, "Phone only")
    with runtime.factory() as session:
        crew = session.get(CrewInstance, only_tg)
        crew.permissions = ["model:invoke"]
        crew.configuration_plan = {"draft": {"requested_telegram": True}}
        session.commit()
        assert workers.remind_user(crew, "Drink water.") == ["Telegram"]
        assert (
            session.query(ReminderEvent).filter(ReminderEvent.crew_id == only_tg).one().status
            == "telegram"
        )
    asyncio.run(bridge.tick(0))
    assert any("Drink water." in m["text"] for m in tg["sent"])
    # Neither on: it cannot remind, and is not offered the action.
    neither = add_crew(runtime, "Silent")
    with runtime.factory() as session:
        crew = session.get(CrewInstance, neither)
        crew.permissions = ["model:invoke"]
        session.commit()
        assert not reaches_person(workers, crew)
        assert workers.remind_user(crew, "x") == []


def test_a_change_waiting_for_the_ok_is_answered_from_telegram_with_approve_or_deny(client, auth):
    """An agent's reply waited for an OK nobody saw. On Telegram it comes with Approve and
    Deny; a command is approved only in the app, where its text can be read."""
    from mavo.database import ActionRequest
    from mavo.reminders import approval_alert

    runtime, bridge, tg = linked(client, auth)
    crew_id = add_crew(runtime, name="Meeting Steward")
    now = utcnow()

    def held(operation, arguments):
        with runtime.factory() as session:
            crew = session.get(CrewInstance, crew_id)
            crew.configuration_plan = {
                "ask_first_choice": True,
                "ask_first": {"since": now.isoformat(), "count": 3},
            }
            row = ActionRequest(
                crew_id=crew_id,
                operation=operation,
                arguments=arguments,
                status="pending",
                account_subject="local",
                source="agent",
                fingerprint=operation,
                policy_revision="r",
            )
            session.add(row)
            session.flush()
            approval_alert(session, crew, row.id, f"Waiting for your OK: {operation}")
            session.commit()
            return row.id

    def press(data):
        before = len(tg["sent"])
        tg["inbox"] = [
            {
                "update_id": 5000 + len(tg["sent"]),
                "callback_query": {"id": "cb", "data": data, "message": {"chat": {"id": ME}}},
            }
        ]
        asyncio.run(bridge.tick(0))
        # What it said back (an alert due in the same round may go out too).
        said = [m["text"] for m in tg["sent"][before:] if "Waiting for your OK" not in m["text"]]
        return said[-1] if said else ""

    reply = held(
        "gmail.send",
        {"to": "rahul@example.com", "subject": "Re: Meeting", "body": "Friday 3:30 PM works."},
    )
    asyncio.run(bridge.tick(0))
    sent = [m for m in tg["sent"] if "Meeting Steward" in m["text"]][-1]
    buttons = sent["reply_markup"]["inline_keyboard"][0]
    assert [b["text"] for b in buttons] == ["Approve", "Deny"]
    assert press(buttons[1]["callback_data"]) == "Denied. Nothing was done."
    with runtime.factory() as session:
        assert session.get(ActionRequest, reply).status == "rejected"
    assert press(buttons[1]["callback_data"]) == "This change is no longer waiting."
    command = held("terminal.run", {"shell": "echo hi", "folder": "C:/x"})
    assert "approved in the Mavo app" in press(f"p:{command}:y")
    with runtime.factory() as session:
        assert session.get(ActionRequest, command).approved_by != "user"


def test_on_telegram_a_waiting_change_offers_the_agents_own_answers(client, auth):
    """The buttons are what the agent's planner expected the person to say; one that is not a
    yes is told to the agent instead."""
    from mavo.database import ActionRequest
    from mavo.google_actions import keep_choices
    from mavo.reminders import approval_alert

    runtime, bridge, tg = linked(client, auth)
    crew_id = add_crew(runtime, name="Meeting Steward")
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        row = ActionRequest(
            crew_id=crew_id,
            operation="calendar.create",
            arguments={},
            status="pending",
            account_subject="local",
            source="agent",
            fingerprint="choices",
            policy_revision="r",
        )
        session.add(row)
        session.flush()
        approval_alert(session, crew, row.id, "Waiting for your OK: Create event")
        keep_choices(
            crew,
            row.id,
            [{"say": "Yes, book it", "go": True}, {"say": "Make it Friday instead", "go": False}],
        )
        session.commit()
        change = row.id
    asyncio.run(bridge.tick(0))
    sent = [m for m in tg["sent"] if "Meeting Steward" in m["text"]][-1]
    rows = sent["reply_markup"]["inline_keyboard"]
    assert [r[0]["text"] for r in rows] == ["Yes, book it", "Make it Friday instead"]
    tg["inbox"] = [
        {
            "update_id": 9001,
            "callback_query": {
                "id": "cb",
                "data": rows[1][0]["callback_data"],
                "message": {"chat": {"id": ME}},
            },
        }
    ]
    asyncio.run(bridge.tick(0))
    assert tg["sent"][-1]["text"] == "Told it: Make it Friday instead"
    with runtime.factory() as session:
        assert session.get(ActionRequest, change).status == "rejected"


def test_an_agents_shortcut_talks_to_it_and_the_menu_stays_short(client, auth):
    """"/mail_day_desk ..." talks to that agent. The "/" menu is Mavo's everyday commands only:
    with one line per agent it ran long; /agents lists the shortcuts."""
    import json as _json

    runtime, bridge, tg = linked(client, auth)
    crew_id = add_crew(runtime, "Mail Day Desk")
    sent_commands = []
    inner = bridge.transport.handler

    async def handler(request):
        if request.url.path.endswith("/setMyCommands"):
            sent_commands.append(_json.loads(request.content)["commands"])
        return await inner(request)

    bridge.transport = httpx.MockTransport(handler)
    asked = []

    async def ask(crew, payload):
        asked.append((crew, payload.question))
        return {"id": "q", "kind": "chat", "answer": "On it.", "pending": False}

    runtime.ask_crew = ask
    tg["inbox"] = [message("/mail_day_desk did Rahul reply?")]
    asyncio.run(bridge.tick(0))
    assert asked == [(crew_id, "did Rahul reply?")]
    with bridge.factory() as session:  # the menu Telegram was given
        names = [c["command"] for c in bridge.state(session)["commands"]]
    assert {"help", "agents", "remember", "new", "run", "stop"} <= set(names)
    assert "mail_day_desk" not in names
    assert "/mail_day_desk" in bridge.agents_text()
    asyncio.run(bridge.tick(0))
    assert len(sent_commands) <= 1  # not sent again every round


def test_from_the_phone_a_fact_and_a_file_go_to_knowledge(client, auth, tmp_path, monkeypatch):
    import mavo.knowledge_files as knowledge_files

    runtime, bridge, tg = linked(client, auth)
    monkeypatch.setattr(knowledge_files, "ACTIVE", tmp_path)
    tg["inbox"] = [message("/fact My LinkedIn is linkedin.com/in/asha")]
    asyncio.run(bridge.tick(0))
    assert "Kept in Knowledge" in tg["sent"][-1]["text"]
    facts = client.get("/api/v1/memory", headers=auth).json()
    assert any("linkedin.com/in/asha" in f["text"] for f in facts)
    tg["inbox"] = [message("/fact my password is hunter2-Secret!9")]
    asyncio.run(bridge.tick(0))
    assert "never keeps those" in tg["sent"][-1]["text"]
    inner = bridge.transport.handler

    async def handler(request):
        if "/file/bot" in request.url.path:
            return httpx.Response(200, content=b"%PDF-1.4 resume")
        if request.url.path.endswith("/getFile"):
            return httpx.Response(200, json={"ok": True, "result": {"file_path": "docs/r.pdf"}})
        return await inner(request)

    bridge.transport = httpx.MockTransport(handler)
    upload = message("")
    upload["message"].pop("text")
    upload["message"]["document"] = {"file_id": "F1", "file_name": "Resume.pdf", "file_size": 15}
    upload["message"]["caption"] = "my resume"
    tg["inbox"] = [upload]
    asyncio.run(bridge.tick(0))
    saved = knowledge_files.listing(tmp_path)
    assert [(f["name"], f.get("about")) for f in saved] == [("Resume.pdf", "my resume")]
    assert "Saved <b>Resume.pdf</b> in Knowledge" in tg["sent"][-1]["text"]


def test_new_asks_mavo_core_to_make_the_agent_and_says_where_to_finish(client, auth):
    runtime, bridge, tg = linked(client, auth)
    asked = []

    async def turn(payload):
        asked.append(payload.message)
        return {"reply": "I've drafted Inbox Helper for you.", "draft_id": "draft-fixture"}

    runtime.planner.turn = turn

    async def go():
        tg["inbox"] = [message("/new reply to my mail and book meetings")]
        await bridge.tick(0)
        await asyncio.gather(*list(bridge.jobs))

    asyncio.run(go())
    assert asked == ["reply to my mail and book meetings"]
    assert "drafted Inbox Helper" in tg["sent"][-1]["text"]
    # Finished on the phone now, not sent to the computer.
    assert "Open Mavo on your computer" not in tg["sent"][-1]["text"]


def tap(data, update_id=[5000]):  # noqa: B006 - a counter
    update_id[0] += 1
    return {
        "update_id": update_id[0],
        "callback_query": {"id": f"q{update_id[0]}", "data": data, "message": {"chat": {"id": ME}}},
    }


def test_a_new_agent_is_made_and_turned_on_from_the_phone(planning, monkeypatch):
    from tests.test_planner import mail_decision

    client, auth, runtime, coordinator = planning
    _, bridge, tg = linked(client, auth)
    client.post("/api/v1/routes", headers=auth, json={"name": "Agent", "provider": "ollama", "model": "t"})
    monkeypatch.setattr(
        runtime.planner.google, "status", lambda: {"capabilities": ["gmail:read", "gmail:body"]}
    )
    coordinator.decision = mail_decision()

    async def go(*updates):
        tg["inbox"] = list(updates)
        await bridge.tick(0)
        await asyncio.gather(*list(bridge.jobs))

    asyncio.run(go(message("/new watch my college mail")))
    card = tg["sent"][-1]
    assert "New agent: Important mail" in card["text"]
    assert "It will read" in card["text"] and "Send you alerts" in card["text"]
    buttons = [b["callback_data"] for row in card["reply_markup"]["inline_keyboard"] for b in row]
    on = next(b for b in buttons if b.endswith(":on"))
    crew_id = on.split(":")[1]
    with runtime.factory() as session:
        assert session.get(CrewInstance, crew_id).status == "draft"  # nothing allowed yet
    asyncio.run(go(tap(on)))
    assert "Important mail" in tg["sent"][-1]["text"]
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        assert crew.status != "draft" or crew.configuration_plan.get("setup_confirmed")
        assert "google:gmail:read" in crew.permissions and "google:gmail:body" in crew.permissions
    # /setup has nothing left to turn on.
    asyncio.run(go(message("/setup")))
    assert "No agent is waiting" in tg["sent"][-1]["text"]


def test_an_agent_is_deleted_from_the_phone_only_after_confirming(client, auth):
    from tests.test_crew_v2 import seed

    runtime, bridge, tg = linked(client, auth)
    with runtime.factory() as session:
        crew_id = seed(session).id
        session.commit()

    async def go(*updates):
        tg["inbox"] = list(updates)
        await bridge.tick(0)

    asyncio.run(go(message("/delete Internships")))
    assert "Delete <b>Internships</b>?" in tg["sent"][-1]["text"]
    asyncio.run(go(tap(f"d:{crew_id}:n")))
    with runtime.factory() as session:
        assert session.get(CrewInstance, crew_id) is not None
    asyncio.run(go(tap(f"d:{crew_id}:y")))
    assert "Deleted <b>Internships</b>" in tg["sent"][-1]["text"]
    with runtime.factory() as session:
        assert session.get(CrewInstance, crew_id) is None


def test_a_change_mavo_proposes_is_applied_from_the_phone(client, auth):
    from mavo.configuration import ConfigurationProposal, propose
    from mavo.database import ConfigurationEdit, Conversation
    from tests.test_crew_v2 import seed

    runtime, bridge, tg = linked(client, auth)
    with runtime.factory() as session:
        crew = seed(session)
        chat = Conversation(title="Telegram")
        session.add(chat)
        session.flush()
        crew_id, chat_id = crew.id, chat.id
        session.commit()
    started = utcnow() - timedelta(seconds=1)
    with runtime.factory() as session:
        edit = propose(
            session,
            ConfigurationProposal(
                crew_id=crew_id,
                scope="persistent",
                changes={"review_interval_minutes": 180},
                reason="Every 3 hours",
            ),
            "fixture-key",
            conversation_id=chat_id,
        )
        edit_id = edit.id
        session.commit()
    asyncio.run(bridge.offer_changes(chat_id, started))
    offer = tg["sent"][-1]
    assert "Change Internships" in offer["text"] and "180" in offer["text"]
    tg["inbox"] = [tap(f"c:{edit_id}:y")]
    asyncio.run(bridge.tick(0))
    assert "Changed." in tg["sent"][-1]["text"]
    with runtime.factory() as session:
        assert session.get(ConfigurationEdit, edit_id).status == "applied"
        assert session.get(CrewInstance, crew_id).review_interval_minutes == 180


def test_remember_saves_a_fact_like_fact(client, auth):
    from mavo.shared_memory import facts

    runtime, bridge, tg = linked(client, auth)
    tg["inbox"] = [message("/remember My exams end on 20 December")]
    asyncio.run(bridge.tick(0))
    assert "Kept in Knowledge" in tg["sent"][-1]["text"]
    with runtime.factory() as session:
        assert any("exams end on 20 December" in f["text"] for f in facts(session))


def test_a_one_time_tasks_change_waiting_for_the_ok_comes_with_buttons(client, auth):
    """A one-time task's "Approve or decline: …" alert reached Telegram as plain text: it names
    no change, so Telegram never knew what to answer. The run says which wait, as on the
    desktop; a command shows its text and is approved in the app; an answered one is not sent."""
    from mavo.database import ActionRequest, TaskRun

    runtime, bridge, tg = linked(client, auth)
    crew_id = add_crew(runtime, name="Send files on WhatsApp")
    now = utcnow()

    def waiting(operation, arguments, said):
        with runtime.factory() as session:
            row = ActionRequest(
                crew_id=crew_id,
                operation=operation,
                arguments=arguments,
                status="pending",
                account_subject="local",
                source="agent",
                fingerprint=operation + said,
                policy_revision="r",
            )
            session.add(row)
            session.flush()
            run = TaskRun(
                crew_id=crew_id,
                title="Send files on WhatsApp",
                plan={},
                steps=[{"id": "work", "thinking": [{"aid": row.id, "outcome": "waiting"}]}],
            )
            session.add(run)
            session.flush()
            session.add(
                ReminderEvent(
                    crew_id=crew_id,
                    crew_name=run.title,
                    kind="crew_update",
                    message=f"Approve or decline: {said}",
                    scheduled_for=now,
                    local_date=now.date().isoformat(),
                    deduplication_key=f"t:{row.id}",
                    status="pending",
                    task_run_id=run.id,
                    task_step_id="work",
                )
            )
            session.commit()
            return row.id

    message = waiting(
        "whatsapp.send_message", {"to": "918000000000", "text": "hi (test)"}, "Sending hi"
    )
    asyncio.run(bridge.tick(0))
    sent = [m for m in tg["sent"] if "Sending hi" in m["text"]][-1]
    buttons = sent["reply_markup"]["inline_keyboard"]
    assert [b["callback_data"] for row in buttons for b in row] == [
        f"p:{message}:y",
        f"p:{message}:n",
    ]

    command = waiting("terminal.run", {"shell": "winget install --id Zoom.Zoom -e"}, "Installing")
    asyncio.run(bridge.tick(0))
    sent = [m for m in tg["sent"] if "Installing" in m["text"]][-1]
    assert "winget install --id Zoom.Zoom -e" in sent["text"]
    assert "in the Mavo app" in sent["text"]
    assert sent["reply_markup"]["inline_keyboard"] == [
        [{"text": "Deny", "callback_data": f"p:{command}:n"}]
    ]

    answered = waiting("whatsapp.send_message", {"to": "918000000000", "text": "x"}, "Gone")
    with runtime.factory() as session:
        session.get(ActionRequest, answered).status = "rejected"
        session.commit()
    asyncio.run(bridge.tick(0))
    assert not [m for m in tg["sent"] if "Gone" in m["text"]]
