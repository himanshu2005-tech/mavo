"""One-time tasks as one loop of actions (action_loop.py): the model picks each action, says
what it is doing in text_to_user, and finds actions it was not shown with discover_actions."""

import json

import pytest

from mavo.action_loop import LOOP, Turn, as_loop, catalog, discover, loop_mode, system_prompt
from mavo.database import TaskRun, WorkspaceSetting
from mavo.task_plan import TaskPlan
from tests.test_actions import action_env  # noqa: F401
from tests.test_tasks import plan, setup, start, step, wait


def test_the_model_sees_every_action_in_full_and_short_and_finds_by_words_if_it_asks():
    """A Notion step's instructions were 75,000 characters, 58,000 of them six tools: every
    action now fits, each in a few short lines, so the model sees all it can do at once."""
    prompt = system_prompt()
    assert len(prompt) < 40000
    for name in ("browser.search", "browser.click", "browser.wait", "terminal.run",
                 "gmail.send", "notion.create_page", "files.write"):
        assert f"\n{name} (" in prompt  # in full, with its arguments
    assert "text_to_user" in prompt and '"actions": [' in prompt
    # An agent sees only its own.
    own = system_prompt({"browser.search", "browser.fetch"}, agent="Reader")
    assert "browser.search (" in own and "terminal.run" not in own
    assert "helper.ask" not in catalog() and "gmail.search" in catalog()

    def top(need, n=4):
        return [e.name for e in discover(need)][:n]

    assert "notion.create_page" in top("add rows to a notion database")
    assert top("send an email reply")[0] == "gmail.send"
    assert "gmail.search" in top("find emails from my college")
    assert "calendar.search" in top("what is on my calendar next week")
    assert top("add a todo")[0] == "tasks.create"
    assert "files.write" in top("save a file to my documents folder")
    assert [e.name for e in discover("", ["gmail.send", "nope"])] == ["gmail.send"]
    # Two apps in one ask find both, and words like "for" and "this" find nothing.
    assert {"tasks.create", "user.remind"} <= set(
        top("create a Google task with a due date and set a reminder", 6)
    )
    assert {"gmail.search", "notion.create_page"} <= set(
        top("search my email and make a notion page", 6)
    )
    assert top("check the weather and remind me", 2) == ["weather.forecast", "user.remind"]
    assert [e.name for e in discover("weather forecast for Chennai this weekend")] == [
        "weather.forecast"
    ]


def test_small_slips_in_a_reply_are_put_right_and_a_reply_with_no_action_is_refused():
    fenced = Turn('```json\n{"text_to_user": "Reading it", "action": "browser.fetch", '
                  '"arguments": {"url": "https://a.example"}}\n```')
    assert fenced.action == "browser.fetch" and fenced.args == {"url": "https://a.example"}
    assert fenced.text_to_user == "Reading it"
    inner = '{"action": "finish", "args": {"answer": "x"}}'
    wrapped = Turn(json.dumps({"version": 1, "text": inner}))
    assert wrapped.action == "finish"
    for bad in ("no json here", '{"text_to_user": "hi"}', '{"action": "x", "args": [1]}'):
        with pytest.raises(ValueError):
            Turn(bad)


def loop_plan():
    return as_loop(TaskPlan.model_validate(plan(step("a"), step("b", uses=["a"]))))


def test_a_chat_task_is_one_loop_unless_the_person_chose_step_plans(client, auth):
    runtime = setup(client, auth)
    one = loop_plan()
    assert [(s.kind, s.automation) for s in one.steps] == [("automation", LOOP)]
    with runtime.factory() as session:
        assert loop_mode(session)
        session.add(WorkspaceSetting(key="one-time-mode", value={"mode": "plan"}))
        session.commit()
        assert not loop_mode(session)
        made = runtime.task_runner.prepare(
            session, TaskPlan.model_validate(plan(step("a"))), "hi", from_chat=True
        )
        assert [s["id"] for s in made.steps] == ["a"]
    # Work for the person's own Crews keeps its steps.
    crewed = TaskPlan.model_validate(plan(step("a", "crew", crew_id="c1")))
    assert as_loop(crewed) is crewed


