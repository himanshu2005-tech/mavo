"""Research in rounds: search, read the top pages, take notes, judge, search again for what is
missing; at most a few rounds. Any subject: the fakes here are laptops, visas and an exam."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from mavo.research_loop import (
    JUDGE_SYSTEM,
    NOTES_SYSTEM,
    QUERIES_SYSTEM,
    Findings,
    PageNotes,
    ResearchLoop,
    reply_json,
)


def fake_web(results_per_query=4):
    """Each search finds pages on its own sites; every page says one fact about its query."""
    searched, read = [], []

    async def search(query):
        searched.append(query)
        slug = "-".join(query.split()[:2]).lower()
        return {
            "results": [
                {"title": f"{query} {n}", "url": f"https://{slug}{n}.example/page", "snippet": ""}
                for n in range(results_per_query)
            ]
        }

    async def page(url):
        read.append(url)
        return {"title": url, "view": f"Facts about {url}: price 100."}

    return search, page, searched, read


def model(verdicts, first=("laptop battery life", "best laptops 2026")):
    """A model that plans the given searches, notes one fact per page, and judges in turn."""
    calls = []
    verdicts = list(verdicts)

    async def ask(system, prompt):
        calls.append(system)
        if system == QUERIES_SYSTEM:
            return json.dumps({"searches": list(first)})
        if system == NOTES_SYSTEM:
            url = prompt.split("PAGE ", 1)[1].split(" ", 1)[0]
            return json.dumps({"useful": True, "facts": [f"{url} says price 100"]})
        if system == JUDGE_SYSTEM:
            return json.dumps(verdicts.pop(0))
        raise AssertionError(system)

    return ask, calls


def test_rounds_go_on_until_the_notes_are_enough():
    search, page, searched, read = fake_web()
    ask, calls = model(
        [{"enough": False, "missing": "battery hours", "searches": ["laptop battery hours test"]},
         {"enough": True}]
    )
    shown = []
    found = asyncio.run(ResearchLoop(ask, search, page, shown.append).run("Compare laptops"))
    assert found.rounds == 2 and found.enough and not found.missing
    assert searched == ["laptop battery life", "best laptops 2026", "laptop battery hours test"]
    # Each page once, one per site; notes kept for each with its address.
    assert len(read) == len(set(read)) == len(found.read) == len(found.notes)
    assert all(n.facts and n.url in n.facts[0] for n in found.notes)
    # The person sees each search with its results to open, and each page read.
    searches = [s for s in shown if s.get("tool") == "browser.search"]
    assert len({s["aid"] for s in searches}) == 3  # one line a search, updated in place
    assert searches[0]["links"][0]["url"].startswith("https://")
    # Each page read is ticked on the line of the search that found it, as it is read.
    last = {}
    for line in shown:
        if line.get("aid"):
            last[line["aid"]] = line
    ticked = [link["url"] for card in last.values() for link in card["links"] if link["read"]]
    assert sorted(ticked) == sorted(found.read)
    assert all(
        " read" in card["result"] for card in last.values() if any(x["read"] for x in card["links"])
    )
    assert any(s.get("text", "").startswith("Reading ") for s in shown)
    assert any("Still looking for: battery hours" in s.get("text", "") for s in shown)
    assert calls.count(JUDGE_SYSTEM) == 2


def test_research_ends_after_the_last_round_and_says_what_is_missing():
    search, page, searched, _ = fake_web(2)
    never = [
        {"enough": False, "missing": "visa fees", "searches": [f"visa fees japan try {n}"]}
        for n in range(5)
    ]
    ask, calls = model(never, first=("japan visa rules",))
    found = asyncio.run(ResearchLoop(ask, search, page, rounds=3).run("Visa rules for Japan"))
    assert found.rounds == 3 and not found.enough
    assert found.missing == "visa fees" and "STILL MISSING" in found.text()
    assert len(searched) == 3  # one search a round, never more than the limit of rounds
    assert calls.count(JUDGE_SYSTEM) == 2  # the last round is not judged: it is the last


def test_ten_pages_a_round_at_most_and_a_search_made_once():
    search, page, searched, read = fake_web(results_per_query=8)
    ask, _ = model(
        [{"enough": False, "missing": "more",
          "searches": ["Laptop Battery Life", "laptops battery life", "gaming laptops"]},
         {"enough": True}],
        first=("laptop battery life", "laptop prices", "laptop reviews"),
    )
    found = asyncio.run(ResearchLoop(ask, search, page).run("Compare laptops"))
    assert len(read) == 10 + 8  # ten in round one; the eight of the one new search in round two
    # The same search reworded is not made again.
    assert searched.count("laptop battery life") == 1 and "Laptop Battery Life" not in searched
    assert found.rounds == 2


def test_a_search_engine_that_asks_for_a_rest_does_not_end_with_nothing():
    _, page, _, _ = fake_web()
    asked = []

    async def search(query):
        asked.append(query)
        if len(asked) > 1:
            raise ValueError("The search engine asked Mavo to slow down")
        return {"results": [{"title": "t", "url": "https://one.example/", "snippet": ""}]}

    ask, _ = model([{"enough": True}], first=("a b", "c d", "e f"))
    shown = []
    found = asyncio.run(ResearchLoop(ask, search, page, shown.append, rest=0).run("job"))
    # Waited out and tried once more; still resting, the rest of that round's searches wait.
    assert asked == ["a b", "c d", "c d"]
    assert [n.url for n in found.notes] == ["https://one.example/"]
    assert any("slow down" in s.get("text", "") for s in shown)
    assert not any("browser.fetch" in s.get("text", "") for s in shown)  # words for the person


def test_a_rest_is_waited_out_and_the_search_made_again():
    """Three rounds throttled at once read nothing, and the agent asked whether to search."""
    _, page, _, _ = fake_web()
    asked = []

    async def search(query):
        asked.append(query)
        if len(asked) == 1:
            raise ValueError("The search engine asked Mavo to slow down")
        return {"results": [{"title": "t", "url": f"https://{len(asked)}.example/", "snippet": ""}]}

    ask, _ = model([{"enough": True}], first=("a b",))
    found = asyncio.run(ResearchLoop(ask, search, page, rest=0).run("job"))
    assert asked == ["a b", "a b"] and len(found.notes) == 1


def test_a_model_that_cannot_plan_searches_still_researches_the_job():
    search, page, searched, _ = fake_web()

    async def ask(system, prompt):
        if system == QUERIES_SYSTEM:
            raise RuntimeError("The model wrote no answer twice")
        if system == NOTES_SYSTEM:
            return "not json at all"  # no notes from this page: skipped, not a failure
        return json.dumps({"enough": True})

    found = asyncio.run(ResearchLoop(ask, search, page).run("Find hotel prices in Goa"))
    assert searched == ["Find hotel prices in Goa"] and found.notes == []
    assert "No page had facts" in found.text()


def test_pages_that_cannot_be_read_are_skipped():
    search, _, _, _ = fake_web(3)

    async def page(url):
        if url.startswith("https://laptop-battery0"):
            raise OSError("unreachable")
        return None if url.startswith("https://laptop-battery1") else {"title": "", "view": "x"}

    ask, _ = model([{"enough": True}], first=("laptop battery",))
    found = asyncio.run(ResearchLoop(ask, search, page).run("job"))
    assert [n.url for n in found.notes] == ["https://laptop-battery2.example/page"]


def test_notes_fit_their_room_a_fact_at_a_time():
    found = Findings(
        notes=[
            PageNotes(
                f"https://s{n}.example/", f"Site {n}", [f"fact {n}-{k} " * 5 for k in range(10)]
            )
            for n in range(40)
        ],
        searched=["q"], read=["x"] * 40, rounds=2,
    )
    text = found.text(room=3000)
    assert len(text) <= 3000 and text.startswith("RESEARCH NOTES (40 pages read in 2 rounds")
    assert "fact 0-0" in text and "[40]" not in text  # what fits, whole facts only


@pytest.mark.parametrize(
    "raw,expected",
    [
        ('{"searches": ["a"]}', {"searches": ["a"]}),
        ('Thinking...\n```json\n{"enough": true}\n```', {"enough": True}),
        ('{"version": 1, "text": "{\\"enough\\": false}"}', {"enough": False}),
        ("no json", {}),
    ],
)
def test_the_json_in_a_reply_is_read(raw, expected):
    assert reply_json(raw) == expected


def test_which_steps_research_in_rounds():
    from types import SimpleNamespace

    from mavo.tasks import TaskRunner

    def step(actions, google=()):
        return SimpleNamespace(kind="agent", actions=actions, google=list(google))

    assert TaskRunner.researches(step(["browser.search", "browser.fetch"]))
    assert TaskRunner.researches(step(["browser.search", "browser.fetch", "notion.create_page"]))
    # The browser on a page, the person's mail, or no search: the agent works as before.
    assert not TaskRunner.researches(step(["browser.search", "browser.fetch", "browser.open"]))
    assert not TaskRunner.researches(step(["browser.search", "browser.fetch", "browser.click"]))
    assert not TaskRunner.researches(step(["browser.search", "browser.fetch"], google=["gmail"]))
    assert not TaskRunner.researches(step(["browser.fetch"]))


def test_a_research_step_hands_its_notes_to_its_job(monkeypatch):
    """Research only: written up from the notes. Research and a Notion database: the agent
    builds it from the notes, and searches no more."""
    from mavo.task_plan import RESEARCH_WAY, TaskPlan
    from mavo.tasks import TaskRunner

    plan = TaskPlan.model_validate({"title": "t", "deliver": "d", "steps": [
        {"id": "r", "kind": "agent", "title": "Research laptop prices",
         "instructions": "Research laptop prices.", "actions": ["browser.search"]},
        {"id": "n", "kind": "agent", "title": "Research and file", "instructions":
         "Research laptop prices and create a Notion database.",
         "actions": ["notion.create_database"]},
    ]})
    research, both = plan.steps
    assert TaskRunner.researches(research) and TaskRunner.researches(both)
    calls = []

    async def found(self, run_id, plan, step, inputs):
        return Findings(notes=[PageNotes("https://a.example/", "A", ["X costs 100"])],
                        searched=["laptop prices"], read=["https://a.example/"], rounds=1)

    async def helper(self, run_id, plan, step, inputs, room=None):
        calls.append(("helper", step, inputs, room))
        return "written"

    real_agent = TaskRunner.agent

    async def agent(self, run_id, plan, step, inputs):
        if TaskRunner.researches(step):
            return await real_agent(self, run_id, plan, step, inputs)
        calls.append(("agent", step, inputs, None))
        return "built"

    monkeypatch.setattr(TaskRunner, "research", found)
    monkeypatch.setattr(TaskRunner, "helper", helper)
    monkeypatch.setattr(TaskRunner, "agent", agent)
    runner = TaskRunner.__new__(TaskRunner)
    assert asyncio.run(runner.agent("run", plan, research, {})) == "written"
    assert asyncio.run(runner.agent("run", plan, both, {})) == "built"
    (_, writer, given, room), (_, builder, handed, _) = calls
    assert "X costs 100" in given["research_notes"] and room and writer.actions == []
    assert RESEARCH_WAY not in writer.instructions and "already searched" in writer.instructions
    assert "notion.create_database" in builder.actions
    assert not any(op.startswith("browser.") for op in builder.actions)
    assert "X costs 100" in handed["research_notes"] and "do not search" in builder.instructions


def test_a_web_search_skill_step_is_researched_in_rounds():
    """The planner gave a GATE task a browser web-search skill: it returned one raw search,
    read no page, and the Notion step after it had nothing to file. Any web need is
    researched in rounds instead: search, read the results, judge, repeat."""
    from mavo.task_plan import TaskPlan
    from mavo.tasks import TaskRunner

    for query, also in [
        ("GATE CSE syllabus topic weightage", ["GATE CS previous year marks"]),
        ("best budget phones under 20000 India", []),
        ("visa rules for Indians visiting Japan", ["Japan tourist visa documents"]),
    ]:
        step = TaskPlan.model_validate({"title": "t", "deliver": "d", "steps": [
            {"id": "s1", "kind": "skill", "skill": "web.read", "title": "Look it up",
             "params": {"query": query, "also": also, "pages": 4}},
        ]}).steps[0]
        assert step.kind == "agent" and step.skill is None
        assert set(step.actions) == {"browser.search", "browser.fetch"}
        assert query in step.instructions
        assert all(a in step.instructions for a in also)
        assert TaskRunner.researches(step)


def test_each_step_knows_its_part_and_the_result_is_the_last_step():
    """A GATE plan named the helper that drafted the Notion page's details as its result: the
    person got a half-made draft, the research step wrote the whole page itself, the weigher
    wrote an email, and the Notion step got LaTeX. Each step is told its own part; the result
    is a step nothing waits on; a helper that only drafts a Notion action's details goes."""
    from mavo.task_plan import TaskPlan
    from mavo.tasks import part_of

    for target, label in [("notion.create_page", "Save to Notion"),
                          ("notion.create_database", "Make the table")]:
        plan = TaskPlan.model_validate({"title": "t", "deliver": "d", "final": "s3_args", "steps": [
            {"id": "s1", "kind": "agent", "title": "Research", "instructions": "Research it.",
             "actions": ["browser.search", "browser.fetch"]},
            {"id": "s2", "kind": "helper", "title": "Weigh", "instructions": "Weigh it.",
             "uses": ["s1"]},
            {"id": "s3", "kind": "act", "operation": target, "title": label,
             "args_from": "s3_args", "uses": ["s3_args"]},
            {"id": "s3_args", "kind": "helper", "title": "Prepare details",
             "instructions": "Write the details.", "uses": ["s1", "s2"]},
        ]})
        assert [s.id for s in plan.steps] == ["s1", "s2", "s3"]
        assert plan.final == "s3"
        made = plan.steps[-1]
        assert made.kind == "agent" and made.uses == ["s1", "s2"]
        assert "s3_args" not in made.instructions
        first = part_of(plan, plan.steps[0])
        assert '"Weigh"' in first and "not to the person" in first and label in first
        assert "last step" in part_of(plan, made)


