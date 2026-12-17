"""Human-style Telegram conversations; no network or paid models."""

import asyncio
import html
from datetime import timedelta
from unittest.mock import AsyncMock

from mavo.database import CrewInstance, utcnow
from mavo.telegram import Telegram
from mavo.telegram_commands import COMMANDS, help_text, pages
from tests.test_telegram import add_crew, linked, message


async def say_reply(bridge, text, to):
    await bridge.handle(message(text, reply_to=to))
    if bridge.jobs:
        await asyncio.gather(*list(bridge.jobs))


async def say(bridge, text, *, chat=None):
    update = message(text, **({"chat": chat} if chat else {}))
    await bridge.handle(update)
    if bridge.jobs:
        await asyncio.gather(*list(bridge.jobs))


def test_fact_accepts_the_next_message_even_after_a_restart_and_blocks_secrets(client, auth):
    runtime, bridge, tg = linked(client, auth)
    asyncio.run(say(bridge, "/fact"))
    assert tg["sent"][-1]["reply_markup"]["force_reply"]
    restarted = Telegram(bridge.factory, bridge.credentials, runtime, bridge.transport)
    asyncio.run(say(restarted, "My hobbies are cricket and building software products"))
    saved = client.get("/api/v1/memory", headers=auth).json()
    assert saved[-1]["text"] == "My hobbies are cricket and building software products"
    asyncio.run(say(restarted, "/fact"))
    asyncio.run(say(restarted, "my password is never-save-me"))
    assert "never keeps" in tg["sent"][-1]["text"]
    assert len(client.get("/api/v1/memory", headers=auth).json()) == 1


def test_new_followup_and_plain_messages_reach_the_same_core_conversation(client, auth):
    runtime, bridge, tg = linked(client, auth)
    runtime.planner.turn = AsyncMock(return_value={"reply": "What should the timer show?"})
    asyncio.run(say(bridge, "/new"))
    asyncio.run(say(bridge, "Build a timer website"))
    asyncio.run(say(bridge, "Five minutes and a reset button"))
    payloads = [call.args[0] for call in runtime.planner.turn.call_args_list]
    assert [p.message for p in payloads] == [
        "Build a timer website",
        "Five minutes and a reset button",
    ]
    assert payloads[0].session_id == payloads[1].session_id
    assert payloads[0].conversation_id == payloads[1].conversation_id
    assert payloads[0].request_id != payloads[1].request_id
    assert "Which agent" not in str(tg["sent"])


def test_cancel_expiry_strangers_and_help_do_not_save_accidental_facts(client, auth):
    runtime, bridge, tg = linked(client, auth)
    runtime.planner.turn = AsyncMock(return_value={"reply": "Hello"})
    asyncio.run(say(bridge, "/fact"))
    asyncio.run(say(bridge, "Wrong person's text", chat=99999))
    asyncio.run(say(bridge, "/help"))
    for name, _, _ in COMMANDS:
        assert "/" + name in tg["sent"][-1]["text"]
    assert "<agent>" not in help_text() and "&lt;agent&gt;" in help_text()
    asyncio.run(say(bridge, "/cancel"))
    asyncio.run(say(bridge, "hello"))
    assert runtime.planner.turn.call_count == 1
    bridge.set_input("fact")
    with bridge.factory() as session:
        value = bridge.state(session)
        value["input"]["until"] = (utcnow() - timedelta(seconds=1)).isoformat()
        bridge.save(session, value)
    asyncio.run(say(bridge, "hello again"))
    assert runtime.planner.turn.call_count == 2
    assert client.get("/api/v1/memory", headers=auth).json() == []


def test_direct_facts_and_forget_only_affect_the_exact_fact(client, auth):
    _, bridge, tg = linked(client, auth)
    asyncio.run(say(bridge, "My hobbies are cricket and software"))
    saved = client.get("/api/v1/memory", headers=auth).json()
    assert len(saved) == 1 and "cricket" in saved[0]["text"]
    asyncio.run(say(bridge, "/facts"))
    assert saved[0]["id"][:8] in tg["sent"][-1]["text"]
    asyncio.run(say(bridge, "/forget no"))
    assert "Nothing was removed" in tg["sent"][-1]["text"]
    asyncio.run(say(bridge, "/forget " + saved[0]["id"][:8]))
    assert client.get("/api/v1/memory", headers=auth).json() == []


def test_agent_selection_and_run_stop_use_desktop_policy_and_cancel_fences(client, auth):
    runtime, bridge, tg = linked(client, auth)
    crew_id = add_crew(runtime, "Inbox Steward")
    runtime.ask_crew = AsyncMock(return_value={"answer": "Here is the status"})
    asyncio.run(say(bridge, "/use Inbox Steward"))
    asyncio.run(say(bridge, "Anything urgent?"))
    assert runtime.ask_crew.call_args.args[0] == crew_id
    asyncio.run(say(bridge, "/stop Inbox Steward"))
    with runtime.factory() as session:
        assert not session.get(CrewInstance, crew_id).is_running
    asyncio.run(say(bridge, "/run Inbox Steward"))
    assert "route" in tg["sent"][-1]["text"].lower()  # no route: cannot bypass setup
    with runtime.factory() as session:
        assert not session.get(CrewInstance, crew_id).is_running
    route = client.post(
        "/api/v1/routes",
        headers=auth,
        json={"name": "Fixture", "provider": "ollama", "model": "fixture"},
    ).json()
    with runtime.factory() as session:
        session.get(CrewInstance, crew_id).route_id = route["id"]
        session.commit()
    asyncio.run(say(bridge, "/run Inbox Steward"))
    assert "queued" in tg["sent"][-1]["text"]
    with runtime.factory() as session:
        assert session.get(CrewInstance, crew_id).is_running
    asyncio.run(say(bridge, "/stop Inbox Steward"))
    asyncio.run(say(bridge, "/core"))
    with bridge.factory() as session:
        assert bridge.state(session).get("selected_crew") is None