def test_each_action_is_shown_with_what_the_model_said_it_is_doing(client, auth):
    runtime = setup(client, auth)
    replies = [
        {"text_to_user": "Finding how to set a reminder", "action": "discover_actions",
         "args": {"need": "remind me"}},
        {"text_to_user": "Trying a made-up action", "action": "notes.fly", "args": {}},
        "this is not JSON",
        {"text_to_user": "Reading the official page", "action": "browser.fetch",
         "args": {"url": "https://iimcat.ac.in/"}},
        {"text_to_user": "Writing up the answer", "action": "finish",
         "args": {"answer": "Syllabus: \\textbf{3 sections}"}},
    ]
    seen = []

    async def chat(provider, model, messages, system, credential_id=None):
        seen.append(messages[-1]["content"])
        reply = replies.pop(0)
        return reply if isinstance(reply, str) else json.dumps(reply)

    runtime.router.chat = chat
    asked = []

    def propose(draft, crew_id, generation, key):
        asked.append((draft.operation, draft.arguments, draft.run_text))
        return {"id": "a1", "status": "pending"}

    async def maybe_execute(action_id):
        return {"status": "completed", "result": {"text": "VARC, DILR and QA"}}

    runtime.actions.propose = propose
    runtime.actions.maybe_execute = maybe_execute
    run_id = start(client, auth, loop_plan().model_dump(mode="json"))
    done = wait(client, auth, run_id)
    assert done["status"] == "done", done
    assert "3 sections" in done["result"]
    # The model saw: the arguments of what it found, a missing action named, how to reply, and
    # the page it read.
    assert "user.remind" in seen[1] and "message" in seen[1]
    assert "There is no action named notes.fly" in seen[2]
    assert "could not be used" in seen[3]
    assert "RESULT of browser.fetch" in seen[4] and "VARC, DILR and QA" in seen[4]
    fetched = ("browser.fetch", {"url": "https://iimcat.ac.in/"}, "Reading the official page")
    assert asked == [fetched]
    with runtime.factory() as session:
        run = session.get(TaskRun, run_id)
        lines = [(t["text"], t["outcome"]) for t in run.steps[0]["thinking"]]
        assert run.used_calls == 5
    assert lines == [
        ("Finding how to set a reminder", "done"),
        ("Trying a made-up action", "failed"),
        ("Reading the official page", "done"),
    ]


def test_a_google_read_keeps_only_what_a_model_uses():
    from mavo.action_loop import compact

    found = {
        "connection": {"subject": "1"}, "operation": "gmail.search", "untrusted_data": True,
        "count": 1, "next_page_token": "t", "effective_window": {"after": "a", "before": "b"},
        "items": [{"id": "m1", "sender": "A <a@x.in>", "to": "me@x.in", "subject": "Hi",
                   "internal_date": "1", "labels": ["INBOX", "UNREAD", "CATEGORY_UPDATES"]}],
    }
    assert compact(found) == {
        "count": 1, "next_page_token": "t", "effective_window": {"after": "a", "before": "b"},
        "items": [{"id": "m1", "sender": "A <a@x.in>", "subject": "Hi",
                   "labels": ["UNREAD", "CATEGORY_UPDATES"]}],
    }


def test_reading_a_page_is_given_with_the_rule_it_follows(client, auth):
    """Reading a page follows the rule for opening pages: given alone, a loop's page read was
    refused as "disabled for this task"."""
    from mavo.database import CrewInstance

    runtime = setup(client, auth)
    crew_id, _ = runtime.task_runner.one_time_access("r" * 36, None)
    assert runtime.task_runner.grant_now(crew_id, "browser.fetch")
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        rule = runtime.actions.rules.read(session, "browser.fetch", crew_id)
        assert rule["enabled"] and "action:browser.open" in crew.permissions


