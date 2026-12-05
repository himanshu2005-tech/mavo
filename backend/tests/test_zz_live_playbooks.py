"""TEMPORARY live check (deleted after): the inbox playbooks with the person's real model.

Isolated: the test app's own temp database and fake Google; the person's saved AIRouter route
and its key are read read-only from their Mavo data and never printed. Everything the agent
decides is held for approval (ask-first), so nothing can be sent anywhere.
Run only with MAVO_LIVE=1."""

import json
import os
import sqlite3
import time
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from mavo.crew_composition import dispatch, set_composition
from mavo.database import ActionRequest, CrewInstance, ReminderEvent, TaskRun, utcnow
from tests.test_actions import action_env  # noqa: F401
from tests.test_crew_v2 import composition, seed, spec
from tests.test_tasks import wait
from tests.test_three_stage import BUSY, EVENTS, FREE

pytestmark = pytest.mark.skipif(os.environ.get("MAVO_LIVE") != "1", reason="live only")
OUT = Path(os.environ.get("MAVO_LIVE_OUT", "live_playbooks.json"))

MAIL = [
    {
        "id": "m1",
        "thread_id": "t1",
        "sender": "Rahul Verma <rahul.verma@example.com>",
        "subject": "Project planning sync",
        "snippet": f"Can we meet {BUSY:%A} at {BUSY:%I:%M %p} or {FREE:%A} at {FREE:%I:%M %p}?",
        "text": f"Hi, can we meet for 30 minutes to plan the project? I can do {BUSY:%A %d %b} at "
        f"{BUSY:%I:%M %p} or {FREE:%A %d %b} at {FREE:%I:%M %p} (your time). Thanks, Rahul",
    },
    {
        "id": "m2",
        "thread_id": "t2",
        "sender": "Talent Team <careers@brightlane.example>",
        "subject": "Shortlisted: Web Developer Intern",
        "snippet": "You are shortlisted. Please reply with your updated resume.",
        "text": "Hello, your profile is shortlisted for the remote Web Developer Intern role (2 "
        "months). Please reply to this email with your updated resume so we can schedule "
        "the interview. Regards, Talent Team, Brightlane",
    },
    {
        "id": "m3",
        "thread_id": "t3",
        "sender": "Medium Daily Digest <noreply@medium.com>",
        "subject": "Top stories for you",
        "snippet": "10 React patterns you should know...",
        "text": "Today's highlights: 10 React patterns you should know; Why Rust...",
    },
    {
        "id": "m4",
        "thread_id": "t4",
        "sender": "Prof. Anita Rao <anita.rao@college.example>",
        "subject": "Assignment 3 due Friday",
        "snippet": "Submit Assignment 3 (DBMS normalisation) by Friday 5 PM on the portal.",
        "text": "Dear students, Assignment 3 on DBMS normalisation is due this Friday at 5 PM. "
        "Submit it on the portal. Late submissions lose 10%. - Prof. Rao",
    },
    {
        "id": "m5",
        "thread_id": "t5",
        "sender": "Bank Alerts <alerts@bank.example>",
        "subject": "Your one-time password",
        "snippet": "Your OTP is 482913. Do not share it.",
        "text": "Your OTP is 482913 for a login attempt. Do not share it with anyone.",
    },
    {
        "id": "m6",
        "thread_id": "t6",
        "sender": "LinkedIn Job Alerts <jobs@linkedin.com>",
        "subject": "12 new jobs for Frontend Developer",
        "snippet": "Frontend Intern at Acme...",
        "text": "12 new jobs match your preferences: Frontend Intern at Acme, ...",
    },
]
SECOND = [
    {
        "id": "m7",
        "thread_id": "t7",
        "sender": "Neha Kapoor <neha.k@example.com>",
        "subject": "Quick call about the hackathon?",
        "snippet": f"Are you free {FREE:%A} at {FREE:%I:%M %p} for 20 minutes?",
        "text": f"Hey! Are you free {FREE:%A %d %b} at {FREE:%I:%M %p} for a 20 minute call about "
        "the hackathon team? - Neha",
    },
    {
        "id": "m8",
        "thread_id": "t8",
        "sender": "Product Hunt <hello@producthunt.com>",
        "subject": "Today's top products",
        "snippet": "The best new products...",
        "text": "The best new products today...",
    },
]


def live_route():
    data = Path(os.environ["LOCALAPPDATA"]) / "dev.mavo.desktop"
    with sqlite3.connect(f"{(data / 'mavo.db').as_uri()}?mode=ro", uri=True) as db:
        row = db.execute(
            "SELECT m.provider, m.model, m.credential_id, c.responsibilities FROM crew_instances c"
            " JOIN model_routes m ON m.id = c.route_id WHERE c.name = 'Mail Reply Desk'"
        ).fetchone()
    from mavo.credentials import DpapiCredentialStore

    return row[0], row[1], DpapiCredentialStore(data).get(row[2]), row[3]


