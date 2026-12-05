"""Found by running sample agents on a real account: a calendar read with no window said, a
GitHub job with nothing to read, and a report claiming a change that was refused."""

from datetime import date
from types import SimpleNamespace

from mavo.recipes import GITHUB_READ_TAGS, available_tags
from mavo.tasks import calendar_window
from mavo.three_stage import assemble


def test_a_calendar_read_says_its_window_and_how_far_each_event_is():
    read = {
        "source": "calendar",
        "count": 2,
        "items": [
            {
                "summary": "Christmas",
                "start": {"date": "2026-12-25"},
                "end": {"date": "2026-12-26"},
            },
            {"summary": "Stand-up", "start": {"dateTime": "2026-12-02T09:00:00+05:30"}},
        ],
    }
    shaped = calendar_window(read, today=date(2026, 12, 1))
    christmas, standup = shaped["items"]
    assert christmas["days_from_today"] == 24 and christmas["when"] == "in 24 days"
    assert standup["when"] == "tomorrow" and standup["day"] == "Wed 02 Dec 2026"
    assert shaped["window"].startswith("Tue 01 Dec 2026 to Thu 31 Dec 2026")
    assert "say that range is free" in shaped["window"]


def test_a_refused_change_leads_the_update_and_the_report_is_marked_as_written_before():
    text = assemble(
        "",
        "A new issue titled 'Mavo test' was created.",
        ["Not done: Create issue: Repository is outside the connection's selected repositories"],
    )
    assert text.startswith("\\textbf{These changes were NOT made:}")
    assert "\\item Create issue: Repository is outside" in text
    assert text.index("NOT made") < text.index("was created")
    assert "Written before the changes ran" in text


def test_an_update_with_every_change_done_is_unchanged():
    text = assemble("", "I'll add the focus block.", ["Added event: Mavo test: focus block"])
    assert text == "I'll add the focus block.\n\nAdded event: Mavo test: focus block"
    assert "NOT made" not in text


def test_connected_github_is_offered_as_something_a_recipe_can_read(client):
    runtime = client.app.state.crew_runtime
    connectors = SimpleNamespace(
        subject=lambda provider: "github:1" if provider == "github" else None, feeds=None
    )
    real = getattr(runtime, "connectors", None)
    runtime.connectors = connectors
    try:
        crew = SimpleNamespace(id=None, permissions=["github:issues:read", "github:pulls:read"])
        reads = available_tags(runtime, crew)["read"]
        assert {"github:issues", "github:pulls"} <= set(reads)
        assert "github:workflows" not in reads  # not granted to this crew
        assert reads["github:issues"] == GITHUB_READ_TAGS["issues"]
    finally:
        runtime.connectors = real


def test_a_misspelled_repository_is_corrected_to_the_connected_one():
    from mavo.crew_planner import connected_repositories

    connected = ["himanshu2005-tech/Outrun", "himanshu2005-tech/cv"]
    assert connected_repositories(["himananshu2005-tech/Outrun"], connected) == [
        "himanshu2005-tech/Outrun"
    ]
    assert connected_repositories(["HIMANSHU2005-TECH/cv"], connected) == ["himanshu2005-tech/cv"]
    assert connected_repositories(["someone-else/project"], connected) == []  # not theirs: out
    assert connected_repositories(["a/b"], []) == ["a/b"]  # nothing to match against: kept


def test_an_agent_granted_github_reads_gets_them_in_its_run(client):
    """A "list my open issues" agent was given only memory to read."""
    from mavo.database import CrewInstance
    from mavo.three_stage import plan_for

    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew = CrewInstance(
            name="Repo check",
            template_id="coding",
            responsibilities="Summarise my repositories.",
            permissions=["model:invoke", "github:issues:read", "github:pulls:read"],
            trigger_type="manual",
            provider="ollama",
            model="test",
        )
        session.add(crew)
        session.flush()
        sources = [s.source for s in plan_for(crew, session, runtime).steps if s.kind == "read"]
    assert {"github:issues", "github:pulls"} <= set(sources)
    assert "github:workflows" not in sources


def test_a_report_put_in_the_actions_list_is_the_message_not_a_missing_action():
    import json

    from mavo.crew_workers import parse_checkpoint

    raw = json.dumps(
        {
            "state": "wait_for_next_review",
            "summary": "Four stories today.",
            "actions": [{"operation": "report", "arguments": {"message": "Four stories today."}}],
        }
    )
    checkpoint = parse_checkpoint(raw, set())
    assert checkpoint.actions == []
    assert "ignored" not in checkpoint.summary


def test_run_now_counts_as_the_person_asking():
    from mavo.tasks import asked_now

    def plan(**context):
        return SimpleNamespace(trigger_context=context)

    assert asked_now(plan(run_now=True))
    assert asked_now(plan(user_request={"text": "latest news"}))
    assert not asked_now(plan(recipe=True))


