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