def test_the_result_is_never_a_step_another_waits_on():
    from mavo.task_plan import TaskPlan

    plan = TaskPlan.model_validate({"title": "t", "deliver": "d", "final": "a", "steps": [
        {"id": "a", "kind": "helper", "title": "Draft", "instructions": "Draft it."},
        {"id": "b", "kind": "helper", "title": "Polish", "instructions": "Polish.", "uses": ["a"]},
    ]})
    assert plan.final == "b"


def test_what_an_app_made_is_shown_with_its_link():
    """A Notion page was made, and the answer said its link was "recorded below": it was not."""
    from mavo.tasks import app_links

    made = {"data": {"pages": [{"id": "p", "url": "https://app.notion.com/p/abc"}]}}
    assert app_links(made) == ["Link: https://app.notion.com/p/abc"]
    assert app_links(None) == [] and app_links({"text": "x"}) == []
    assert app_links({"data": {"url": "javascript:alert(1)"}}) == []


def test_where_to_look_is_never_a_question_for_the_person():
    """A team's researcher asked "Would you like me to search the web, or do you already have
    approved sources to share?", and waited fifteen minutes for an answer."""
    from mavo.tasks import about_sources

    for asked in [
        "Would you like me to search the web for 2023-2025 weightage, or do you already have "
        "approved sources to share?",
        "Which official site should I use for the syllabus?",
        "Do you have a link to the hotel list?",
        "Would you like a Notion API payload, or a Markdown/JSON export per your preference?",
        "Should the summary be short or detailed?",
    ]:
        assert about_sources(asked), asked
    for asked in [
        "Do you have an account on the portal? I need you to sign in.",
        "Can you share your resume file?",
        "Which email address should the form send replies to?",
    ]:
        assert not about_sources(asked), asked


