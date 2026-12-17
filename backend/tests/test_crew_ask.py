# ruff: noqa: F811 - `planning` is a fixture, imported and then named as a parameter
"""Asking a Crew: the question goes to Mavo's assistant with the Crew's report beside it, so it can
answer, or do something about it (a task), and a task's result becomes the answer."""

import json
from datetime import timedelta

from mavo.crew_templates import CREW_TEMPLATES_BY_ID
from mavo.database import Conversation, CrewInstance, utcnow
from tests.test_planner import planning, turn  # noqa: F401
from tests.test_scenarios import decide
from tests.test_tasks import plan, scripted, step, step_plans, wait

REPORT = (
    "- What are the changes in the Agniveer scheme, and why? — The Hindu\n"
    "- Army raises recruitment age limit — Indian Express"
)


def news_crew(client, auth, runtime, name="Armed Forces News Watch"):
    client.post(
        "/api/v1/routes", headers=auth, json={"name": "A", "provider": "ollama", "model": "m"}
    ).raise_for_status()
    route = client.get("/api/v1/routes", headers=auth).json()[0]
    template = CREW_TEMPLATES_BY_ID["research"]
    with runtime.factory() as session:
        crew = CrewInstance(
            template_id=template.id,
            name=name,
            responsibilities="Watch Indian armed forces news and tell me what is new.",
            autonomy_mode="proactive",
            status="active",
            provider="ollama",
            model="m",
            route_id=route["id"],
            max_model_calls=4,
            review_interval_minutes=600,
            daily_call_limit=5,
            reminder_text="",
            trigger_type="interval",
            event_cursor=0,
            resources=[],
            configuration_plan={},
            permissions=list(template.default_permissions),
            triggers=[],
            is_running=True,
            runtime_state="waiting",
            next_run_at=utcnow() + timedelta(hours=8),
            checkpoint=REPORT + "\n\nAction browser.read: completed",
        )
        session.add(crew)
        session.commit()
        return crew.id


def last_message(coordinator):
    return coordinator.calls[-1].messages[-1].content