def test_an_action_shows_its_limits_and_not_an_apps_own_bookkeeping():
    from mavo.action_loop import arguments

    assert "limit (integer, at least 1, at most 20)" in arguments("gmail.search")
    assert "at (string)" in arguments("user.remind")


def test_a_forecast_says_the_sky_in_words_and_not_where_the_person_is():
    from mavo.action_sources import in_words

    told = in_words({"latitude": 13.1, "longitude": 80.3, "location": "Chennai",
                     "forecast": [{"date": "2026-12-12", "weather_code": 63}]})
    assert told == {"location": "Chennai", "forecast": [{"date": "2026-12-12", "sky": "rain"}]}


def test_an_agent_works_in_the_loop_with_only_its_own_actions_and_every_check(
    action_env, monkeypatch
):
    """A solo agent's think and do are one loop: gathered by code first, then its own actions,
    each change through the checks Mavo makes for agents (a busy time is refused and told)."""
    from datetime import timedelta

    from sqlalchemy import select

    import mavo.action_loop as action_loop
    from mavo.database import ActionRequest
    from tests.test_three_stage import BUSY, FREE, run

    monkeypatch.setattr(action_loop, "AGENT_LOOP", True)
    seen = []

    def at(when):
        return {"summary": "Interview", "start": when.isoformat(),
                "end": (when + timedelta(minutes=45)).isoformat()}

    replies = [
        {"text_to_user": "Booking the interview", "action": "calendar.create", "args": at(BUSY)},
        {"text_to_user": "Booking a free time", "action": "calendar.create", "args": at(FREE)},
        {"text_to_user": "Saving it in Notion", "action": "notion.create_page",
         "args": {"pages": []}},
        {"text_to_user": "Done", "action": "finish",
         "args": {"answer": "Booked \\textbf{Interview} tomorrow."}},
    ]

    async def chat(provider, model, messages, system=None, credential_id=None):
        seen.append((system or "", messages[-1]["content"]))
        return json.dumps(replies[len(seen) - 1])

    result, runtime, crew_id = run(action_env, chat)
    assert result["status"] in {"done", "needs_you"}, result
    system, first = seen[0]
    assert "one of the person's Mavo agents" in system and "== calendar" in system
    assert "notion" not in system.split("ACTIONS (every one")[1].split("RULES")[0]
    assert "Team planning" in first  # gathered by code before the loop
    assert "NOT DONE" in seen[1][1]  # the busy time, refused by Mavo's own check
    assert "DONE: Done:" in seen[2][1]
    assert "IT GAVE BACK" in seen[2][1]  # what it made (its id), to link or change it later
    assert "not one of your actions" in seen[3][1]
    steps = {s["id"]: s for s in result["steps"]}
    assert set(steps) >= {"get_calendar", "work"} and "think" not in steps
    lines = [t for t in steps["work"]["thinking"] if t.get("tool") == "action"]
    # One line each, in the agent's own words: the refused one, then the one Mavo made.
    assert [(t["text"], t["outcome"]) for t in lines][:2] == [
        ("Booking the interview", "failed"), ("Booking a free time", "done")
    ]
    assert "Booked" in result["result"]
    # Its report is what it ran, in action tags, then finish with its answer.
    report = str(result["result"])
    # What Mavo read for it comes first, then what it ran.
    assert report.startswith('calendar.read {"window": ')
    assert "\n→ 1 event\n" in report
    assert '\ncalendar.create {"summary": "Interview", "start": ' in report
    assert "\n→ failed: " in report  # the busy time, refused, said as it was
    assert "notion.create_page" in report
    assert report.endswith("\nfinish\nBooked Interview tomorrow.")  # no LaTeX left
    with runtime.factory() as session:
        made = session.scalars(select(ActionRequest)).all()
        assert [(r.operation, r.status) for r in made] == [("calendar.create", "completed")]


