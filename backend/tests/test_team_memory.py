"""An agent knows what its teammates already did about the same mail and people, and gets only
the facts that concern its run, found by following links, never the whole memory."""

import json
from datetime import timedelta

from mavo.database import ActionRequest, CrewInstance, utcnow
from mavo.shared_memory import add_fact
from mavo.team_memory import own_work, recall, teammates
from tests.test_actions import action_env  # noqa: F401
from tests.test_three_stage import run

RAHUL = {
    "id": "m1",
    "thread_id": "t-rahul",
    "sender": "Rahul Mehta <rahul@example.com>",
    "subject": "Meeting Request: Project Planning Discussion",
    "snippet": "Could we meet Fri 2:30, Fri 3:30 or Mon 11:00?",
}


def steward_did(session, minutes_ago=30):
    steward = CrewInstance(
        name="Interview Slot Steward",
        template_id="communication",
        responsibilities="Book meetings",
        provider="ollama",
        model="m",
        trigger_type="gmail_message",
    )
    session.add(steward)
    session.flush()
    at = utcnow() - timedelta(minutes=minutes_ago)

    def did(operation, arguments, seconds, status="completed", **extra):
        session.add(
            ActionRequest(
                crew_id=steward.id,
                crew_name=steward.name,
                operation=operation,
                arguments=arguments,
                status=status,
                account_subject="local",
                source="agent",
                fingerprint=f"{operation}-{seconds}-{minutes_ago}",
                policy_revision="r",
                created_at=at + timedelta(seconds=seconds),
                **extra,
            )
        )

    # Booked first, then the reply on Rahul's thread, as the steward does it.
    did(
        "calendar.create",
        {
            "summary": "Focus block",
            "start": "2026-11-20T15:30:00+05:30",
            "end": "2026-11-20T16:00:00+05:30",
        },
        0,
        target_summary="Focus block",
    )
    did(
        "gmail.send",
        {
            "to": "rahul@example.com",
            "subject": "Re: Meeting Request",
            "body": "Fri 3:30 works.",
            "thread_id": "t-rahul",
        },
        8,
        target_summary="Re: Meeting Request",
    )
    # Unrelated work, another day's: not linked.
    did(
        "calendar.create",
        {"summary": "Gym", "start": "x", "end": "y"},
        3600 * 5,
        target_summary="Gym",
    )
    return steward


def test_a_teammates_reply_on_the_same_thread_brings_its_booking_along(action_env):
    client, _, _, _ = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        steward_did(session)
        session.commit()
        found = teammates(session, "someone-else", {"get_gmail": json.dumps({"items": [RAHUL]})})
    assert [(t["agent"], t["did"], t["status"]) for t in found] == [
        ("Interview Slot Steward", found[0]["did"], "done"),
        ("Interview Slot Steward", found[1]["did"], "done"),
    ]
    assert {t["about"] for t in found} == {"Focus block", "Re: Meeting Request"}  # not the gym
    assert teammates(session, "x", {"get_gmail": json.dumps({"items": []})}) == []


def test_the_brief_is_told_and_the_teammate_speaks_in_its_conversation(action_env):
    """An inbox brief asked the person to choose a slot another agent had already booked."""
    client, _, _, _ = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        steward_did(session)
        add_fact(session, "Rahul Mehta is their mentor")
        add_fact(session, "Their gym is Cult Fit in Indiranagar")
        session.commit()
    seen = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        if "You organise a Mavo agent's work" in (system or ""):
            return json.dumps({"playbooks": []})  # one kind of mail: decided as one
        seen.append(messages[-1]["content"])
        assert "never ask the person about it" in system
        return json.dumps(
            {
                "report": "Interview Slot Steward already replied to Rahul.",
                "alert": None,
                "actions": [],
            }
        )

    result, runtime, crew_id = run(
        action_env,
        chat,
        actions=(),
        mail=[RAHUL],
        permissions=["model:invoke", "google:gmail:read", "google:calendar:read"],
    )
    assert result["status"] == "done", result
    prompt = seen[0]
    assert "WHAT YOUR TEAMMATES DID" in prompt and "Interview Slot Steward" in prompt
    assert "Re: Meeting Request" in prompt and "Focus block" in prompt
    assert "Rahul Mehta is their mentor" in prompt  # linked by the sender's name
    assert "Cult Fit" not in prompt  # not about this run: not given
    with runtime.factory() as session:
        from sqlalchemy import select

        from mavo.database import TaskRun

        steps = session.scalar(select(TaskRun).where(TaskRun.crew_id == crew_id)).steps
    talk = json.dumps([s for s in steps if s["id"] == "think"], default=str)
    assert "Interview Slot Steward" in talk and "Already:" in talk


