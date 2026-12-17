"""WhatsApp, linked like WhatsApp Web: messages in (as events that wake agents), texts out.
No phone and no network: the bridge's lines are handed in as it would print them."""

import asyncio
from datetime import timedelta

import pytest

from mavo import whatsapp as w
from mavo.action_registry import ACTION_SPECS, READ_ACTIONS
from mavo.database import CrewInstance, ResourceEvent, utcnow

ME = "15550001111@s.whatsapp.net"


def message(id_, text, *, at=None, name="Asha", chat="15550002222@s.whatsapp.net"):
    return {
        "type": "message",
        "id": id_,
        "chat": chat,
        "sender": chat,
        "name": name,
        "text": text,
        "at": at or int(utcnow().timestamp() * 1000),
        "group": False,
    }


@pytest.fixture
def wa(client):
    runtime = client.app.state.crew_runtime
    hub = runtime.connectors
    yield runtime, hub.whatsapp
    hub.whatsapp._forget()


def link(wa_):
    wa_.folder.mkdir(parents=True, exist_ok=True)
    (wa_.folder / "creds.json").write_text("{}")
    wa_._handle({"type": "state", "state": "open", "me": {"id": ME, "name": "Me"}})


def test_actions_are_a_read_and_a_change_that_asks_first():
    assert "whatsapp.read_messages" in READ_ACTIONS
    send = ACTION_SPECS["whatsapp.send_message"]
    assert send.consequential and send.grant == "whatsapp:write" and send.adapter == "connector"
    assert w.SendMessage(to="+91 98765-43210", text="hi").to == "919876543210"
    with pytest.raises(ValueError):
        w.SendMessage(to="someone@example.com", text="hi")


def test_connect_lists_whatsapp_and_a_qr_shows_until_the_phone_scans_it(client, auth, wa):
    _, wa_ = wa
    listed = {c["provider"]: c for c in client.get("/api/v1/connectors", headers=auth).json()}
    assert listed["whatsapp"]["kind"] == "whatsapp" and not listed["whatsapp"]["connected"]
    assert "banned" in listed["whatsapp"]["risk"]
    wa_._handle({"type": "state", "state": "qr", "qr": "data:image/png;base64,AAA"})
    assert wa_.status()["qr"].startswith("data:image/png") and wa_.status()["signing_in"]
    link(wa_)
    status = wa_.status()
    assert status["connected"] and status["qr"] is None and status["email"] == "Me"
    assert set(status["capabilities"]) == {"whatsapp:read", "whatsapp:write"}


def test_messages_are_kept_once_and_read_back_newest_first(wa):
    _, wa_ = wa
    link(wa_)
    wa_._handle(message("m1", "Are we still on for 6?"))
    wa_._handle(message("m1", "Are we still on for 6?"))  # resent after a reconnect
    wa_._handle(message("m2", "Running late", name="Ravi", chat="15550003333@s.whatsapp.net"))
    out = asyncio.run(wa_.perform("whatsapp.read_messages", {}))
    assert [m["id"] for m in out["messages"]] == ["m2", "m1"] and out["untrusted"]
    only = asyncio.run(wa_.perform("whatsapp.read_messages", {"chat": "asha"}))
    assert [m["text"] for m in only["messages"]] == ["Are we still on for 6?"]
    assert only["messages"][0]["phone"] == "+15550002222"


def test_a_send_goes_to_the_bridge_and_needs_the_link(wa, monkeypatch):
    _, wa_ = wa
    with pytest.raises(w.WhatsAppError, match="Connect WhatsApp"):
        asyncio.run(wa_.perform("whatsapp.send_message", {"to": "15550002222", "text": "hi"}))
    link(wa_)
    asked = []

    async def ask(command, timeout=30):
        asked.append(command)
        return {"id": "sent-1", "to": "15550002222@s.whatsapp.net"}

    monkeypatch.setattr(wa_, "_ask", ask)
    out = asyncio.run(wa_.perform("whatsapp.send_message", {"to": "15550002222", "text": "On my way"}))
    assert asked == [{"cmd": "send", "to": "15550002222", "text": "On my way"}]
    assert out == {"id": "sent-1", "to": "15550002222@s.whatsapp.net", "sent": True}