def test_live_inbox_playbooks(action_env, tmp_path, monkeypatch):
    import mavo.knowledge_files as knowledge_files
    from mavo.credentials import MemoryCredentialStore
    from mavo.model_router import ModelRouter

    provider, model, key, job = live_route()
    assert key, "no saved key"
    store = MemoryCredentialStore()
    store.set("live", key)
    real = ModelRouter(ollama=None, credentials=store, max_output_tokens=4000)
    calls = []

    async def chat(_provider, _model, messages, system=None, credential_id=None):
        started = time.monotonic()
        reply = await real.chat(provider, model, messages, system or "", "live")
        calls.append(
            {
                "kind": (system or "").split("\n", 1)[0][:70],
                "seconds": round(time.monotonic() - started, 1),
                "system_tail": (system or "")[:0],
                "reply": reply[:6000],
            }
        )
        return reply

    client, auth, _, _ = action_env
    runtime = client.app.state.crew_runtime
    monkeypatch.setattr(knowledge_files, "ACTIVE", tmp_path)
    resume = knowledge_files.add(tmp_path, "Resume-1.pdf", b"%PDF-1.4 resume")
    knowledge_files.describe(tmp_path, resume["id"], "This is my resume")
    inbox = {"items": list(MAIL)}
    runtime.google_pool.read = AsyncMock(
        side_effect=lambda r: {"calendar": {"items": EVENTS}}.get(
            r, inbox if r == "gmail" else {"items": []}
        )
    )
    runtime.google_pool.message_body = AsyncMock(
        side_effect=lambda i: {"body": next((m["text"] for m in MAIL + SECOND if m["id"] == i), "")}
    )
    runtime.router.chat = chat
    actions = ["gmail.send", "calendar.create", "tasks.create"]
    with runtime.factory() as session:
        crew = seed(session)
        crew.name, crew.responsibilities = "Mail Reply Desk", job
        crew.permissions = [
            "model:invoke",
            "notifications:show",
            "google:gmail:read",
            "google:gmail:body",
            "google:gmail:send",
            "google:calendar:read",
            "google:calendar:write",
            "google:tasks:read",
            "google:tasks:write",
        ]
        crew.configuration_plan = {
            **crew.configuration_plan,
            "pipeline": "three_stage",
            "ask_first_choice": True,
            "ask_first": {"since": utcnow().isoformat(), "count": 99},
        }
        crew.max_model_calls = 60
        set_composition(session, crew, composition(spec("planner", actions=actions)))
        runtime.actions.rules.inherit_requested(session, crew, actions)
        crew_id = crew.id
        session.commit()

    def one_run(label):
        before = len(calls)
        client.portal.call(dispatch, runtime, crew_id)
        with runtime.factory() as session:
            run = session.scalars(
                select(TaskRun)
                .where(TaskRun.crew_id == crew_id)
                .order_by(TaskRun.created_at.desc())
            ).first()
        done = wait(client, auth, run.id)
        with runtime.factory() as session:
            run = session.get(TaskRun, run.id)
            think = next((s for s in run.steps if s.get("id") == "think"), {})
            held = session.scalars(
                select(ActionRequest).where(ActionRequest.crew_id == crew_id)
            ).all()
            asked = session.scalars(
                select(ReminderEvent).where(
                    ReminderEvent.crew_id == crew_id, ReminderEvent.kind == "question"
                )
            ).all()
            crew = session.get(CrewInstance, crew_id)
            books = (crew.configuration_plan or {}).get("playbooks")
            asks = (crew.observation or {}).get("desk_asks") or {}
        return {
            "label": label,
            "status": done["status"],
            "result": done.get("result"),
            "error": done.get("error"),
            "thinking": [t.get("text") for t in think.get("thinking") or []],
            "conversation": think.get("conversation"),
            "held_actions": [
                {
                    "op": a.operation,
                    "status": a.status,
                    "args": a.arguments,
                    "target": a.target_summary,
                }
                for a in held
            ],
            "questions": [
                {"message": q.message, "choices": (asks.get(q.id) or {}).get("choices")}
                for q in asked
            ],
            "playbooks": books,
            "model_calls": calls[before:],
        }

    first = one_run("first inbox (6 emails)")
    inbox["items"] = list(SECOND)
    second = one_run("second inbox (2 new emails)")
    # The person answers on the buttons, and tells Mavo their name; no new mail comes in.
    added = client.post("/api/v1/memory", headers=auth, json={"text": "My name is Sam Rivera"})
    answers = {}
    with runtime.factory() as session:
        session.get(CrewInstance, crew_id).status = "active"
        session.commit()
        asks = (session.get(CrewInstance, crew_id).observation or {}).get("desk_asks") or {}
    for ask_id, ask in asks.items():
        choices = ask.get("choices") or []
        if "resume" in ask.get("question", "").lower():
            pick = next((c for c in choices if "send" in c.lower()), choices[0])
        elif "Rahul" in json.dumps(ask.get("item")):
            pick = choices[0]
        else:
            continue
        said = client.post(
            f"/api/v1/reminders/{ask_id}/answer", headers=auth, json={"answer": pick}
        )
        answers[ask["question"]] = [pick, said.status_code]
    inbox["items"] = []
    third = one_run("after answering on the buttons")
    third["answers"] = answers
    third["memory_add"] = added.status_code
    OUT.write_text(
        json.dumps(
            {"model": model, "runs": [first, second, third], "total_calls": len(calls)},
            indent=1,
            default=str,
        ),
        encoding="utf-8",
    )