def test_reserved_and_duplicate_agent_names_get_distinct_safe_shortcuts(client, auth):
    runtime, bridge, tg = linked(client, auth)
    add_crew(runtime, "Help")
    add_crew(runtime, "Inbox Desk")
    add_crew(runtime, "Inbox-Desk")
    aliases = bridge.agent_aliases()
    assert len(set(aliases.values())) == 3 and "help" not in aliases.values()
    assert all(len(a) <= 32 for a in aliases.values())
    assert bridge.resolve_agent("inbox_desk") is None
    assert bridge.addressed("@InboxDesk run this")[0] is None
    assert bridge.addressed("@InboxDeskElse run this")[0] is None
    for agent_id, alias in aliases.items():
        assert bridge.resolve_agent(alias).id == agent_id
    asyncio.run(say(bridge, "/unknown"))
    assert "/help" in tg["sent"][-1]["text"]


def test_commands_are_registered_only_for_the_linked_chat(client, auth):
    import json

    _, bridge, _ = linked(client, auth)
    calls = []
    original = bridge.transport.handler

    async def handler(request):
        if request.url.path.endswith("/setMyCommands"):
            calls.append(json.loads(request.content))
        return await original(request)

    import httpx

    bridge.transport = httpx.MockTransport(handler)
    with bridge.factory() as session:
        value = bridge.state(session)
        value.pop("commands_scope", None)
        bridge.save(session, value)
    asyncio.run(bridge.sync_commands())
    assert calls[0] == {"commands": [], "scope": {"type": "default"}}
    assert calls[1]["scope"] == {"type": "chat", "chat_id": bridge.chat()}
    assert len(calls[1]["commands"]) <= 100


def test_long_replies_are_complete_pages_and_buttons_only_go_on_the_last_page(client, auth):
    _, bridge, tg = linked(client, auth)
    body = "<b>Title</b>\n" + html.escape("a < b & c\n" * 1000)
    chunks = pages(body)
    assert all(len(p) <= 3800 for p in chunks)
    assert "".join(html.unescape(p) for p in chunks) == "Title\n" + "a < b & c\n" * 1000
    before = len(tg["sent"])
    asyncio.run(bridge.send(body, reply_markup={"force_reply": True}))
    sent = tg["sent"][before:]
    assert all("reply_markup" not in p for p in sent[:-1])
    assert sent[-1]["reply_markup"]["force_reply"]


def test_each_task_gets_its_own_chat_and_a_reply_carries_on_the_old_one(client, auth):
    """Every Telegram request went into one endless chat. /new or a quiet half hour starts
    another, named by its first message; replying to an answer carries on that answer's chat."""
    from mavo.database import Conversation

    runtime, bridge, tg = linked(client, auth)
    runtime.planner.turn = AsyncMock(return_value={"reply": "On it."})
    asyncio.run(say(bridge, "install zoom on my laptop"))
    asyncio.run(say(bridge, "the 64-bit one"))
    with bridge.factory() as session:  # the id Telegram gave Mavo's last answer
        answer = int(list(bridge.state(session)["threads"])[-1])
    asyncio.run(say(bridge, "/new mail me my marks"))
    with bridge.factory() as session:  # an hour passes
        value = bridge.state(session)
        value["core_at"] = (utcnow() - timedelta(hours=1)).isoformat()
        bridge.save(session, value)
    asyncio.run(say(bridge, "whats the weather tmrw"))
    asyncio.run(say_reply(bridge, "and remove the old one too", answer))
    chats = [call.args[0].conversation_id for call in runtime.planner.turn.call_args_list]
    assert chats[0] == chats[1] == chats[4]  # the follow-up, and the reply to its answer
    assert len({chats[0], chats[2], chats[3]}) == 3  # /new, then the quiet hour
    with bridge.factory() as session:
        titles = [session.get(Conversation, c).title for c in chats[:4]]
    assert titles[0] == "install zoom on my laptop" and titles[2] == "mail me my marks"


def test_the_menu_is_short_and_old_commands_still_work(client, auth):
    runtime, bridge, tg = linked(client, auth)
    add_crew(runtime, name="Inbox Watch")
    assert [name for name, _, _ in COMMANDS] == [
        "new", "agents", "pending", "run", "stop", "remember", "help"
    ]
    asyncio.run(bridge.sync_commands())
    with bridge.factory() as session:
        menu = [c["command"] for c in bridge.state(session)["commands"]]
    assert menu == [name for name, _, _ in COMMANDS]  # no line per agent
    asyncio.run(say(bridge, "/core"))
    assert "Talking to Mavo" in tg["sent"][-1]["text"]