def test_an_agent_asking_for_access_to_a_connected_app_is_told_it_has_it():
    """A team's Notion agent asked for "a Notion integration access token" without trying its
    Notion tools once, and the person was asked to sign in."""
    from types import SimpleNamespace

    from mavo.task_plan import TaskStep
    from mavo.tasks import ACCESS_ASK, TaskRunner

    asked = "Please provide Notion integration access token or authorize the workspace."
    assert ACCESS_ASK.search(asked)
    runner = TaskRunner.__new__(TaskRunner)
    runner.runtime = SimpleNamespace(
        connectors=SimpleNamespace(subject=lambda p: "notion:me" if p == "notion" else None)
    )
    notion = TaskStep(id="s", kind="agent", title="Save", actions=["notion.create_page"])
    slack = TaskStep(id="t", kind="agent", title="Post", actions=["slack.send_message"])
    web = TaskStep(id="u", kind="agent", title="Find", actions=["browser.search"])
    assert runner.connected_app(notion) == "Notion"
    assert runner.connected_app(slack) is None  # not connected: its question stands
    assert runner.connected_app(web) is None


def test_research_notes_reach_a_step_whole_whatever_its_share_of_inputs():
    # A Team step gives each input 6,000 characters; notes of 8,323 were cut there, and the
    # finder saw 5 of its 9 sources. The notes are already cut to fit, a fact at a time.
    from mavo.tasks import TaskRunner

    notes = "RESEARCH NOTES\n" + "".join(
        f"\n[{n}] Page {n} - https://example.com/{n}\n- fact {n}: " + "x" * 900 + "\n"
        for n in range(1, 10)
    )
    block = json.loads(
        TaskRunner.inputs_block({"research_notes": notes, "finder": "short"}, each=6000)
    )
    item = next(i for i in block["items"] if i["source"] == "research_notes")
    assert not item["truncated"] and "[9] Page 9" in item["data"]