def test_unlinked_on_the_phone_forgets_the_link(wa):
    async def go():
        link(wa_)
        wa_._handle({"type": "state", "state": "logged_out"})
        await asyncio.sleep(1.7)

    _, wa_ = wa
    asyncio.run(go())
    assert not wa_.linked() and "unlinked" in wa_.status()["error"]
    assert not (wa_.folder / "creds.json").exists()


def agent(runtime, **extra):
    with runtime.factory() as session:
        crew = CrewInstance(
            name="WhatsApp helper",
            status="active",
            is_running=True,
            permissions=["model:invoke", "whatsapp:read"],
            template_id="operator",
            responsibilities="Tell me when someone messages me",
            provider="ollama",
            model="fixture",
            trigger_type="whatsapp_message",
            configuration_plan={"watching_since": (utcnow() - timedelta(minutes=1)).isoformat()},
            **extra,
        )
        session.add(crew)
        session.commit()
        return crew.id


def test_an_agent_is_woken_by_messages_that_arrive_after_it_started(wa):
    runtime, wa_ = wa
    link(wa_)
    old = int((utcnow() - timedelta(hours=1)).timestamp() * 1000)
    wa_._handle(message("old", "from before", at=old))
    crew_id = agent(runtime)
    assert runtime.prepare_whatsapp(crew_id) is None  # nothing new yet: it waits
    wa_._handle(message("new", "Can you call me?"))
    pending = asyncio.run(runtime.prepare_event(crew_id))
    assert pending["resource"] == "whatsapp" and [e["id"] for e in pending["events"]] == ["new"]


def test_only_from_one_person(wa):
    runtime, wa_ = wa
    link(wa_)
    crew_id = agent(runtime, mail_sender="Mom")
    wa_._handle(message("a", "Sale today!", name="Shop"))
    assert runtime.prepare_whatsapp(crew_id) is None
    wa_._handle(message("b", "Dinner at 8", name="Mom"))
    assert [e["text"] for e in runtime.prepare_whatsapp(crew_id)["events"]] == ["Dinner at 8"]


def test_without_the_link_or_the_permission_it_says_so(wa):
    runtime, wa_ = wa
    crew_id = agent(runtime)
    assert runtime.prepare_whatsapp(crew_id) is None
    with runtime.factory() as session:
        assert "Connect WhatsApp" in session.get(CrewInstance, crew_id).last_runtime_error


def test_a_whatsapp_triggered_draft_asks_to_read_whatsapp():
    from mavo.schemas import CrewDraft

    draft = CrewDraft(
        template_id="operator",
        name="Reply helper",
        responsibilities="When someone messages me on WhatsApp, tell me who and what they want",
        trigger_type="whatsapp_message",
    )
    assert "whatsapp:read" in draft.requested_connector_capabilities


def test_events_are_stored_under_this_phone(wa):
    runtime, wa_ = wa
    link(wa_)
    wa_._handle(message("x", "hello"))
    with runtime.factory() as session:
        row = session.query(ResourceEvent).filter_by(resource="whatsapp").one()
        assert row.account_subject == f"whatsapp:{ME}"


def test_a_send_the_person_allowed_runs_and_is_recorded_as_sent(client, auth, wa, monkeypatch):
    """Through Mavo's action path, as the person's own action: it was refused with a 500 (the
    executor took every non-local action for Google) and then said "Outcome uncertain" after
    WhatsApp had sent it (no evidence in the result)."""
    from mavo.database import WorkspaceSetting

    runtime, wa_ = wa
    link(wa_)
    engine = runtime.actions
    with runtime.factory() as session:
        session.add(WorkspaceSetting(
            key=engine.rules.key("whatsapp.send_message"),
            value={"enabled": True, "mode": "unrestricted", "revision": "t", "folders": [],
                   "domains": [], "apps": [], "recipients": [], "repositories": []},
        ))
        session.commit()

    async def ask(command, timeout=30):
        return {"id": "sent-1", "to": ME}

    monkeypatch.setattr(wa_, "_ask", ask)
    wa_.state = "open"
    body = {"operation": "whatsapp.send_message", "arguments": {"to": ME, "text": "test"}}
    sent = client.post("/api/v1/actions", headers=auth, json=body)
    assert sent.status_code == 201, sent.text
    assert sent.json()["status"] == "completed" and sent.json()["result"]["id"] == "sent-1"

    async def refuse(command, timeout=30):
        raise w.WhatsAppError("15550009999 isn't on WhatsApp.")

    monkeypatch.setattr(wa_, "_ask", refuse)
    body["arguments"]["to"] = "15550009999"
    failed = client.post("/api/v1/actions", headers=auth, json=body).json()
    assert failed["status"] == "failed" and "isn't on WhatsApp" in failed["error"]