def test_the_planner_looks_up_a_fact_by_name_when_it_needs_one(action_env):
    client, _, _, _ = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        add_fact(session, "They sign emails as Himu")
        session.commit()
    replies = [
        {"report": "", "alert": None, "actions": [], "recall": ["sign emails"]},
        {"report": "Signed as Himu.", "alert": None, "actions": []},
    ]
    seen = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        seen.append(messages[-1]["content"])
        return json.dumps(replies.pop(0))

    result, _, _ = run(action_env, chat, actions=())
    assert "They sign emails as Himu" not in seen[0]  # not linked to anything gathered
    assert "WHAT MAVO KNOWS ABOUT WHAT YOU ASKED" in seen[1] and "Himu" in seen[1]
    assert "Signed as Himu." in result["result"]


def test_recall_follows_links_and_gives_only_what_is_linked():
    lines = [
        "Rahul Mehta is their mentor",
        "Rahul Mehta's number is in their contacts as Rahul M",
        "Their gym is Cult Fit",
        "Priya Nair is their manager at Acme",
        "Acme's office is in Koramangala",
    ]
    assert recall(lines, "Email from Rahul about planning") == lines[:2]
    picked = recall(lines, "Priya asked for the report")
    assert picked == ["Priya Nair is their manager at Acme", "Acme's office is in Koramangala"]
    assert recall(lines, "nothing in common here") == []


def test_who_the_person_is_goes_with_every_run(action_env):
    """Setup's answers (name, how to speak to them) are given even when nothing links them."""
    client, _, _, _ = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        add_fact(session, "My name is Himu", source="Setup")
        add_fact(session, "My preferred way to be spoken to is short and direct", source="Setup")
        add_fact(session, "Their gym is Cult Fit")
        session.commit()
    prompts = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        prompts.append(messages[-1]["content"])
        return json.dumps({"report": "Nothing to do.", "alert": None, "actions": []})

    run(action_env, chat, actions=())
    assert "My name is Himu" in prompts[0] and "short and direct" in prompts[0]
    assert "Cult Fit" not in prompts[0]


def test_an_agent_knows_what_it_already_did_and_teammates_never_list_it(action_env):
    """An interview agent offered Rahul times, and when he chose one its checker refused the
    confirmation: the run had his answer, never its own offer."""
    client, _, _, _ = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        steward = steward_did(session)
        session.commit()
        rahul = {"get_gmail": json.dumps({"items": [RAHUL]})}
        mine = own_work(session, steward.id, rahul)
        assert {m["about"] for m in mine} == {"Re: Meeting Request"}  # linked: not the gym
        sent = mine[0]
        assert sent["to"] == "rahul@example.com" and sent["thread_id"] == "t-rahul"
        assert sent["you_wrote"] == "Fri 3:30 works." and sent["status"] == "done"
        # The person answering it (nothing gathered): its latest work, the gym included.
        assert "Gym" in {m["about"] for m in own_work(session, steward.id, {})}
        assert teammates(session, steward.id, rahul) == []  # its own work is not a teammate's
        assert own_work(session, None, rahul) == []


def test_the_planner_and_checker_see_its_own_earlier_offer(action_env, monkeypatch):
    import tests.test_three_stage as three

    plain = three.seed

    def seeded(session):
        crew = plain(session)
        session.flush()
        session.add(
            ActionRequest(
                crew_id=crew.id,
                crew_name=crew.name,
                operation="gmail.send",
                arguments={
                    "to": "rahul@example.com",
                    "subject": "Re: Meeting Request",
                    "body": "Would Fri 2:30 or Mon 11:00 suit you?",
                    "thread_id": "t-rahul",
                },
                status="completed",
                account_subject="local",
                source="agent",
                fingerprint="offer",
                policy_revision="r",
                created_at=utcnow() - timedelta(hours=1),
                target_summary="Re: Meeting Request",
            )
        )
        return crew

    monkeypatch.setattr(three, "seed", seeded)
    seen = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        if "You organise a Mavo agent's work" in (system or ""):
            return json.dumps({"playbooks": []})
        seen.append(messages[-1]["content"])
        return json.dumps({"report": "Rahul chose Mon 11:00.", "alert": None, "actions": []})

    reply = {**RAHUL, "id": "m2", "snippet": "Mon 11:00 works for me."}
    result, runtime, crew_id = run(
        action_env,
        chat,
        actions=(),
        mail=[reply],
        permissions=["model:invoke", "google:gmail:read"],
    )
    assert result["status"] == "done", result
    assert "WHAT YOU ALREADY DID" in seen[0] and "Would Fri 2:30 or Mon 11:00" in seen[0]
    assert "WHAT YOUR TEAMMATES DID" not in seen[0]
    with runtime.factory() as session:
        from sqlalchemy import select

        from mavo.database import TaskRun

        steps = session.scalar(select(TaskRun).where(TaskRun.crew_id == crew_id)).steps
    think = next(s for s in steps if s["id"] == "think")
    assert any(f.get("to") == "rahul@example.com" for f in think.get("facts") or [])