def test_notes_are_taken_from_the_article_not_the_site_menus_or_links():
    from mavo.research_loop import for_notes

    menu = "\n".join(["Login", "Categories", "Air Coolers & Fans", "Audio", "Cameras",
                      "Desktops", "Gaming", "Laptops"])
    links = "\n".join(f"  Link {i} → https://shop.example/{i}" for i in range(60))
    page = {
        "view": "PAGE https://shop.example/a — Best laptops\nHEADINGS: Best laptops\n"
        "LINKS (open one with browser.fetch, or browser.open to act on it):\n" + links +
        "\nTEXT: " + menu,
        "text": menu + "\nThe HP 15 with a Core 3 100U costs Rs 45,990 at launch this month.\n"
        "HP 15\n₹45,990\n4.2\nAcer Aspire Lite\n₹38,990\n4.0",
    }
    seen = for_notes(page)
    assert "Best laptops" in seen and "costs Rs 45,990" in seen
    assert "https://shop.example/5" not in seen and "Air Coolers" not in seen
    assert "₹38,990" in seen and "Acer Aspire Lite" in seen


def test_research_is_judged_against_the_task_it_is_for(monkeypatch):
    """'Look up laptops. Look up laptops' was the whole job: the 3 under Rs 50,000 with prices
    and shops, and the step that compares them, were never said."""
    from mavo import research_loop
    from mavo.task_plan import TaskPlan
    from mavo.tasks import TaskRunner

    plan = TaskPlan.model_validate({"title": "t", "deliver": "3 laptops under Rs 50,000 with "
        "prices and where to buy", "steps": [
        {"id": "s1", "kind": "skill", "skill": "web.read", "title": "Look up laptops",
         "params": {"query": "best laptops under 50000"}},
        {"id": "s2", "kind": "helper", "title": "Compare them", "uses": ["s1"],
         "instructions": "Compare the 3 best in a table with price and shop."}]})
    seen = {}

    class Loop:
        def __init__(self, ask, search, read, show, **_):
            pass

        async def run(self, job):
            seen["job"] = job
            return research_loop.Findings()

    monkeypatch.setattr(research_loop, "ResearchLoop", Loop)
    runner = TaskRunner.__new__(TaskRunner)
    runner.runtime = SimpleNamespace(actions=SimpleNamespace(desktop=None))
    runner.route = lambda *a, **k: SimpleNamespace(name="m", provider="p", model="m",
                                                   credential_id=None)
    runner.change = lambda *a, **k: None
    runner.show = lambda *a, **k: None
    try:
        asyncio.run(runner.research("run", plan, plan.steps[0], {}))
    except Exception:  # noqa: BLE001 - only the job it was given matters here
        pass
    job = seen["job"]
    assert "under Rs 50,000" in job and "Compare them" in job
    assert job.count("Look up laptops") == 1