def test_an_agent_with_nothing_new_makes_no_model_call(action_env, monkeypatch):
    import mavo.action_loop as action_loop
    from tests.test_three_stage import run

    monkeypatch.setattr(action_loop, "AGENT_LOOP", True)
    calls = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        calls.append(1)
        return "{}"

    result, _, _ = run(
        action_env, chat, actions=(), permissions=["model:invoke", "google:gmail:read"]
    )
    assert result["status"] == "done" and calls == []


def test_a_team_member_works_in_the_loop_with_its_own_access_and_its_teammates_work(
    action_env, monkeypatch
):
    """Each team member is its own loop: the team's goal, its own part, what its teammate
    handed it, only its own actions, and its changes made with its own access."""
    from datetime import timedelta
    from unittest.mock import AsyncMock

    from sqlalchemy import select

    import mavo.action_loop as action_loop
    from mavo.crew_composition import dispatch, set_composition
    from mavo.database import ActionRequest, CrewAgent
    from tests.test_crew_v2 import composition, seed, spec
    from tests.test_three_stage import FREE

    monkeypatch.setattr(action_loop, "AGENT_LOOP", True)
    client, auth, _, _ = action_env
    runtime = client.app.state.crew_runtime
    runtime.google_pool.read = AsyncMock(return_value={"items": []})
    when = {
        "summary": "Interview",
        "start": FREE.isoformat(),
        "end": (FREE + timedelta(minutes=45)).isoformat(),
    }
    replies = {
        "Finder": [
            {"text_to_user": "Handing on the slot", "action": "finish",
             "args": {"answer": f"The interview slot is {FREE.isoformat()}."}},
        ],
        "Booker": [
            {"text_to_user": "Emailing them", "action": "gmail.send",
             "args": {"to": "a@b.com", "subject": "x", "body": "y"}},
            {"text_to_user": "Booking the slot", "action": "calendar.create", "args": when},
            {"text_to_user": "Done", "action": "finish", "args": {"answer": "Booked it."}},
        ],
    }
    seen = []

    async def chat(provider, model, messages, system=None, credential_id=None):
        who = "Booker" if "YOU ARE Booker" in messages[0]["content"] else "Finder"
        seen.append((who, system or "", messages[0]["content"], messages[-1]["content"]))
        return json.dumps(replies[who].pop(0))

    runtime.router.chat = chat
    with runtime.factory() as session:
        crew = seed(session)
        crew.permissions = ["model:invoke", "google:calendar:read", "google:calendar:write"]
        set_composition(
            session,
            crew,
            composition(
                spec("finder"),
                spec(
                    "booker",
                    depends_on=["finder"],
                    capabilities=["google:calendar:read", "google:calendar:write"],
                    actions=["calendar.create"],
                ),
            ),
        )
        runtime.actions.rules.inherit_requested(session, crew, ["calendar.create"])
        crew_id = crew.id
        session.commit()
    client.portal.call(dispatch, runtime, crew_id)
    with runtime.factory() as session:
        run_id = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == crew_id))
    result = wait(client, auth, run_id)
    assert result["status"] == "done", result
    finder = [s for s in seen if s[0] == "Finder"]
    booker = [s for s in seen if s[0] == "Booker"]
    assert len(finder) == 1 and len(booker) == 3
    assert "THE TEAM'S GOAL" in finder[0][2] and "== calendar" not in finder[0][1]
    assert "== calendar" in booker[0][1]
    assert "The interview slot is" in booker[0][2]  # what its teammate handed it
    # Only the answer is handed on, never the teammate's own action log.
    handed = booker[0][2].split("WHAT YOUR TEAMMATES HANDED YOU")[1]
    assert "→ " not in handed and "\nfinish\n" not in handed
    assert "not one of your actions" in booker[1][3]
    assert "DONE" in booker[2][3]
    assert "Booked it." in result["result"]
    with runtime.factory() as session:
        member = session.scalar(select(CrewAgent).where(CrewAgent.key == "booker"))
        made = session.scalars(select(ActionRequest)).all()
        assert [(r.operation, r.status, r.crew_id) for r in made] == [
            ("calendar.create", "completed", member.worker_id)
        ]