def test_connect_starts_afresh_when_its_link_runs_but_mavo_lost_whose_it_is(wa, monkeypatch):
    """After Start over the bridge was still open while Mavo's record of the phone was gone:
    an open link never says so again, so Connect restarts it instead of doing nothing."""
    _, whatsapp = wa

    class Running:
        returncode = None

    stopped, started = [], []
    whatsapp.process, whatsapp.state = Running(), "open"

    async def fake_stop():
        stopped.append(True)
        whatsapp.process, whatsapp.state = None, "off"

    monkeypatch.setattr(whatsapp, "_stop_locked", fake_stop)
    monkeypatch.setattr(w, "node_path", lambda: None)  # stops right after: no real bridge
    with pytest.raises(w.WhatsAppError):
        asyncio.run(whatsapp.start())
    assert stopped == [True]
    whatsapp.process, whatsapp.state = Running(), "open"
    link(whatsapp)  # linked: Connect leaves a running link alone
    asyncio.run(whatsapp.start())
    assert stopped == [True] and not started
    whatsapp.process = None


def test_a_rule_change_says_why_it_stopped_and_giving_it_back_starts_it_again(client, auth, wa):
    """Pulse Relay went quiet with "Needs access" when its send action was turned off, and stayed
    off when it was turned back on: its owner thought it was broken."""
    from mavo.database import ReminderEvent

    runtime, _ = wa
    crew_id = agent(runtime)
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        crew.permissions = [*crew.permissions, "notifications:show"]
        crew.configuration_plan = {
            **crew.configuration_plan, "composition": {"agents": [{"key": "reader"}]}
        }
        session.commit()
    rule = {"enabled": True, "mode": "unrestricted"}

    def put(enabled):
        response = client.put(
            "/api/v1/action-policies",
            headers=auth,
            json={"operation": "whatsapp.send_message", "crew_id": crew_id,
                  "rule": {**rule, "enabled": enabled}},
        )
        assert response.status_code == 200, response.text

    put(True)  # widening a running agent's access leaves it running
    with runtime.factory() as session:
        assert session.get(CrewInstance, crew_id).is_running
    put(False)  # narrowing stops it, and says why
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        assert not crew.is_running
        assert crew.configuration_plan["paused_by_rule"]["label"] == "Send message"
        notes = [e.message for e in session.query(ReminderEvent).filter_by(crew_id=crew_id)]
        assert any("stopped: you changed 'Send message'" in n for n in notes)
    put(True)  # given back: it starts again by itself
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        assert crew.is_running and "paused_by_rule" not in crew.configuration_plan
        notes = [e.message for e in session.query(ReminderEvent).filter_by(crew_id=crew_id)]
        assert any("is running again" in n for n in notes)


def saved_contacts(wa_, book):
    import json

    (wa_.folder / "mavo-contacts.json").write_text(json.dumps(book), encoding="utf-8")