@pytest.mark.parametrize("said, limits", [
    ("Read the emails from the last 3 days.", {"past_days": 3}),
    ("Go through my mail from the past week and list what needs me", {"past_days": 7}),
    ("Summarise the last 12 hours of email", {"last_hours": 12}),
    ("What came in this week?", {"past_days": 7}),
    ("Anything important in yesterday's emails?", {"day": "yesterday"}),
    ("Check my unread emails from the last two days", {"past_days": 2, "unread": True}),
    ("Check today's mail", {"day": "today"}),
    ("Find the email from Rahul about the interview", {}),
])
def test_the_mail_a_step_names_by_time_is_read_in_full(said, limits):
    """'Emails from the last 3 days' was given the 10 newest, all from that one evening."""
    from mavo.tasks import mail_window

    assert mail_window(said) == limits


def test_a_reader_without_the_contents_grant_still_gets_the_whole_window():
    """A team's reader may see subjects and senders only: Gmail's search refused it, and it
    was given the 10 newest of a 30-day window. The inbox is listed back to the start."""
    from datetime import datetime, timedelta, timezone

    from mavo.resources.google import GoogleResourcePool as GooglePool
    from mavo.tasks import window_bounds

    now = datetime(2026, 12, 10, 0, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    start, end = window_bounds({"past_days": 30}, now)
    assert start == datetime(2026, 11, 10, tzinfo=now.tzinfo) and end is None
    start, end = window_bounds({"day": "yesterday"}, now)
    assert (start.day, end.day) == (9, 10)

    day = 86_400_000
    newest = int(now.timestamp() * 1000)
    pages = [[newest - d * day for d in range(i * 20, i * 20 + 20)] for i in range(5)]

    class Pool:
        async def get(self, service, path, params):
            n = int(params.get("pageToken") or 0)
            return {"messages": [{"id": str(t)} for t in pages[n]],
                    "nextPageToken": str(n + 1) if n + 1 < len(pages) else None}

        async def mail_metadata(self, mail_id):
            return {"id": mail_id, "internal_date": mail_id}

    after = int(window_bounds({"past_days": 30}, now)[0].timestamp() * 1000)
    found, more = asyncio.run(GooglePool.inbox_since(Pool(), after))
    assert len(found) == 31 and not more  # 31 days back, then it stops: no more pages read


def test_the_window_listing_skips_offers_unless_the_step_is_about_them():
    """A busy inbox's newest 60 were a single day, mostly Promotions: 30 days of job mail went
    unread. A person's own tabs are listed, each back to the start, newest first together."""
    from mavo.resources.google import GoogleResourcePool
    from mavo.tasks import OFFERS

    day = 86_400_000
    tabs = {
        "CATEGORY_PERSONAL": [100 * day - d * day for d in range(0, 40, 4)],
        "CATEGORY_UPDATES": [100 * day - d * day for d in range(1, 40, 3)],
        "INBOX": [100 * day - d * day // 20 for d in range(200)],  # offers, 20 a day
    }

    class Pool:
        async def get(self, service, path, params):
            labels = params["labelIds"]
            tab = labels[-1] if isinstance(labels, list) else labels
            n = int(params.get("pageToken") or 0)
            items = tabs.get(tab, [])[n * 20:(n + 1) * 20]
            more = (n + 1) * 20 < len(tabs.get(tab, []))
            return {"messages": [{"id": str(t)} for t in items],
                    "nextPageToken": str(n + 1) if more else None}

        async def mail_metadata(self, mail_id):
            return {"id": mail_id, "internal_date": mail_id}

    found, more = asyncio.run(GoogleResourcePool.inbox_since(
        Pool(), 70 * day, tabs=GoogleResourcePool.PERSON_TABS[:2]))
    dates = [int(m["internal_date"]) for m in found]
    assert dates == sorted(dates, reverse=True) and not more
    assert min(dates) <= 72 * day  # the whole 30 days, not one day of offers
    assert len(found) == 8 + 10 - 3  # a mail in both tabs (days 4, 16, 28) counted once
    assert OFFERS.search("Summarise the deals and newsletters from this week")
    assert not OFFERS.search("Find internship emails from the last 30 days")


def test_a_long_mail_window_reaches_the_agent_whole_or_says_where_it_stops():
    """150 emails as full records were cut to the newest 47 on the way to the agent, while the
    note said they went back three weeks further. One line an email; where they do not all fit,
    the note says how far back the shown ones go."""
    from types import SimpleNamespace

    from mavo.tasks import MAIL_WINDOW_ROOM, TaskRunner, mail_line

    hour = 3_600_000
    mail = [
        {"id": f"m{i:03}", "thread_id": f"t{i}", "rfc_message_id": "<x@y>" * 6,
         "sender": f"Recruiter {i} <jobs{i}@company{i}.example>",
         "subject": f"Interview round {i} for the Software Engineer Intern role",
         "internal_date": str(1_796_838_045_000 - i * hour),
         "labels": ["UNREAD", "IMPORTANT", "CATEGORY_UPDATES", "INBOX"]}
        for i in range(400)
    ]
    line = mail_line(mail[0])
    assert "Recruiter 0 <company0.example>" in line and "(unread)" in line and "id m000" in line

    runner = TaskRunner.__new__(TaskRunner)

    async def listed(limits):
        return mail, "Inbox emails from 2026-11-10 00:00."

    async def refused(*_):
        from mavo.tasks import Blocked
        raise Blocked("needs the contents grant")

    runner.mail_in_window, runner.inbox_in_window = refused, listed
    step = SimpleNamespace(instructions="Find job emails from the last 30 days")
    given = asyncio.run(runner.with_mail_window("run", step, {}, True))
    window = json.loads(given["gmail_in_that_window"])
    shown = window["items"]
    assert len(given["gmail_in_that_window"]) <= MAIL_WINDOW_ROOM + 600
    assert 100 < len(shown) < 400 and window["count"] == len(shown)
    assert shown[0].startswith(mail_line(mail[0])[:10])
    assert f"Only the newest {len(shown)} fit here" in window["window"]


def test_what_was_missing_before_the_last_round_is_not_called_missing_after_it():
    """The judge said Zenosphere and forent were missing; the last round found both, and the
    notes still ended 'STILL MISSING after the last round: Zenosphere, forent'."""
    from mavo.research_loop import Findings

    judged = Findings(missing="Zenosphere, forent", rounds=2)
    assert "STILL MISSING after the last round: Zenosphere" in judged.text()
    read_after = Findings(missing="Zenosphere, forent", rounds=3, unjudged=True)
    said = read_after.text()
    assert "STILL MISSING after" not in said and "BEFORE THE LAST ROUND" in said