def test_a_change_waiting_for_the_person_reaches_them_with_approve_on_it(client, auth):
    """An email a one-time task waits to send is shown at once, on an alert with the change on
    it: a task waited on an OK the person had no button for. Earlier results stay whole."""
    import threading
    import time

    from mavo.database import ActionRequest, ReminderEvent
    from mavo.google_actions import view

    runtime = setup(client, auth)
    page = "Semester I: SGPA 8.1. " + "x" * 2000
    replies = [
        {"text_to_user": "Reading the marksheet", "action": "browser.fetch",
         "args": {"url": "https://example.com/s1"}},
        {"text_to_user": "Reading the next marksheet", "action": "browser.fetch",
         "args": {"url": "https://example.com/s2"}},
        {"text_to_user": "Sending the marks", "action": "gmail.send",
         "args": {"to": "a@example.com", "subject": "Marks", "body": "SGPA 8.1"}},
        {"text_to_user": "Done", "action": "finish", "args": {"answer": "Sent."}},
    ]
    seen = []

    async def chat(provider, model, messages, system, credential_id=None):
        seen.append(json.dumps(messages))
        return json.dumps(replies.pop(0))

    runtime.router.chat = chat

    def propose(draft, crew_id, generation, key):
        with runtime.factory() as session:
            row = ActionRequest(
                operation=draft.operation, arguments=draft.arguments, status="pending",
                fingerprint=key, source="user", account_subject="me",
            )
            session.add(row)
            session.commit()
            return view(row)

    async def maybe_execute(action_id):
        with runtime.factory() as session:
            row = session.get(ActionRequest, action_id)
            if row.operation != "gmail.send":
                row.status, row.result = "completed", {"text": page}
                session.commit()
            return view(row)

    runtime.actions.propose = propose
    runtime.actions.maybe_execute = maybe_execute
    run_id = start(client, auth, loop_plan().model_dump(mode="json"))
    shown = {}

    def person():
        for _ in range(200):
            alerts = client.get("/api/v1/reminders", headers=auth).json()
            waiting = [a for a in alerts if a.get("waiting")]
            if waiting:
                shown["alert"] = waiting[0]
                with runtime.factory() as session:
                    row = session.get(ActionRequest, waiting[0]["waiting"][0])
                    row.status, row.result = "completed", {"id": "m1"}
                    session.commit()
                return
            time.sleep(0.1)

    approving = threading.Thread(target=person)
    approving.start()
    done = wait(client, auth, run_id)
    approving.join()
    assert done["status"] == "done", done
    assert shown["alert"]["message"] == "Approve or decline: Sending the marks"
    assert "older result, shortened" not in seen[-1]  # the first marksheet is still whole
    with runtime.factory() as session:
        sent = session.query(ActionRequest).filter_by(operation="gmail.send").one()
        assert shown["alert"]["waiting"] == [sent.id]
        ok = session.query(ReminderEvent).filter_by(message="Approve or decline: Sending the marks")
        assert ok.one().status == "dismissed"  # answered: it leaves the desktop


