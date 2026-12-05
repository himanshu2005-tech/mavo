"""Learning from mail, when turned on: lasting facts kept in shared memory, mail read once,
passwords never kept, an updated fact replacing the old one; and agents read memory privately."""

import json
from unittest.mock import AsyncMock

from mavo import mail_learning
from mavo.database import ModelRoute
from mavo.shared_memory import add_fact, facts
from tests.test_actions import action_env  # noqa: F401

MAILS = [
    {
        "id": "m1",
        "sender": "Priya Nair <priya@acme.example>",
        "subject": "1:1 moved",
        "internal_date": "1900000000000",
    },
    {
        "id": "m2",
        "sender": "Bank <alerts@bank.example>",
        "subject": "Your OTP",
        "internal_date": "1900000100000",
    },
]


def setup(action_env, monkeypatch, replies):
    client, auth, _, _ = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        session.add(ModelRoute(name="Main", provider="ollama", model="m"))
        session.commit()
    runtime.google_pool.read = AsyncMock(return_value={"items": MAILS})
    runtime.google_pool.message_body = AsyncMock(return_value={"body": "See you Thursday."})
    monkeypatch.setattr(mail_learning, "readable", lambda runtime: True)
    seen = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        seen.append(messages[-1]["content"])
        return json.dumps(replies.pop(0))

    runtime.router.chat = chat
    return client, auth, runtime, seen


def test_off_until_turned_on_then_keeps_what_the_model_found(action_env, monkeypatch):
    client, auth, runtime, seen = setup(
        action_env,
        monkeypatch,
        [
            {
                "facts": [
                    {"text": "Priya Nair is their manager at Acme", "replaces": "OLD"},
                    {"text": "Their bank password is hunter2", "replaces": None},  # never kept
                ]
            }
        ],
    )
    with runtime.factory() as session:
        with_old = add_fact(session, "Ravi is their manager at Acme")
        session.commit()
    off = client.post("/api/v1/memory/mail/run", headers=auth).json()
    assert off["on"] is False and not seen  # nothing read while it is off

    on = client.put("/api/v1/memory/mail", headers=auth, json={"on": True}).json()
    assert on["on"] is True
    # The model is told which fact to replace by its id.
    seen_reply = {
        "facts": [{"text": "Priya Nair is their manager at Acme", "replaces": with_old["id"]}]
    }

    async def chat(provider, model, messages, system=None, credential_id=None):
        seen.append(messages[-1]["content"])
        assert "Never keep: passwords" in system
        return json.dumps(seen_reply)

    runtime.router.chat = chat
    done = client.post("/api/v1/memory/mail/run", headers=auth).json()
    assert done["learned"] == 1 and done["error"] is None
    assert "See you Thursday." in seen[-1] and with_old["id"] in seen[-1]
    with runtime.factory() as session:
        kept = facts(session)
    texts = [f["text"] for f in kept]
    assert "Priya Nair is their manager at Acme" in texts
    assert "Ravi is their manager at Acme" not in texts  # replaced, not kept twice
    assert next(f for f in kept if f["text"].startswith("Priya"))["source"] == "Your mail"

    # Mail already read is not read again.
    calls = len(seen)
    again = client.post("/api/v1/memory/mail/run", headers=auth).json()
    assert len(seen) == calls and again["learned"] == 1


def test_a_password_the_model_offers_is_never_kept(action_env, monkeypatch):
    client, auth, runtime, _ = setup(
        action_env,
        monkeypatch,
        [
            {
                "facts": [
                    {"text": "Their bank password is hunter2", "replaces": None},
                    {"text": "They live in Pune", "replaces": None},
                ]
            }
        ],
    )
    client.put("/api/v1/memory/mail", headers=auth, json={"on": True})
    done = client.post("/api/v1/memory/mail/run", headers=auth).json()
    with runtime.factory() as session:
        texts = [f["text"] for f in facts(session)]
    assert texts == ["They live in Pune"] and done["learned"] == 1


def test_no_model_or_no_gmail_is_said_plainly(action_env, monkeypatch):
    client, auth, runtime, _ = action_env[0], action_env[1], None, None
    client.put("/api/v1/memory/mail", headers=auth, json={"on": True})
    assert "Add a model" in client.post("/api/v1/memory/mail/run", headers=auth).json()["error"]
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        session.add(ModelRoute(name="Main", provider="ollama", model="m"))
        session.commit()
    monkeypatch.setattr(mail_learning, "readable", lambda runtime: False)
    said = client.post("/api/v1/memory/mail/run", headers=auth).json()["error"]
    assert "allow reading Gmail" in said


def test_an_agent_reads_memory_without_another_agents_private_facts(action_env):
    """Its planner once got the oldest 40 of every fact, a health agent's included; now only
    the facts linked to its run, never another agent's private ones."""
    from mavo.database import CrewInstance
    from tests.test_three_stage import run

    client, _, _, _ = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        health = CrewInstance(
            name="Health",
            template_id="health",
            responsibilities="Health",
            provider="ollama",
            model="m",
            trigger_type="interval",
        )
        session.add(health)
        session.flush()
        # Linked to the job (internships), but a health agent's: never given to another.
        add_fact(
            session, "They take a daily medicine before internships interviews", source_id=health.id
        )
        for n in range(60):
            add_fact(session, f"Fact number {n} about them")
        add_fact(session, "They want internships in Pune")
        session.commit()
    prompts = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        prompts.append(messages[-1]["content"])
        return json.dumps({"report": "Nothing to do.", "alert": None, "actions": []})

    run(action_env, chat)
    assert prompts and "They want internships in Pune" in prompts[0]
    assert "daily medicine" not in prompts[0]
    assert "Fact number" not in prompts[0]  # not about this run: never the whole memory