def test_a_report_action_with_the_real_report_replaces_an_empty_summary_line():
    import json

    from mavo.crew_workers import parse_checkpoint

    stories = "1. Story one, 656 points\n2. Story two, 428 points\n3. Story three, 91 points"
    raw = json.dumps(
        {
            "state": "wait_for_next_review",
            "summary": "Top 5 stories retrieved and formatted.",
            "actions": [{"operation": "report", "arguments": {"message": stories}}],
        }
    )
    checkpoint = parse_checkpoint(raw, set())
    assert checkpoint.summary == stories


def test_new_agents_ask_first_exactly_where_the_person_chose(client, auth):
    from mavo.action_asks import ask_for

    assert client.get("/api/v1/action-asks", headers=auth).json() == {
        "send": True,
        "calendar": False,
        "github": True,
    }
    saved = client.put("/api/v1/action-asks", headers=auth, json={"send": False}).json()
    assert saved["send"] is False
    with client.app.state.crew_runtime.factory() as session:
        assert ask_for(session, "gmail.send") is False
        assert ask_for(session, "calendar.invite") is False  # it emails people too
        assert ask_for(session, "tasks.create") is False
        assert ask_for(session, "github.create_issue") is True
        assert ask_for(session, "calendar.delete") is True  # deleting always asks
        assert ask_for(session, "browser.open") is None  # not one of these choices


def test_a_sender_needs_no_reviewer_agent_when_every_email_waits_for_the_persons_ok():
    import pytest

    from mavo.coordinator_contract import SENDS_WAIT_FOR_OK, quality_gate

    sender = SimpleNamespace(key="self_mail_sender", actions=["gmail.send"], reviews=None)
    # A team that cannot take a reviewer agent (no composition to add one to).
    proposal = SimpleNamespace(composition=SimpleNamespace(agents=[sender]))
    token = SENDS_WAIT_FOR_OK.set(True)
    try:
        quality_gate(proposal)  # the person reviews each email themselves: allowed
    finally:
        SENDS_WAIT_FOR_OK.reset(token)
    with pytest.raises((ValueError, AttributeError)):
        quality_gate(proposal)  # "Just do it": a reviewer agent is still required


def test_a_planner_answer_cut_off_mid_json_is_asked_again_shorter_with_room():
    """ "All the news" from fourteen feeds ran past the reply limit: "No JSON in the reply"."""
    import asyncio

    from mavo.model_router import LONG_REPLY
    from mavo.three_stage import ask

    calls = []

    async def chat(provider, model, messages, system, credential_id=None):
        calls.append((LONG_REPLY.get(), messages[-1]["content"]))
        if len(calls) == 1:
            return '{"report": "1. Story one\n2. Story two\n3. Story thr'  # cut off
        return '{"report": "Top stories: one, two. 278 more.", "actions": []}'

    runner = SimpleNamespace(
        spend=lambda run_id, n: None,
        runtime=SimpleNamespace(router=SimpleNamespace(chat=chat)),
    )
    route = SimpleNamespace(provider="airouter", model="m", credential_id=None)
    decision, _ = asyncio.run(ask(runner, "run", route, "system", "data"))
    assert decision["report"].startswith("Top stories")
    assert [room for room, _ in calls] == [True, True]  # the room of a long reply, both times
    assert "cut off" in calls[1][1] and "keep the report short" in calls[1][1]


def test_a_plan_with_more_written_after_it_is_read_as_the_plan():
    """Core's plan was refused three times over "Extra data": a complete plan, then more text."""
    import pytest

    from mavo.coordinator_contract import _decision_object

    assert _decision_object('{"reply": "Drafted it."}\n{"note": "extra"}') == {
        "reply": "Drafted it."
    }
    assert _decision_object('{"reply": "Drafted it."} Hope that helps!') == {"reply": "Drafted it."}
    with pytest.raises(ValueError):
        _decision_object('{"reply": "cut off')  # broken JSON is still refused


def test_a_dated_free_meeting_is_booked_with_defaults_not_held_for_details():
    """MailFlow Steward was allowed to add events, then held a free Thu 9:00 meeting only to ask
    the sender for its length and link, and the report read as if the person had to confirm."""
    from mavo.three_stage import CHECKER, PLANNER

    planner = " ".join(PLANNER.split())
    assert "add the event now: 30 minutes and the person's time zone" in planner
    assert "Hold an event back only when its day or time is missing" in planner
    assert "they have nothing to do" in planner
    assert "held back for no good reason" in " ".join(CHECKER.split())