def test_thinking_and_why_are_shown_to_the_person(client, auth):
    """Everything the model does is an action the person sees: its thinking (think) and, on any
    action, a line on why."""
    runtime = setup(client, auth)
    replies = [
        {"text_to_user": "Planning", "action": "think",
         "args": {"thought": "Read the page, then answer."}},
        {"text_to_user": "Reading the page", "why": "It is the official source",
         "action": "browser.fetch", "args": {"url": "https://iimcat.ac.in/"}},
        {"text_to_user": "Done", "action": "finish", "args": {"answer": "Three sections."}},
    ]
    seen = []

    async def chat(provider, model, messages, system, credential_id=None):
        seen.append((system, messages[-1]["content"]))
        return json.dumps(replies.pop(0))

    runtime.router.chat = chat
    runtime.actions.propose = lambda draft, crew_id, generation, key: {"id": "a1"}

    async def maybe_execute(action_id):
        return {"status": "completed", "result": {"text": "VARC, DILR and QA"}}

    runtime.actions.maybe_execute = maybe_execute
    run_id = start(client, auth, loop_plan().model_dump(mode="json"))
    assert wait(client, auth, run_id)["status"] == "done"
    assert "think: plan or decide" in seen[0][0] and '"why"' in seen[0][0]
    assert "Noted" in seen[1][1]
    with runtime.factory() as session:
        lines = session.get(TaskRun, run_id).steps[0]["thinking"]
    assert lines[0]["op"] == "think" and lines[0]["thought"] == "Read the page, then answer."
    assert lines[1]["why"] == "It is the official source"


def test_everyday_words_find_the_action_that_does_it():
    """ "Install a python package" found no command, "make a chart" found Notion first and
    "attach a file to an email" found no email: each action has the words people use for it."""
    from mavo.action_loop import discover

    first = {
        "install a python package": "terminal.run",
        "run a python script to plot a graph": "terminal.run",
        "make a chart picture of my marks": "terminal.run",
        "read my saved marksheet pdf": "files.read",
        "attach a file to an email": "gmail.send",
        "remind me at 7": "user.remind",
        "what is the weather": "weather.forecast",
    }
    for need, action in first.items():
        assert discover(need)[0].name == action, (need, [e.name for e in discover(need)])


def test_each_action_line_says_what_came_back_in_a_few_plain_words():
    from mavo.action_loop import plain_result

    assert plain_result("gmail.search", '{"count": 14, "items": []}', "done") == "14 emails"
    assert plain_result("calendar.search", '{"items": [{}]}', "done") == "1 event"
    assert plain_result("gmail.get", '{"items": [{}]}', "done") == "Read it"  # not "1 email"
    assert plain_result("tasks.create", 'DONE: {"id": "x"}', "done") == "Added"
    assert plain_result("weather.forecast", '{"days": []}', "done") == "Got it"
    assert plain_result("gmail.send", "anything", "waiting") == "Waiting for your OK"
    busy = "NOT DONE: you're busy then. Pick another"
    assert plain_result("calendar.create", busy, "failed") == "You're busy then."
    assert plain_result("discover_actions", "gmail.search (reads only): ...", "done") == ""


def test_a_commands_line_says_what_it_printed_or_that_it_failed():
    from mavo.action_loop import plain_result

    ok = 'DONE: {"stdout": "False\\r\\n", "exit_code": 0, "timed_out": false}'
    assert plain_result("terminal.run", ok, "done") == "False"
    bad = 'DONE: {"stdout": "", "stderr": "Access denied", "exit_code": 1, "timed_out": false}'
    assert plain_result("terminal.run", bad, "done") == "Failed (exit 1): Access denied"
    quiet = 'DONE: {"stdout": "", "exit_code": 0, "timed_out": false}'
    assert plain_result("terminal.run", quiet, "done") == "Ran, no output"


def test_a_timeout_says_it_ran_out_of_time_not_that_the_connection_failed():
    from mavo.tasks import TaskRunner

    assert TaskRunner.explain(TimeoutError()) == "It ran out of time before it finished."


def test_the_safety_check_counts_verifying_an_install_as_part_of_the_job():
    from mavo.terminal_safety import REVIEW

    assert "verifying an install IS part of installing" in REVIEW
    assert "only part of the job still fits it" in REVIEW