def test_a_question_goes_to_the_assistant_with_the_crews_report_and_its_answer_comes_back(
    planning,
):
    client, auth, runtime, coordinator = planning
    crew = news_crew(client, auth, runtime)
    decide(planning, reply="Agnipath recruits soldiers for four years; 25% are kept on.")
    item = client.post(
        f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": "whats agniveer scheme"}
    ).json()
    assert item["answer"] == "Agnipath recruits soldiers for four years; 25% are kept on."
    assert not item["pending"] and item["task_id"] is None
    sent = last_message(coordinator)
    assert 'About my Crew "Armed Forces News Watch"' in sent and "Agniveer scheme" in sent
    assert "whats agniveer scheme\n\n(Asked from my Crew's card" in sent
    assert "do not answer from memory" in sent and "Action browser.read" not in sent
    # The report goes once; the next question in the same conversation is just the question.
    decide(planning, reply="It was announced in June 2022.")
    client.post(f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": "since when?"})
    assert last_message(coordinator).startswith("since when?\n\n(Asked from my Crew's card")
    assert "Agniveer scheme" not in last_message(coordinator)
    asked = client.get(f"/api/v1/crew/{crew}/asks", headers=auth).json()
    assert [i["question"] for i in asked] == ["whats agniveer scheme", "since when?"]
    # It is an ordinary chat too, named for the Crew.
    with runtime.factory() as session:
        titles = [c.title for c in session.query(Conversation)]
        assert "Ask · Armed Forces News Watch" in titles
    assert client.delete(f"/api/v1/crew/{crew}/asks", headers=auth).status_code == 204
    assert client.get(f"/api/v1/crew/{crew}/asks", headers=auth).json() == []


def test_when_the_assistant_starts_a_task_its_result_becomes_the_answer(planning):
    client, auth, runtime, _ = planning
    crew = news_crew(client, auth, runtime)
    scripted(runtime, helper={"writer": "The age limit rose from 21 to 23."})
    step_plans(runtime)
    decide(
        planning,
        reply="Looking it up; the answer will appear here.",
        task=plan(step("a", role="writer"), deliver="The answer"),
    )
    item = client.post(
        f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": "what changed exactly?"}
    ).json()
    assert item["pending"] and item["task_id"]
    assert item["answer"] == "Looking it up; the answer will appear here."
    assert wait(client, auth, item["task_id"])["status"] == "done"
    [done] = client.get(f"/api/v1/crew/{crew}/asks", headers=auth).json()
    assert not done["pending"] and done["answer"] == "The age limit rose from 21 to 23."


def sorter(runtime, reply: dict):
    """The Crew's own model, as it sorts what the person typed."""
    seen = []

    async def chat(provider, model, messages, system, credential_id=None):
        seen.append((system, messages[-1]["content"]))
        return "Sure:\n" + json.dumps(reply)

    runtime.router.chat = chat
    return seen


def test_scope_followup_keeps_the_original_request_in_this_agents_context(planning):
    client, auth, runtime, _ = planning
    crew = news_crew(client, auth, runtime)
    seen = []

    async def chat(provider, model, messages, system, credential_id=None):
        seen.append(messages)
        return json.dumps({"kind": "chat", "ack": "Please use Instructions to review the change."})

    runtime.router.chat = chat
    for question in ["Add the plan to my calendar", "For all future runs"]:
        response = client.post(
            f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": question}
        )
        assert response.status_code == 200
    assert seen[-1][-1]["content"] == "For all future runs"
    assert any(m["content"] == "Add the plan to my calendar" for m in seen[-1][:-1])


def test_telling_a_crew_how_to_work_is_kept_confirmed_and_used_from_the_next_review(planning):
    """'show only jobs' was sent as a passing reply: followed a review or two, then lost, and
    nothing said it had been heard."""
    client, auth, runtime, coordinator = planning
    crew = news_crew(client, auth, runtime, name="Inbox Summary")
    calls = len(coordinator.calls)
    sorter(
        runtime,
        {
            "kind": "preference",
            "rule": "Show only job-related emails.",
            "ack": "Got it, from now on I'll only show job emails.",
            "replaces": [],
        },
    )
    item = client.post(
        f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": "show only jobs"}
    ).json()
    assert item["kind"] == "update" and not item["pending"]
    assert item["update_id"] and "once" in item["answer"]
    assert len(coordinator.calls) == calls  # nothing went to the chat assistant
    with runtime.factory() as session:
        stored = session.get(CrewInstance, crew)
        assert not stored.configuration_plan.get("preferences")
        assert "Show only job-related emails." not in stored.responsibilities
    # Natural refinements remain proposals until reviewed, never auto-run or auto-grant.
    sorter(
        runtime,
        {
            "kind": "preference",
            "rule": "Show jobs and bank emails.",
            "ack": "Done.",
            "replaces": [1],
        },
    )
    client.post(f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": "banks too"})
    sorter(
        runtime, {"kind": "preference", "rule": "Keep it short.", "ack": "Sure.", "replaces": []}
    )
    client.post(f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": "shorter"})
    with runtime.factory() as session:
        assert not session.get(CrewInstance, crew).configuration_plan.get("preferences")
    latest = client.get(f"/api/v1/crew/{crew}/asks", headers=auth).json()[-1]
    review = client.get(f"/api/v1/crew/{crew}/updates/{latest['update_id']}", headers=auth).json()
    assert (
        review["status"] == "proposed" and "Keep it short." in review["suggestion"]["instructions"]
    )
    assert len(coordinator.calls) == calls
    assert client.delete(f"/api/v1/crew/{crew}/preferences/5", headers=auth).status_code == 404


def test_a_question_is_still_a_question_and_a_muddled_sort_counts_as_one(planning):
    client, auth, runtime, coordinator = planning
    crew = news_crew(client, auth, runtime)
    for reply in ({"kind": "question"}, {"kind": "preference"}, {"nonsense": 1}):
        sorter(runtime, reply)
        decide(planning, reply="Here is the answer.")
        item = client.post(
            f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": "what is new?"}
        ).json()
        assert item["kind"] == "question" and item["answer"] == "Here is the answer."


def test_asking_a_crew_that_is_not_there_is_refused(planning):
    client, auth, _, _ = planning
    assert (
        client.post("/api/v1/crew/nope/asks", headers=auth, json={"question": "x"}).status_code
        == 404
    )
    assert (
        client.post("/api/v1/crew/nope/asks", headers=auth, json={"question": "  "}).status_code
        == 422
    )


def test_a_desktop_update_is_written_as_the_news_not_as_a_report_of_work():
    from mavo.crew_workers import ALERT_RULE, NOTIFICATION_STYLE

    assert "lead with the news itself" in NOTIFICATION_STYLE
    assert "reviewed" in NOTIFICATION_STYLE  # named as what not to write
    assert ALERT_RULE.endswith("review.")  # the alert rule stays the last thing said


def test_what_it_may_not_do_is_said_and_handed_to_mavo_as_a_request(planning):
    """An inbox summariser asked to send an email cannot: it says so, and gives the request,
    written out, for Mavo to make an agent that can."""
    client, auth, runtime, coordinator = planning
    crew = news_crew(client, auth, runtime, name="Inbox Summary")
    calls = len(coordinator.calls)
    sorter(
        runtime,
        {
            "kind": "beyond",
            "ack": "I can only read, so I can't send that email.",
            "prompt": "Make an agent that emails Ravi the weekly report every Friday.",
        },
    )
    item = client.post(
        f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": "email Ravi the report"}
    ).json()
    assert item["kind"] == "beyond" and not item["pending"]
    assert item["answer"] == "I can only read, so I can't send that email."
    assert item["prompt"].startswith("Make an agent that")
    assert len(coordinator.calls) == calls  # nothing was started
    from mavo.crew_ask import SORT

    assert "what this Crew may do is: {can}" in SORT  # the model is told its abilities
    # Without a request written out, it is an ordinary question.
    sorter(runtime, {"kind": "beyond", "ack": "I can't."})
    decide(planning, reply="Here.")
    plain = client.post(f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": "x"}).json()
    assert plain["kind"] == "question"


def test_a_failed_answer_stays_in_the_conversation(planning):
    client, auth, runtime, coordinator = planning
    crew = news_crew(client, auth, runtime)
    sorter(runtime, {"kind": "question"})

    async def broken(request):
        raise RuntimeError("boom")

    runtime.planner.turn = broken
    item = client.post(f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": "why?"}).json()
    assert item["kind"] == "error" and "could not answer" in item["answer"]
    listed = client.get(f"/api/v1/crew/{crew}/asks", headers=auth).json()
    assert listed[-1]["kind"] == "error" and listed[-1]["question"] == "why?"


def test_small_talk_and_nonsense_get_a_line_and_start_nothing(planning):
    client, auth, runtime, coordinator = planning
    crew = news_crew(client, auth, runtime, name="Inbox Summary")
    calls = len(coordinator.calls)
    for typed, said in (
        ("hi", "Hi! Ask me what's new in your inbox."),
        ("asdfgh", "I didn't follow. Try: anything important today?"),
    ):
        sorter(runtime, {"kind": "chat", "ack": said})
        item = client.post(f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": typed})
        item = item.json()
        assert item["kind"] == "chat" and item["answer"] == said and not item["pending"]
    assert len(coordinator.calls) == calls  # no task, nothing sent to the assistant


def test_a_question_off_its_job_is_passed_to_mavo_not_answered(planning):
    client, auth, runtime, coordinator = planning
    crew = news_crew(client, auth, runtime, name="Inbox Summary")
    calls = len(coordinator.calls)
    sorter(
        runtime,
        {
            "kind": "beyond",
            "ack": "That's outside what I do: I summarise your inbox.",
            "prompt": "Find conferences that fit my paper on graph neural networks.",
        },
    )
    item = client.post(
        f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": "conferences for my paper?"}
    ).json()
    assert item["kind"] == "beyond" and "outside what I do" in item["answer"]
    assert len(coordinator.calls) == calls
    from mavo.crew_ask import SORT

    assert "OFF ITS JOB" in SORT and "SMALL TALK" in SORT


def test_core_searches_the_web_for_an_attached_paper_and_never_answers_from_memory():
    from mavo.coordinator_contract import PlannerContext, coordinator_prompt

    text = coordinator_prompt(PlannerContext(local_time="2026-11-15T22:00:00+05:30"))
    assert "ABOUT AN ATTACHED FILE" in text and "never the file's name" in text
    assert "SMALL TALK AND NONSENSE" in text


def test_a_question_in_an_agents_room_stays_out_of_mavos_chat(planning):
    """'Ask · Signal Inbox Brief' showed up in Mavo's chat history: a room's questions belong
    to that room. Mavo's own chats are still listed."""
    client, auth, runtime, coordinator = planning
    crew = news_crew(client, auth, runtime)
    sorter(runtime, {"kind": "question"})
    decide(planning, reply="Here is the answer.")
    client.post(f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": "what is new?"})
    with runtime.factory() as session:
        own = Conversation(title="Plan my week")
        session.add(own)
        session.commit()
        own_id = own.id
        from mavo.crew_ask import ask_conversations

        hidden = ask_conversations(session)
    assert hidden  # the room's conversation exists...
    listed = {c["id"] for c in client.get("/api/v1/conversations", headers=auth).json()}
    assert own_id in listed and not (listed & hidden)  # ...but only Mavo's own are listed
    updates = client.get("/api/v1/orchestration/events", headers=auth).json()
    rows = updates if isinstance(updates, list) else updates.get("events", [])
    assert not [r for r in rows if r.get("conversation_id") in hidden]


def test_run_now_runs_and_a_chat_reply_claims_nothing(planning):
    """'run task' got an introduction; 'Just morning motivation for now' got "I've sent your
    first reminder" and nothing was sent or kept."""
    client, auth, runtime, coordinator = planning
    crew = news_crew(client, auth, runtime, name="Steady Resolve")
    sorter(runtime, {"kind": "run", "ack": "On it: checking now."})
    item = client.post(f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": "run task"})
    assert item.json()["kind"] == "run" and item.json()["answer"] == "On it: checking now."
    with runtime.factory() as session:
        stored = session.get(CrewInstance, crew)
        assert stored.runtime_state == "waiting"
        assert stored.next_run_at <= utcnow().replace(tzinfo=stored.next_run_at.tzinfo)
    from mavo.crew_ask import SORT

    assert "never says it did" in SORT and "is a PREFERENCE" in SORT


def test_targeted_run_keeps_the_original_question_with_a_stable_correlation_id(planning):
    client, auth, runtime, _coordinator = planning
    crew = news_crew(client, auth, runtime, name="Targeted Source Watch")
    from mavo.crew_composition import set_composition
    from tests.test_crew_v2 import composition, spec

    with runtime.factory() as session:
        set_composition(session, session.get(CrewInstance, crew), composition(spec("reader")))
        session.commit()
    sorter(runtime, {"kind": "run", "ack": "Checking the requested source."})
    request = "Find the email from 16 November about my travel ticket"
    response = client.post(f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": request})
    assert response.status_code == 200, response.text
    with runtime.factory() as session:
        owner = session.get(CrewInstance, crew)
        assert owner.observation["direct_requests"][-1] == {
            "id": response.json()["id"],
            "text": request,
        }


def test_legacy_targeted_request_uses_existing_reply_path_not_an_unconsumed_team_queue(planning):
    client, auth, runtime, _ = planning
    crew = news_crew(client, auth, runtime, name="Legacy targeted review")
    sorter(runtime, {"kind": "run", "ack": "Checking your requested source."})
    request = "Read the article from last week again"
    response = client.post(f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": request})
    assert response.status_code == 200, response.text
    with runtime.factory() as session:
        owner = session.get(CrewInstance, crew)
        assert owner.observation["user_messages"][-1] == request
        assert not owner.observation["direct_requests"]


def test_check_now_waits_in_the_room_for_its_result_and_says_where_it_went(planning):
    """Check now ran quietly and the room showed nothing new: the request now stays in the
    conversation, and the run's result comes under it with where it was sent."""
    from mavo.database import ReminderEvent, TaskRun

    client, auth, runtime, coordinator = planning
    crew = news_crew(client, auth, runtime, name="Steady Resolve")
    item = client.post(f"/api/v1/crew/{crew}/run-now", headers=auth).json()
    assert item["kind"] == "run" and item["pending"] and item["question"] == "Check now"
    assert client.get(f"/api/v1/crew/{crew}/asks", headers=auth).json()[-1]["pending"]
    now = utcnow()
    with runtime.factory() as session:
        session.add(
            TaskRun(
                id="r",
                crew_id=crew,
                title="Steady Resolve",
                request="x",
                status="done",
                plan={},
                steps=[],
                result="Start small today.",
            )
        )
        session.add(
            ReminderEvent(
                crew_id=crew,
                crew_name="Steady Resolve",
                kind="crew_update",
                message="Start small today.",
                scheduled_for=now,
                local_date=now.date().isoformat(),
                status="pending",
                deduplication_key="k",
            )
        )
        session.commit()
    done = client.get(f"/api/v1/crew/{crew}/asks", headers=auth).json()[-1]
    assert not done["pending"] and done["answer"] == "Start small today."
    assert done["delivered"] == ["desktop"]


def test_a_question_that_needs_a_new_read_asks_for_it_and_allow_gives_only_that(planning):
    """A news agent asked about mail says what it needs to read and asks; Allow gives only that
    read (re-checked, never the model's say-so) and it answers. Never a write."""
    client, auth, runtime, coordinator = planning
    crew = news_crew(client, auth, runtime, name="Morning News")
    seen = sorter(
        runtime,
        {
            "kind": "access",
            "needs": ["google:gmail:read", "google:gmail:send", "made:up"],
            "ack": "I'd need to read your Gmail to find that. Allow it?",
        },
    )
    item = client.post(
        f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": "any mail from my professor?"}
    ).json()
    assert "NEEDS TO READ" in seen[-1][0] and "google:gmail:read" in seen[-1][0]
    assert item["kind"] == "access" and item["needs"] == ["google:gmail:read"]  # no send
    with runtime.factory() as session:
        assert "google:gmail:read" not in session.get(CrewInstance, crew).permissions
    # Google not connected for it: nothing changes; the room offers to connect.
    runtime.planner.google.status = lambda: {"capabilities": []}
    first = client.post(f"/api/v1/crew/{crew}/asks/{item['id']}/allow", headers=auth).json()
    assert first == {"connect": ["gmail:read"]}
    with runtime.factory() as session:
        assert "google:gmail:read" not in session.get(CrewInstance, crew).permissions
    runtime.planner.google.status = lambda: {"capabilities": ["gmail:read"]}
    answered = client.post(f"/api/v1/crew/{crew}/asks/{item['id']}/allow", headers=auth).json()
    assert answered["kind"] == "run" and answered["question"] == "any mail from my professor?"
    with runtime.factory() as session:
        permissions = session.get(CrewInstance, crew).permissions
        assert "google:gmail:read" in permissions
        assert not any(p.endswith((":send", ":write", ":modify")) for p in permissions)
    shown = client.get(f"/api/v1/crew/{crew}/asks", headers=auth).json()
    assert next(i for i in shown if i["id"] == item["id"])["allowed"] is True


def test_asking_to_read_emails_also_asks_to_see_the_inbox_it_finds_them_in(planning):
    """Live, an agent asked only for email contents; Mavo finds a message in the inbox list
    first, so that read comes with it."""
    client, auth, runtime, coordinator = planning
    crew = news_crew(client, auth, runtime, name="Evening News")
    sorter(runtime, {"kind": "access", "needs": ["google:gmail:body"], "ack": "Allow it?"})
    item = client.post(
        f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": "mail from my professor?"}
    ).json()
    assert item["needs"] == ["google:gmail:read", "google:gmail:body"]


def test_yes_send_my_resume_answers_its_last_update_with_the_saved_files_in_view(
    planning, tmp_path, monkeypatch
):
    """ "yes send my resume" was refused ("I can't send your resume"), then met with "where is
    it?" though it was saved: the agent's chat saw neither what it last said nor the files.
    Now it sees both, and the run it starts carries what the "yes" answers."""
    import mavo.knowledge_files as knowledge_files
    from mavo.crew_composition import set_composition
    from mavo.database import ReminderEvent, utcnow
    from tests.test_crew_v2 import composition, spec

    client, auth, runtime, _ = planning
    crew = news_crew(client, auth, runtime, name="Mail Reply Desk")
    monkeypatch.setattr(knowledge_files, "ACTIVE", tmp_path)
    saved = knowledge_files.add(tmp_path, "Resume-1.pdf", b"%PDF-1.4 fake")
    knowledge_files.describe(tmp_path, saved["id"], "This is my resume")
    update = "YugaYatra Retail asks for your updated resume. Tell me if you want me to reply."
    with runtime.factory() as session:
        owner = session.get(CrewInstance, crew)
        set_composition(session, owner, composition(spec("reader")))
        owner.permissions = [*owner.permissions, "google:gmail:send"]
        now = utcnow()
        session.add(
            ReminderEvent(
                crew_id=crew,
                crew_name=owner.name,
                kind="crew_update",
                message=update,
                scheduled_for=now,
                local_date=now.date().isoformat(),
                status="dismissed",
                deduplication_key="u1",
            )
        )
        session.commit()
    seen = sorter(runtime, {"kind": "run", "ack": "On it: replying with your resume."})
    asked = "yes send my resume"
    response = client.post(f"/api/v1/crew/{crew}/asks", headers=auth, json={"question": asked})
    assert response.status_code == 200, response.text
    system, _ = seen[-1]
    assert "AN ANSWER TO YOUR LAST UPDATE" in system
    assert "Resume-1.pdf: This is my resume" in system
    with runtime.factory() as session:
        request = session.get(CrewInstance, crew).observation["direct_requests"][-1]
    assert request["text"] == asked and request["about"] == update