def test_a_delete_google_keeps_readable_as_cancelled_or_deleted_counts_as_done():
    """Deleting the burst test's event and task worked, yet both read "Outcome uncertain"."""
    import httpx

    from mavo.google_actions import gone

    assert gone(httpx.Response(200, json={"id": "e", "status": "cancelled"}))
    assert gone(httpx.Response(200, json={"id": "t", "deleted": True}))
    assert not gone(httpx.Response(200, json={"id": "e", "status": "confirmed"}))
    assert not gone(httpx.Response(200, json={"id": "t", "deleted": False}))
    assert not gone(httpx.Response(500, json={"status": "cancelled"}))


def test_a_meeting_with_no_time_is_answered_with_free_times_to_pick():
    """Ravi's "sometime next week" got back a list of questions instead of times to choose."""
    from mavo.three_stage import PLANNER

    planner = " ".join(PLANNER.split())
    assert "offer 2 or 3 specific times that are free on the calendar given" in planner
    assert "do not answer with questions only" in planner
    assert PLANNER.format(job="j", roles="", situation="", lessons="", actions="")  # still formats


def test_the_checker_does_not_turn_offered_times_back_into_questions():
    """MailFlow Steward's checker read "30 minutes, IST" as guessing and had the planner send
    Ravi three questions instead of three times, because the job says "ask for missing details"."""
    from mavo.three_stage import CHECKER, PLANNER

    checker = " ".join(CHECKER.split())
    assert "Offering a few free times for them to pick is asking, not guessing" in checker
    assert "times to pick are the question" in " ".join(PLANNER.split())
    assert CHECKER.format(job="j")


def test_let_me_drive_reads_only_the_page_the_person_opened(client, auth, monkeypatch):
    """The person goes to the page themselves and presses Read: the agent is asked to open that
    exact page, read it once and go nowhere else."""
    from mavo import action_rules, show_me

    seen = []
    import time

    monkeypatch.setattr(action_rules, "DRIVING", {"crew_id": "c1", "name": "Credit Monitor", "started": time.monotonic()})

    async def showing(desktop):
        return [{"url": "https://www.airouter.in/settings/credits", "title": "Credits"}]

    monkeypatch.setattr(show_me, "showing", showing)
    state = client.get("/api/v1/browser/driving", headers=auth).json()["driving"]
    assert state["page"]["title"] == "Credits" and state["name"] == "Credit Monitor"
    assert client.post("/api/v1/crew/other/drive/read", headers=auth).status_code == 404
    from mavo.crew_ask import ShownPage

    page = ShownPage(url="https://www.airouter.in/settings/credits", title="Credits")
    assert page.url.startswith("https://")
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ShownPage(url="file:///C:/secret", title="x")  # only web pages


def test_a_draft_needs_no_write_access_its_actions_do_not_use():
    from mavo.crew_planner import CrewPlanner
    from mavo.schemas import CrewDraft

    draft = CrewDraft.model_validate(
        {
            "template_id": "communication",
            "name": "MailFlow Steward",
            "responsibilities": "Answer meeting requests in my inbox.",
            "trigger_type": "gmail_message",
            "requested_google_resources": ["gmail", "calendar"],
            "requested_google_capabilities": [
                "gmail:read", "gmail:body", "gmail:send", "gmail:modify", "calendar:write",
            ],
            "requested_actions": [{"operation": "gmail.send"}, {"operation": "calendar.create"}],
        }
    )
    needed = CrewPlanner.requirements(draft)
    # Nothing it does changes labels, so gmail:modify is not asked: the card has no switch for it.
    assert "gmail:modify" not in needed
    assert {"gmail:send", "calendar:write", "gmail:read", "gmail:body"} <= needed


def test_an_agent_that_was_on_is_on_again_after_let_me_drive(client, auth, monkeypatch):
    """Opening Mavo's window pauses the agent; ending Let me drive left the Credit Monitor
    stopped, its every-3-hours check off. It goes back as it was, on its own schedule."""
    import time
    from datetime import timedelta

    from mavo import action_rules
    from mavo.database import CrewInstance, utcnow

    factory = client.app.state.crew_runtime.factory
    when = utcnow() + timedelta(hours=2)
    with factory() as session:
        session.add(CrewInstance(
            id="mon", name="Credit Monitor", template_id="operator", responsibilities="x",
            provider="ollama", model="m", status="active", is_running=False,
            runtime_state="stopped", trigger_type="interval", permissions=["model:invoke"],
            configuration_plan={"user_paused": True},
        ))
        session.commit()
    monkeypatch.setattr(action_rules, "DRIVING", {
        "crew_id": "mon", "name": "Credit Monitor", "started": time.monotonic(),
        "was": {"running": True, "next_run_at": when},
    })
    assert client.post("/api/v1/crew/mon/drive/cancel", headers=auth).json() == {"cancelled": True}
    with factory() as session:
        crew = session.get(CrewInstance, "mon")
        assert crew.is_running and crew.runtime_state == "waiting"
        assert not crew.configuration_plan["user_paused"]
        assert abs((crew.next_run_at.replace(tzinfo=None) - when.replace(tzinfo=None)).total_seconds()) < 1