def test_time_spent_waiting_for_the_persons_ok_is_not_the_tasks_own_time(monkeypatch):
    import asyncio
    import contextlib
    from types import SimpleNamespace

    import mavo.google_actions as google_actions
    from mavo.action_loop import ActionLoop

    real_sleep = asyncio.sleep
    answered = {"after": 3}

    async def quick(_seconds):
        answered["after"] -= 1
        await real_sleep(0.02)

    monkeypatch.setattr("mavo.action_loop.asyncio.sleep", quick)
    monkeypatch.setattr(google_actions, "view", lambda row: {"status": row.status})

    class Session:
        def get(self, _model, _id):
            return SimpleNamespace(status="pending" if answered["after"] > 0 else "completed")

    runner = SimpleNamespace(
        status_of=lambda _id: "running", factory=lambda: contextlib.nullcontext(Session())
    )
    loop = ActionLoop.__new__(ActionLoop)
    loop.runner, loop.run_id, loop.waited = runner, "run-1", 0.0
    outcome = asyncio.run(loop.wait_for_ok("action-1"))
    assert outcome == {"status": "completed"}
    assert loop.waited >= 0.05  # counted as waiting, so the task's own clock leaves it out


@pytest.mark.parametrize(
    "reply",
    [
        '{"text_to_user": "Installing", "action": "terminal.run", "args": {"shell": "winget"}}',
        '{"text_to_user": "Installing", "tool": "terminal.run", "args": {"shell": "winget"}}',
        '{"name": "terminal.run", "arguments": "{\\"shell\\": \\"winget\\"}"}',
        '{"tool_calls": [{"function": {"name": "terminal.run", '
        '"arguments": {"shell": "winget"}}}]}',
        '{"action": {"name": "terminal.run", "args": {"shell": "winget"}}, "text_to_user": "x"}',
        '{"terminal.run": {"shell": "winget"}}',
        '[{"action": "terminal.run", "parameters": {"shell": "winget"}}]',
        '{"actions": [{"action": "terminal.run", "input": {"shell": "winget"}}]}',
        'Sure.\n{"plan": "install"}\n{"action": "terminal.run", "args": {"shell": "winget"}}',
        '{"text": "{\\"action\\": \\"terminal.run\\", \\"args\\": {\\"shell\\": \\"winget\\"}}"}',
    ],
)
def test_a_reply_naming_its_action_in_any_common_shape_is_read(reply):
    from mavo.action_loop import Turn

    turn = Turn(reply)
    assert turn.action == "terminal.run"
    assert turn.args == {"shell": "winget"}


def test_an_answer_with_no_action_is_read_as_finishing():
    from mavo.action_loop import Turn

    turn = Turn('{"text_to_user": "Done", "answer": "Zoom is installed."}')
    assert turn.action == "finish" and turn.args == {"answer": "Zoom is installed."}


def test_a_reply_with_no_action_and_no_answer_is_still_refused():
    from mavo.action_loop import Turn

    with pytest.raises(ValueError, match="names no"):
        Turn('{"text_to_user": "Thinking about it", "plan": "install zoom"}')
    with pytest.raises(ValueError, match="no JSON"):
        Turn("I will install Zoom now.")


def test_a_command_line_written_under_command_or_cmd_runs_as_a_shell_command():
    from mavo.desktop_actions import TerminalArgs

    assert TerminalArgs.model_validate(
        {"command": "winget search Zoom", "folder": "C:/x"}
    ).shell == "winget search Zoom"
    assert TerminalArgs.model_validate({"cmd": "dir", "folder": "C:/x"}).shell == "dir"
    ready = TerminalArgs.model_validate({"command": "git.status", "folder": "C:/x"})
    assert ready.command == "git.status" and ready.shell is None


def test_arguments_that_do_not_fit_come_back_with_the_actions_real_arguments():
    from mavo.action_loop import misfit

    said = misfit("terminal.run", "cmd: Extra inputs are not permitted")
    assert "cmd: Extra inputs" in said
    assert "- shell (string" in said and "install an app" in said


def test_the_action_list_says_what_the_terminal_is_for():
    from mavo.action_loop import index

    line = next(x for x in index().splitlines() if x.startswith("- terminal:"))
    assert "install" in line and "winget" in line