def test_a_person_is_found_by_the_name_saved_on_the_phone_and_sent_to_by_name(wa, monkeypatch):
    _, wa_ = wa
    link(wa_)
    saved_contacts(
        wa_,
        {
            "919000000001@s.whatsapp.net": {"name": "Mummy", "notify": "Lakshmi"},
            "919000000002@s.whatsapp.net": {"name": "Mumbai Office"},
            "12345@lid": {"name": "Ravi", "phone": "919000000003@s.whatsapp.net"},
            "120363@g.us": {"name": "Family"},
        },
    )
    found = asyncio.run(wa_.perform("whatsapp.find_contact", {"words": "mummy"}))
    assert [c["chat"] for c in found["contacts"]] == ["919000000001@s.whatsapp.net"]
    assert "+919000000001" in found["text"] and "Lakshmi" in found["text"]
    # Saved under a lid, it is still sent to by number.
    assert wa_.chat_for("Ravi") == "919000000003@s.whatsapp.net"
    with pytest.raises(w.WhatsAppError, match="more than one"):
        wa_.chat_for("mum")
    with pytest.raises(w.WhatsAppError, match="find_contact"):
        wa_.chat_for("Nobody")
    asked = []

    async def ask(command, timeout=30):
        asked.append(command)
        return {"id": "sent-2", "to": command["to"]}

    monkeypatch.setattr(wa_, "_ask", ask)
    asyncio.run(wa_.perform("whatsapp.send_message", {"to": "Mummy", "text": "test message"}))
    assert asked[0]["to"] == "919000000001@s.whatsapp.net"
    # What was sent is read back with the chat, as the person's own.
    read = asyncio.run(wa_.perform("whatsapp.read_messages", {"chat": "Mummy"}))
    assert read["messages"][0]["text"] == "test message" and read["messages"][0]["from_me"]


def test_what_the_person_sends_is_kept_but_never_wakes_an_agent(wa):
    _, wa_ = wa
    link(wa_)
    wa_._handle({**message("s1", "On my way"), "from_me": True, "name": "You"})
    wa_._handle(message("r1", "ok"))
    with wa_.factory() as session:
        kinds = {e.payload["id"]: e.resource for e in session.query(ResourceEvent)}
    assert kinds == {"s1": w.SENT, "r1": w.RESOURCE}
    chats = asyncio.run(wa_.perform("whatsapp.list_chats", {}))
    assert chats["chats"] == ["15550002222@s.whatsapp.net"] and "ok" in chats["text"]


def test_a_reply_quotes_its_message_and_a_reaction_finds_its_chat(wa, monkeypatch):
    _, wa_ = wa
    link(wa_)
    wa_._handle(message("m9", "Can you call?"))
    asked = []

    async def ask(command, timeout=30):
        asked.append(command)
        return {"id": "x", "to": "15550002222@s.whatsapp.net"}

    monkeypatch.setattr(wa_, "_ask", ask)
    asyncio.run(
        wa_.perform(
            "whatsapp.send_message",
            {"to": "15550002222@s.whatsapp.net", "text": "In 5", "reply_to": "m9"},
        )
    )
    assert asked[0]["quote"]["id"] == "m9" and asked[0]["quote"]["text"] == "Can you call?"
    asyncio.run(wa_.perform("whatsapp.react", {"message_id": "m9", "emoji": "👍"}))
    assert asked[1] == {
        "cmd": "react", "chat": "15550002222@s.whatsapp.net", "id": "m9", "from_me": False,
        "participant": None, "emoji": "👍",
    }


def test_a_file_is_sent_from_the_workplace_and_asks_first(wa, monkeypatch, tmp_path):
    from mavo.tasks import ASK_FIRST

    _, wa_ = wa
    link(wa_)
    assert {"whatsapp.send_file", "whatsapp.react"} <= ASK_FIRST
    assert {"whatsapp.find_contact", "whatsapp.list_chats"} <= READ_ACTIONS
    picture = tmp_path / "chart.png"
    picture.write_bytes(b"\x89PNG")
    monkeypatch.setattr("mavo.workplace.current", lambda session: tmp_path)
    asked = []

    async def ask(command, timeout=30):
        asked.append(command)
        return {"id": "f1", "to": command["to"]}

    monkeypatch.setattr(wa_, "_ask", ask)
    out = asyncio.run(
        wa_.perform("whatsapp.send_file", {"to": "15550002222", "file": "chart.png"})
    )
    assert asked[0]["mime"] == "image/png" and asked[0]["path"] == str(picture.resolve())
    assert out["file"] == "chart.png"
    with pytest.raises(w.WhatsAppError, match="Nothing was sent"):
        asyncio.run(wa_.perform("whatsapp.send_file", {"to": "15550002222", "file": "../x"}))