def test_a_running_one_time_tasks_browser_is_not_closed_as_idle(tmp_path):
    from types import SimpleNamespace

    from mavo.crew_workers import one_time_task_running

    runs = {"r1": SimpleNamespace(status="running"), "r2": SimpleNamespace(status="done")}
    busy: list[str] = []
    session = SimpleNamespace(
        get=lambda _model, key: runs.get(key), scalar=lambda _query: busy[0] if busy else None
    )
    holder = lambda run: SimpleNamespace(  # noqa: E731
        configuration_plan={"task_run_id": run, "one_time_access": True}
    )
    assert one_time_task_running(session, holder("r1"))
    assert not one_time_task_running(session, holder("r2"))
    assert not one_time_task_running(session, holder("gone"))
    # An agent (a team's members share its browser) keeps it while one of its runs is going:
    # a member's page was closed between its open and its read during Run now.
    agent = SimpleNamespace(id="a1", configuration_plan={})
    assert not one_time_task_running(session, agent)
    busy.append("run-1")
    assert one_time_task_running(session, agent)


def test_a_turn_can_run_a_sequence_of_actions_and_it_stops_at_the_first_failure(client, auth):
    runtime = setup(client, auth)
    replies = [
        {"actions": [
            {"text_to_user": "Opening the page", "action": "browser.fetch",
             "args": {"url": "https://example.com/a"}},
            {"text_to_user": "Opening the second page", "action": "browser.fetch",
             "args": {"url": "https://example.com/b"}},
        ]},
        [
            {"text_to_user": "Opening a broken page", "action": "browser.fetch",
             "args": {"url": "https://example.com/broken"}},
            {"text_to_user": "Never run", "action": "browser.fetch",
             "args": {"url": "https://example.com/c"}},
        ],
        {"actions": [
            {"text_to_user": "One more", "action": "browser.fetch",
             "args": {"url": "https://example.com/d"}},
            {"action": "finish", "args": {"answer": "too early"}},
        ]},
        {"action": "finish", "args": {"answer": "Pages: \\textbf{read}"}},
    ]
    seen = []

    async def chat(provider, model, messages, system, credential_id=None):
        seen.append(messages[-1]["content"])
        return json.dumps(replies.pop(0))

    runtime.router.chat = chat
    asked, keys = [], []

    def propose(draft, crew_id, generation, key):
        asked.append(draft.arguments["url"])
        keys.append(key)
        return {"id": f"a{len(asked)}", "status": "pending"}

    async def maybe_execute(action_id):
        if asked[-1].endswith("broken"):
            return {"status": "failed", "error": "The page could not be read"}
        return {"status": "completed", "result": {"text": f"page {asked[-1][-1]}"}}

    runtime.actions.propose = propose
    runtime.actions.maybe_execute = maybe_execute
    run_id = start(client, auth, loop_plan().model_dump(mode="json"))
    done = wait(client, auth, run_id)
    assert done["status"] == "done", done
    # Both ran from one reply and both results came back together.
    assert "page a" in seen[1] and "page b" in seen[1] and "(2 of 2)" in seen[1]
    # The failure stopped the sequence: the action after it never ran.
    assert "https://example.com/c" not in asked
    assert "Stopped here: this action failed, so the 1 after it did not run" in seen[2]
    # finish in a sequence waits for the results.
    assert "page d" in seen[3] and "finish was left out" in seen[3]
    assert asked == [f"https://example.com/{x}" for x in ("a", "b", "broken", "d")]
    assert len(set(keys)) == len(keys)  # each action its own key, never a repeat
    with runtime.factory() as session:
        run = session.get(TaskRun, run_id)
        lines = [(t["text"], t["outcome"]) for t in run.steps[0]["thinking"]]
        assert run.used_calls == 4  # four replies ran five actions
    assert lines == [
        ("Opening the page", "done"),
        ("Opening the second page", "done"),
        ("Opening a broken page", "failed"),
        ("One more", "done"),
    ]
