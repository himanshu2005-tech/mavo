"""Notion and Slack through their MCP servers: actions, permissions, sign-in rules and calls.
No real account or network: the MCP session is replaced where a call would go out."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from mavo import mcp_connectors as m
from mavo.action_registry import ACTION_SPECS, READ_ACTIONS


def test_curated_actions_are_registered_as_reads_or_changes_with_permissions():
    ops = {k: s for k, s in ACTION_SPECS.items() if k.split(".")[0] in {"notion", "slack"}}
    assert set(ops) == set(m.OPERATIONS)
    assert {"notion.search", "notion.fetch", "slack.search", "slack.read_channel"} <= READ_ACTIONS
    assert "notion.create_page" not in READ_ACTIONS and "slack.send_message" not in READ_ACTIONS
    assert ops["notion.search"].grant == "notion:read" and ops["slack.send_message"].grant == "slack:write"
    assert ops["slack.send_message"].consequential and not ops["notion.search"].consequential
    assert ops["notion.create_page"].adapter == "connector"


def test_connect_lists_notion_and_slack_with_their_tagged_actions(client, auth):
    listed = {c["provider"]: c for c in client.get("/api/v1/connectors", headers=auth).json()}
    notion = listed["notion"]
    assert notion["kind"] == "mcp" and not notion["connected"] and notion["configured"]
    assert {"operation": "notion.search", "label": "Search Notion", "read_only": True, "available": False,
            "description": "Find pages and databases by words."} in notion["actions"]
    assert any(a["operation"] == "notion.create_page" and not a["read_only"] for a in notion["actions"])
    assert "slack" in listed


def test_slack_needs_mavos_app_client_id_before_signing_in(client, auth, monkeypatch):
    monkeypatch.delenv("MAVO_SLACK_CLIENT_ID", raising=False)
    monkeypatch.setattr(m, "BUILT_IN_CLIENT_IDS", {})
    monkeypatch.setattr(m, "_from_env_file", lambda name: "")  # not the developer's .env
    slack = next(c for c in client.get("/api/v1/connectors", headers=auth).json() if c["provider"] == "slack")
    assert not slack["configured"] and "client ID" in slack["setup_needed"]
    refused = client.post("/api/v1/connectors/mcp/slack/connect", headers=auth)
    assert refused.status_code == 409


def test_slack_uses_the_fixed_public_client_with_pkce_and_no_secret(monkeypatch):
    monkeypatch.setenv("MAVO_SLACK_CLIENT_ID", "1234.5678")
    store = {}

    class Mem:
        get, set, delete = store.get, store.__setitem__, lambda self, k: store.pop(k, None)

    info = asyncio.run(m.Storage(Mem(), m.SLACK).get_client_info())
    assert info.client_id == "1234.5678" and info.token_endpoint_auth_method == "none"
    assert str(info.redirect_uris[0]) == m.REDIRECT_URI
    # Notion registers itself: nothing until it has.
    assert asyncio.run(m.Storage(Mem(), m.NOTION).get_client_info()) is None


def test_tools_are_matched_by_name_or_by_their_words():
    op = next(o for o in m.SLACK.operations if o.operation == "slack.send_message")
    names = {"slack_send_message": {"name": "slack_send_message"}}
    assert m.McpConnectors.resolve("slack", op, names)["name"] == "slack_send_message"
    renamed = {"slack_send_message_v2": {"name": "slack_send_message_v2"}, "slack_read_thread": {"name": "slack_read_thread"}}
    assert m.McpConnectors.resolve("slack", op, renamed)["name"] == "slack_send_message_v2"
    assert m.McpConnectors.resolve("slack", op, {"other": {"name": "other"}}) is None


GUIDE = "Searches the workspace. ## Core rules: " + "say exactly what to find. " * 60


@pytest.fixture
def connected(client, monkeypatch):
    hub = client.app.state.crew_runtime.connectors
    mcp = hub.mcp
    mcp.ensure_loaded()
    tools = [{"name": "notion-search", "description": "Search",
              "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}]
    mcp._save_account("notion", {"connected": True, "workspace": "Asha's Notion", "tools": tools})
    mcp.credentials.set("mcp-notion-tokens", '{"access_token": "x", "token_type": "Bearer"}')
    mcp._load_tools("notion")
    calls = []

    class Result:
        content = [type("T", (), {"text": "Found: Project plan (page abc)"})()]
        structured_content = None
        is_error = False

    async def session(server, storage, callback, work):
        class S:
            async def call_tool(self, name, arguments):
                calls.append((name, arguments))
                return Result()

            async def list_tools(self):
                calls.append(("tools/list", None))
                return SimpleNamespace(tools=[SimpleNamespace(
                    name="notion-search", description=GUIDE, annotations=None,
                    inputSchema=tools[0]["inputSchema"])])
        return await work(S()), None

    monkeypatch.setattr(mcp, "_session", session)
    yield hub, mcp, calls
    mcp.disconnect("notion")


def test_a_call_checks_the_tools_schema_and_returns_untrusted_text(connected):
    hub, mcp, calls = connected
    assert hub.status("notion")["connected"]
    assert "notion:read" in hub.status("notion")["capabilities"]
    out = asyncio.run(mcp.call("notion.search", {"query": "project plan"}))
    assert calls[0] == ("notion-search", {"query": "project plan"})
    assert out["untrusted"] and "Project plan" in out["text"]
    with pytest.raises(m.McpError, match="query"):
        asyncio.run(mcp.call("notion.search", {}))  # the tool's schema requires a query
    # An agent sees the tool's own arguments.
    assert "query" in m.MODELS["notion.search"].model_json_schema()["properties"]


def test_an_agents_action_goes_through_the_connector_path(connected):
    from types import SimpleNamespace

    from mavo.connectors.actions import perform

    hub, _, calls = connected
    guarded = []
    action = SimpleNamespace(operation="notion.search", arguments={"query": "roadmap"})
    out = asyncio.run(perform(hub, action, lambda: guarded.append(1)))
    assert ("notion-search", {"query": "roadmap"}) in calls and len(guarded) == 2
    assert out["tool"] == "notion-search"


def test_disconnect_forgets_tokens_and_tools(connected):
    hub, mcp, _ = connected
    mcp.disconnect("notion")
    assert not hub.status("notion")["connected"]
    assert not mcp.credentials.get("mcp-notion-tokens")
    assert all(not a["available"] for a in hub.status("notion")["actions"])


def test_a_companys_own_slack_app_client_id_can_be_set_and_cleared(client, auth, monkeypatch):
    monkeypatch.delenv("MAVO_SLACK_CLIENT_ID", raising=False)
    monkeypatch.setattr(m, "BUILT_IN_CLIENT_IDS", {})
    monkeypatch.setattr(m, "_from_env_file", lambda name: "")  # not the developer's .env
    saved = client.put("/api/v1/connectors/mcp/slack/client", headers=auth, json={"client_id": "1111.2222"})
    assert saved.status_code == 200 and saved.json()["configured"] and saved.json()["own_client_id"]
    assert client.app.state.crew_runtime.connectors.mcp.client_id("slack") == "1111.2222"
    bad = client.put("/api/v1/connectors/mcp/slack/client", headers=auth, json={"client_id": "has spaces!"})
    assert bad.status_code == 400
    # Notion registers itself: it takes no client ID.
    assert client.put("/api/v1/connectors/mcp/notion/client", headers=auth, json={"client_id": "x1234"}).status_code == 400
    cleared = client.put("/api/v1/connectors/mcp/slack/client", headers=auth, json={"client_id": ""})
    assert not cleared.json()["configured"]


def test_the_sign_in_answer_keeps_the_issuer_and_errors_are_unwrapped():
    """Notion sends `iss` with the code (RFC 9207); dropping it failed the sign-in after the
    person approved. A failure inside a task group is said by its real cause."""
    import asyncio as aio

    cb = m.Callback()

    async def answer():
        await cb.start()
        try:
            reader, writer = await aio.open_connection("127.0.0.1", m.CALLBACK_PORT)
            writer.write(b"GET /callback?code=abc&state=s1&iss=https%3A%2F%2Fmcp.notion.com HTTP/1.1\r\nHost: localhost\r\n\r\n")
            await writer.drain()
            await reader.read()
            writer.close()
            return await cb.wait()
        finally:
            await cb.stop()

    result = aio.run(answer())
    assert (result.code, result.state, result.iss) == ("abc", "s1", "https://mcp.notion.com")
    group = BaseExceptionGroup("unhandled errors in a TaskGroup", [ValueError("Missing iss")])
    assert "Missing iss" in m._plain(group, m.NOTION) and "TaskGroup" not in m._plain(group, m.NOTION)


def test_a_one_time_agent_keeps_notion_and_slack_actions_but_not_google_changes():
    """'what did I miss on Slack today' was planned with no tools and could read nothing; 'add
    a poem to my Notion page' could only search. Google changes stay out of one-time tasks."""
    from mavo.task_plan import TaskStep

    step = TaskStep(id="s1", kind="agent", title="Notion", instructions="Write it",
                    actions=["slack.search", "slack.send_message", "notion.search",
                             "notion.create_page", "tasks.create"])
    assert step.actions == ["slack.search", "slack.send_message", "notion.search",
                            "notion.create_page"]
    assert step.kind == "agent"


def test_a_one_time_change_in_notion_follows_the_persons_own_actions_settings(client):
    """Granted only as the person's default allows it, their 'ask first' carried over; off in
    Actions (or not connected) it is withheld and the agent is told."""
    from mavo.action_rules import Rule
    from mavo.database import CrewInstance, WorkspaceSetting

    runtime = client.app.state.crew_runtime
    rules, runner = runtime.actions.rules, runtime.task_runner
    hub = runtime.connectors
    hub.capability_available = lambda op: True  # as if Notion were connected
    with runtime.factory() as session:
        for op, rule in (("notion.create_page", Rule(enabled=True, mode="unrestricted", ask=True)),
                         ("notion.update_page", Rule(enabled=False))):
            session.merge(WorkspaceSetting(key=rules.key(op), value=rule.model_dump()))
        session.flush()
        crew = CrewInstance(template_id="operator", name="One-time t", responsibilities="x",
                            status="active", provider="ollama", model="none", max_model_calls=1,
                            daily_call_limit=1, reminder_text="", trigger_type="manual",
                            resources=[], configuration_plan={}, permissions=["model:invoke"],
                            triggers=[], hidden=True)
        session.add(crew)
        session.flush()
        withheld = runner.grant_one_time(
            session, crew, ["notion.search", "notion.create_page", "notion.update_page"])
        assert withheld == ["notion.update_page"]
        assert "notion:write" in crew.permissions
        assert rules.read(session, "notion.create_page", crew.id)["ask"] is True
        hub.capability_available = lambda op: not op.startswith("notion.create")
        assert runner.grant_one_time(session, crew, ["notion.create_page"]) == ["notion.create_page"]
        session.rollback()


def _signed_in_notion(expires=None, metadata=True):
    from mcp.shared.auth import OAuthClientInformationFull, OAuthMetadata

    store = {}

    class Mem:
        get, set, delete = store.get, store.__setitem__, lambda self, k: store.pop(k, None)

    storage = m.Storage(Mem(), m.NOTION)
    store["mcp-notion-tokens"] = '{"access_token": "old", "token_type": "Bearer", "refresh_token": "r1"}'
    store["mcp-notion-client"] = OAuthClientInformationFull(
        client_id="mavo-client", redirect_uris=[m.REDIRECT_URI], token_endpoint_auth_method="none"
    ).model_dump_json()
    if expires is not None:
        store["mcp-notion-expires"] = str(expires)
    if metadata:
        storage.keep_metadata(OAuthMetadata(
            issuer="https://mcp.notion.com", authorization_endpoint="https://mcp.notion.com/authorize",
            token_endpoint="https://mcp.notion.com/token-here",
        ))
    hub = m.McpConnectors.__new__(m.McpConnectors)
    hub.signing_in = {}
    return store, storage, hub._provider(m.NOTION, storage, None)


def _drive(provider, answers=()):
    """Plays the sign-in flow in one loop: the requests it makes, given these answers."""
    import httpx2

    async def go():
        flow = provider.async_auth_flow(httpx2.Request("POST", m.NOTION.url))
        sent = [await flow.__anext__()]
        for answer in answers:
            sent.append(await flow.asend(answer))
        await flow.aclose()
        return sent

    return asyncio.run(go())


@pytest.mark.parametrize("expires", [None, 1.0])  # saved before Mavo kept it, or an hour ago
def test_a_run_out_notion_token_is_renewed_quietly_instead_of_called_expired(expires):
    import time

    import httpx2

    store, _, provider = _signed_in_notion(expires)
    renewed = httpx2.Response(200, json={"access_token": "new", "token_type": "Bearer", "expires_in": 3600})
    first, call = _drive(provider, [renewed])
    # Renewed before the call, at the server's own token address, with the saved refresh token.
    assert str(first.url) == "https://mcp.notion.com/token-here"
    assert b"grant_type=refresh_token" in first.content and b"refresh_token=r1" in first.content
    assert call.headers["Authorization"] == "Bearer new"
    assert '"new"' in store["mcp-notion-tokens"] and "r1" in store["mcp-notion-tokens"]
    assert 3500 < float(store["mcp-notion-expires"]) - time.time() <= 3600


def test_a_token_still_in_date_is_used_without_renewing():
    import time

    _, _, provider = _signed_in_notion(time.time() + 600)
    (first,) = _drive(provider)
    assert str(first.url) == m.NOTION.url and first.headers["Authorization"] == "Bearer old"


def test_an_agents_call_never_opens_a_sign_in_tab(monkeypatch):
    opened = []
    monkeypatch.setattr(m.webbrowser, "open", opened.append)
    _, _, provider = _signed_in_notion()
    with pytest.raises(m.McpError, match="expired"):
        asyncio.run(provider.context.redirect_handler("https://mcp.notion.com/authorize?x"))
    assert opened == []


def test_disconnect_forgets_the_expiry_and_sign_in_server_too():
    store, storage, _ = _signed_in_notion(5.0)
    storage.forget()
    assert not any(k.startswith("mcp-notion-") for k in store)


def test_an_agent_reads_the_services_own_instructions_refreshed_once_if_saved_short(connected):
    _, mcp, calls = connected
    # Saved before Mavo kept them: the first call reads them again, and only the first.
    asyncio.run(mcp.call("notion.search", {"query": "a"}))
    asyncio.run(mcp.call("notion.search", {"query": "b"}))
    assert [c for c in calls if c[0] == "tools/list"] == [("tools/list", None)]
    assert mcp.account("notion")["described"]
    said = m.MODELS["notion.search"].model_json_schema()["description"]
    assert said.startswith("Find pages and databases by words.")
    assert "Notion's own instructions for this action" in said and "## Core rules" in said
    assert len(mcp.tools["notion"][0]["description"]) > 600


def test_what_certainly_was_not_done_is_a_failure_with_its_reason_not_uncertain(connected):
    from mavo.connectors.actions import perform
    from mavo.connectors.hub import ConnectorError, ConnectorRejected

    hub, mcp, _ = connected
    bad = SimpleNamespace(operation="notion.search", arguments={})  # the query is required
    with pytest.raises(ConnectorRejected, match="query"):
        asyncio.run(perform(hub, bad, lambda: None))

    async def expired(server, storage, callback, work):
        raise m.McpError("The sign-in has expired. Connect again in Connect.")

    async def lost(server, storage, callback, work):
        raise OSError("connection reset")

    ok = SimpleNamespace(operation="notion.search", arguments={"query": "x"})
    mcp._session = expired
    with pytest.raises(ConnectorRejected, match="sign-in has expired"):
        asyncio.run(perform(hub, ok, lambda: None))
    mcp._session = lost  # it may have arrived: still said as uncertain
    with pytest.raises(ConnectorError) as raised:
        asyncio.run(perform(hub, ok, lambda: None))
    assert not isinstance(raised.value, ConnectorRejected)


def test_a_created_page_is_recorded_by_its_own_id():
    from mavo.connectors.actions import perform

    class Hub:
        class mcp:
            @staticmethod
            async def call(operation, arguments):
                return {"text": '{"pages":[{"id":"42f2-page","url":"https://notion.so/p/42f2"}]}',
                        "data": None, "tool": "notion-create-pages"}

    action = SimpleNamespace(operation="notion.create_page", arguments={"pages": []})
    assert asyncio.run(perform(Hub, action, lambda: None))["id"] == "42f2-page"


def test_a_notion_change_is_described_in_plain_words_not_its_arguments():
    from mavo.tasks import app_details, app_named

    created = {"pages": [{"properties": {"title": "Daily Poetry"}, "content": "Morning light,<br />slow."}],
               "creation_mode": "draft", "allow_async": False}
    assert app_details(created) == ["Pages: Daily Poetry", "Text: Morning light, slow."]
    edited = {"command": "update_content", "page_id": "42f2",
              "content_updates": [{"old_str": "a", "new_str": "Steam curls above the cup"}],
              "allow_async": False}
    assert app_details(edited) == ["Text: Steam curls above the cup"]
    renamed = {"command": "update_properties", "properties": {"title": "Edited page"}}
    assert app_details(renamed) == ["Title: Edited page"]
    said = "\n".join(app_details(created) + app_details(edited) + app_details(renamed))
    for raw in ("allow_async", "Allow async", "command", "update_", "{", "page_id"):
        assert raw not in said
    assert app_named("notion.create_page") == "Notion" and app_named("gmail.send") is None


def test_a_notion_change_planned_as_an_act_step_is_done_by_an_agent():
    """'Create Weekend plans' was planned as a helper's JSON sent as is ({title, content}) and
    stopped on "is not of type 'array'": an agent that reads Notion's forms does it instead."""
    from mavo.task_plan import TaskPlan

    plan = TaskPlan.model_validate({"title": "Weekend plans", "deliver": "The page link.", "steps": [
        {"id": "prepare_page", "kind": "agent", "title": "Prepare", "instructions": "Find it",
         "actions": ["notion.search"]},
        {"id": "create_page", "kind": "act", "title": "Create Weekend plans page",
         "operation": "notion.create_page", "args_from": "prepare_page"},
        {"id": "remind", "kind": "act", "title": "Add a task", "operation": "tasks.create",
         "args": {"title": "x"}},
    ], "final": "create_page"})
    step = plan.steps[1]
    assert step.kind == "agent" and step.operation is None and step.args_from is None
    assert step.actions[0] == "notion.create_page" and "notion.search" in step.actions
    assert "prepare_page" in step.uses and "Create a Notion page" in step.instructions
    assert plan.steps[2].kind == "act" and plan.steps[2].operation == "tasks.create"


def test_only_an_agent_that_reads_sources_is_held_to_them():
    """Daily Job Board: Match Planner (Notion searches) and Listing Verifier (no actions) work
    from Resume Scout's checked listings; held to pages they never read, step 2 always failed."""
    from mavo.tasks import reads_sources

    def agent(actions):
        return SimpleNamespace(definition={"actions": actions})

    scout = SimpleNamespace(permissions=["action:browser.read", "model:invoke"])
    planner = SimpleNamespace(permissions=["model:invoke", "notion:read"])
    assert reads_sources(agent(["browser.open", "browser.read", "browser.search"]), scout)
    assert not reads_sources(agent(["notion.search", "notion.fetch"]), planner)
    assert not reads_sources(agent([]), SimpleNamespace(permissions=["model:invoke"]))
    assert reads_sources(agent([]), SimpleNamespace(permissions=["google:gmail:read"]))
    assert reads_sources(agent([]), SimpleNamespace(permissions=["feeds:bbc-tech:read"]))


def test_notion_reads_are_never_uncertain_after_a_step_breaks(client):
    from mavo.database import ActionRequest, TaskRun

    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        run = TaskRun(id="run-1", title="t", request="r", status="running", plan={},
                      steps=[{"id": "s1", "status": "running"}], budget_calls=4)
        session.add(run)
        session.add(ActionRequest(crew_id=None, operation="notion.search", arguments={"query": "x"}, account_subject="notion", fingerprint="f1",
                                  status="completed"))
        session.commit()
        runtime.task_runner.mark_uncertain(session, "run-1", "s1", None)
        session.commit()
        assert not session.get(TaskRun, "run-1").steps[0].get("interrupted")


def test_a_plan_that_ends_on_a_raw_read_is_answered_in_plain_words():
    """"What's on my calendar tomorrow?" was one read step, and the person got 30 days of
    calendar JSON. A think-only step now answers from it."""
    from mavo.task_plan import TaskPlan

    plan = TaskPlan.model_validate({"title": "Tomorrow's calendar", "deliver": "Tomorrow's events.",
                                    "steps": [{"id": "cal", "kind": "read", "source": "calendar"}],
                                    "final": "cal"})
    answer = plan.steps[-1]
    assert plan.final == answer.id == "answer" and answer.kind == "helper"
    assert answer.uses == ["cal"] and "no JSON" in answer.instructions
    assert "Tomorrow's calendar" in answer.instructions
    # Read back (a saved plan reloads): still one answering step.
    again = TaskPlan.model_validate(plan.model_dump())
    assert [s.id for s in again.steps] == ["cal", "answer"] and again.final == "answer"


def test_a_reply_with_a_backslash_json_does_not_allow_is_still_read():
    """"Summarise unread emails": the model wrote a backslash JSON does not allow; the step
    failed on "Invalid escape" and the person saw "Could not finish" before the retry worked."""
    from mavo.agent_protocol import AgentProtocolError, text_reply

    raw = r'{"version": 1, "text": "Apply now: don\'t miss it \- by 7 PM"}'
    assert text_reply(raw).text == "Apply now: don't miss it - by 7 PM"
    with pytest.raises(AgentProtocolError):
        text_reply('{"version": 1, "text": ')  # broken in another way: still refused


def test_misordered_brackets_in_notion_pages_are_repaired(monkeypatch):
    """The real "Week goals" reply: run_text written inside pages[0] before its brackets
    closed. Only the bracket order is repaired; every value is kept as the model wrote it."""
    from mavo.crew_workers import parse_checkpoint

    monkeypatch.setitem(m._SCHEMAS, "notion.create_page", {
        "type": "object",
        "properties": {"pages": {"type": "array", "items": {"type": "object"}}},
        "required": ["pages"],
    })
    raw = (
        '{"state":"continue","summary":"Creating the page.","next_step":"Verify it.",'
        '"notification":null,"question":null,"choices":[],"actions":[{"operation":'
        '"notion.create_page","arguments":{"pages":[{"properties":{"title":"Week goals"},'
        '"content":"- [ ] Prepare notes"}]}],"run_text":"Creating this week\'s goals page"}]}'
    )
    checkpoint = parse_checkpoint(raw, {"notion.create_page": {}})
    action = checkpoint.actions[0]
    assert checkpoint.state == "continue"
    assert action.arguments["pages"][0]["properties"] == {"title": "Week goals"}
    assert action.arguments["pages"][0]["content"] == "- [ ] Prepare notes"
    assert action.run_text == "Creating this week's goals page"


def test_a_think_only_step_that_writes_to_notion_becomes_an_agent_after_the_research():
    """"Create Notion database" was planned as a think-only step with no inputs: it ran beside
    the research, wrote "Add pages for each row", and the task was marked done with nothing made."""
    from mavo.task_plan import TaskPlan

    plan = TaskPlan.model_validate(
        {
            "title": "GATE",
            "deliver": "A Notion database of GATE topics",
            "final": "step3",
            "steps": [
                {"id": "step1", "kind": "helper", "title": "Retrieve syllabus", "instructions": "x"},
                {"id": "step2", "kind": "agent", "title": "Extract", "instructions": "x",
                 "actions": ["browser.open", "browser.read"]},
                {"id": "step3", "kind": "helper", "title": "Create Notion database",
                 "instructions": "Create a structured Notion database with one row per topic."},
            ],
        }
    )
    step3 = plan.steps[-1]
    assert step3.kind == "agent" and "notion.create_database" in step3.actions
    assert step3.uses == ["step1", "step2"]
    # A helper that only thinks about Notion stays a helper.
    calm = TaskPlan.model_validate(
        {"title": "t", "deliver": "d", "steps": [
            {"id": "a", "kind": "helper", "title": "Explain", "instructions": "Explain what Notion is."}]}
    )
    assert calm.steps[0].kind == "helper"


def test_latex_with_one_backslash_is_kept_in_a_json_reply():
    """A LaTeX command with one backslash is valid JSON for a tab and "extbf": an answer began
    "Events created: <tab>extbf{1}"."""
    from mavo.agent_protocol import text_reply

    raw = r'{"version": 1, "text": "Events created: \textbf{1}\n\begin{itemize}\n\item ok\n\end{itemize}"}'
    text = text_reply(raw).text
    assert "\t" not in text and "\b" not in text
    assert text == "Events created: \\textbf{1}\n\\begin{itemize}\n\\item ok\n\\end{itemize}"


def test_an_answer_written_as_its_own_fields_is_kept_as_the_answer():
    """Told "return only a JSON object with keys event1..event3", an agent did, and the task
    failed on "invalid work checkpoint". Its answer is kept; nothing in it is done as an action."""
    from mavo.crew_workers import parse_checkpoint

    only = parse_checkpoint('{"event1": {"title": "Study", "start_time": "14:00"}}', {})
    assert only.state == "wait_for_next_review" and '"event1"' in only.summary
    assert not only.actions
    beside = parse_checkpoint(
        '{"state": "continue", "summary": "Three blocks", "actions": [], "PlannedAction": {},'
        ' "event1": {"title": "Study"}}',
        {},
    )
    assert beside.state == "continue" and beside.summary.startswith("Three blocks")
    assert "PlannedAction" not in beside.summary
    with pytest.raises(ValueError):
        parse_checkpoint('{"state": "nonsense", "summary": "x", "event1": 1}', {})


def test_an_agent_that_plans_calendar_adds_is_followed_by_the_adds():
    """"Add them to my calendar" went to an agent that could not add: it answered "All three
    added" and nothing was. Its list now goes to the add itself, through the person's rules."""
    from mavo.task_plan import TaskPlan

    plan = TaskPlan.model_validate(
        {
            "title": "t",
            "deliver": "d",
            "final": "create_blocks",
            "steps": [
                {"id": "read_calendar", "kind": "read", "source": "calendar", "title": "Check"},
                {"id": "create_blocks", "kind": "agent", "title": "Add study blocks",
                 "instructions": "Add these 3 blocks", "google": ["calendar"],
                 "actions": ["calendar.create", "gmail.send"], "uses": ["read_calendar"]},
            ],
        }
    )
    kinds = [(s.id, s.kind, s.operation) for s in plan.steps]
    assert kinds[2][1] == "helper" and kinds[3] == ("create_blocks_cale", "act", "calendar.create")
    assert not any(s.operation == "gmail.send" for s in plan.steps)  # never a send it inferred
    assert plan.final == "create_blocks_cale"
    agent = plan.steps[1]
    assert agent.actions == [] and "never say it was done" in agent.instructions
    again = TaskPlan.model_validate(plan.model_dump())  # reloaded: added once, not twice
    assert [s.id for s in again.steps] == [s.id for s in plan.steps]


def test_event_details_under_other_names_are_mapped_by_code():
    """Study blocks planned with "title" went to a model to rename: one came back {} and one
    as broken JSON, so two of three were never added."""
    from mavo.tasks import fields_by_code

    given = {"a": '[{"title": "Attention", "start": {"dateTime": "2026-12-11T15:15:00+05:30"},'
                  ' "end": "2026-12-11T16:15:00+05:30", "timeZone": "Asia/Kolkata"}]'}
    assert json.loads(fields_by_code("calendar.create", given)) == [
        {"summary": "Attention", "start": "2026-12-11T15:15:00+05:30",
         "end": "2026-12-11T16:15:00+05:30"}
    ]
    assert fields_by_code("calendar.create", {"a": "Three blocks on Friday."}) is None


def test_a_check_listed_after_the_changes_waits_for_them():
    """A verify step with no inputs ran beside the adds and said all three were missing."""
    from mavo.task_plan import TaskPlan

    plan = TaskPlan.model_validate(
        {"title": "t", "deliver": "d", "final": "verify", "steps": [
            {"id": "args", "kind": "helper", "role": "extract", "title": "Details",
             "instructions": "x"},
            {"id": "add", "kind": "act", "operation": "calendar.create", "args_from": "args",
             "uses": ["args"]},
            {"id": "verify", "kind": "agent", "title": "Verify", "instructions": "Check",
             "google": ["calendar"]},
        ]}
    )
    assert next(s for s in plan.steps if s.id == "verify").uses == ["add"]


def test_an_event_time_given_as_date_and_time_keeps_its_time():
    """{"date": "2026-12-11", "time": "16:30"} was read as the date alone, and "Recap" was put
    at 10 AM the next day instead of 4:30 PM."""
    from datetime import datetime

    from mavo.tasks import action_fields

    out = action_fields(
        "calendar.create",
        {"title": "Recap", "start": {"date": "2026-12-11", "time": "16:30"},
         "end": {"date": "2026-12-11", "time": "17:30"}},
    )
    start = datetime.fromisoformat(out["start"])
    assert out["summary"] == "Recap" and (start.day, start.hour, start.minute) == (11, 16, 30)
    assert start.tzinfo is not None
    # A date alone is not a time: left for a model to correct, never guessed.
    assert action_fields("calendar.create", {"start": {"date": "2026-12-11"}})["start"] == {
        "date": "2026-12-11"
    }


def test_a_notion_step_does_not_stop_to_ask_where():
    """A GATE database was ready to make, and the agent asked "workspace root or a named page?";
    nobody was there, so nothing was made. Unless a page is named, it goes at the top."""
    from mavo.task_plan import NOTION_WHERE, TaskPlan

    plan = TaskPlan.model_validate(
        {
            "title": "GATE",
            "deliver": "The database",
            "steps": [
                {
                    "id": "make",
                    "kind": "helper",
                    "title": "Create Notion database",
                    "instructions": "Create a Notion database of topics and marks.",
                }
            ],
        }
    )
    for _ in range(3):
        plan = TaskPlan.model_validate_json(plan.model_dump_json())
    step = plan.steps[0]
    assert step.kind == "agent" and "notion.create_database" in step.actions
    assert step.instructions.count(NOTION_WHERE) == 1


@pytest.mark.parametrize(
    "question,settles_itself",
    [
        ("Which primary official site should I use to fetch the GATE CSE syllabus PDF and the "
         "2016-2025 question papers?", True),
        ("Which parent location should host the new database: workspace root or a page?", True),
        ("Should I use the 2024 syllabus?", True),
        ("Which Google account should I use?", False),
        ("Which email address should I send it to?", False),
        ("When should I schedule it?", False),
        ("Which city are you travelling from?", False),
    ],
)
def test_an_agent_settles_which_source_to_use_itself(question, settles_itself):
    """Asked "Which official site should I use?", the person said the agent should work that
    out. Mavo tells it to decide; the person's own choices still come to them."""
    from mavo.tasks import PERSONAL_CHOICE, SELF_DECIDE

    assert bool(SELF_DECIDE.search(question) and not PERSONAL_CHOICE.search(question)) is (
        settles_itself
    )


def test_giving_up_without_trying_is_recognised():
    """A GATE researcher wrote this in seven seconds without one search; Mavo sends it back."""
    from mavo.tasks import GAVE_UP, WORK_TOOLS

    said = (
        "Unable to retrieve sufficient authoritative sources to construct the required GATE CSE "
        "syllabus and past-paper analysis database. The web search queries returned no public "
        "PDFs. Please provide access to specific PDFs."
    )
    assert GAVE_UP.search(said)
    assert not GAVE_UP.search("Algorithms carries 8 to 10 marks a year (2016-2025).")
    assert {"browser.search", "notion.create_database"} <= WORK_TOOLS


def test_a_slow_reply_is_not_called_unreachable():
    from mavo.model_router import too_slow

    assert "took too long" in too_slow("AIRouter") and "reachable" not in too_slow("AIRouter")


def test_an_action_written_as_text_is_read_as_its_object():
    """A Notion step failed on "actions.1: model_type": its second action was the text of one."""
    from mavo.crew_workers import parse_checkpoint

    checkpoint = parse_checkpoint(
        json.dumps(
            {
                "state": "continue",
                "summary": "Adding rows",
                "actions": [
                    {"operation": "browser.search", "arguments": {"query": "GATE"}},
                    json.dumps(
                        {"operation": "browser.fetch", "arguments": {"url": "https://x.example"}}
                    ),
                ],
            }
        ),
        None,
    )
    assert [a.operation for a in checkpoint.actions] == ["browser.search", "browser.fetch"]


def test_research_that_read_no_page_is_sent_back_to_read():
    from mavo.tasks import PAGE_READS, READ_FIRST

    assert "browser.fetch" in PAGE_READS and "browser.fetch" in READ_FIRST


@pytest.mark.parametrize(
    "answer,not_done",
    [
        ("Planned actions to locate the official syllabus. Two targeted searches will follow.",
         True),
        ("Further analysis required to fetch and parse all 10 years of papers.", True),
        ("Top laptops listed below. I will cite sources once pages are read in the next steps.",
         True),
        ("Pending further research to compile the complete dataset.", True),
        ("More research is needed to compare the remaining three hotels.", True),
        ("Planned next data-gathering actions. No dataset yet; awaiting results.", True),
        ("I need to read the existing database to get its rows before writing.", True),
        ("Let me fetch the comparison page first.", True),
        ("Now I have read 12 reviews: the best phone under 20000 is X (sources: a, b).", False),
        ("The three best-rated hotels in Goa under 5000 a night are A, B and C (sources: x, y).",
         False),
        ("Algorithms carries 8 to 10 marks a year (2016-2025), per two published analyses.",
         False),
        ("Ranked 12 note-taking apps by price and features; the table is below.", False),
    ],
)
def test_an_answer_that_only_says_what_is_still_to_do_is_sent_back(answer, not_done):
    """A researcher's "Planned actions to..." and another's "Further analysis required" were
    passed on as finished answers, for any subject."""
    from mavo.tasks import NOT_DONE_YET, ONLY_A_PLAN

    assert bool(ONLY_A_PLAN.search(answer[:300]) or NOT_DONE_YET.search(answer)) is not_done


def test_an_answer_in_mavos_own_envelope_is_shown_as_its_text():
    """A Notion task's result showed the person '{"protocol": "mavo.agent-turn", ...}'."""
    from mavo.tasks import clean_answer

    said = "Created the database with 24 rows."
    wrapped = json.dumps({"protocol": "mavo.agent-turn", "version": 1, "text": said})
    assert clean_answer(wrapped) == said
    assert clean_answer(f"Protocol: mavo.agent-turn\nVersion: 1\nText: {said}") == said
    assert clean_answer('{"rows": 24}') == '{"rows": 24}'  # any other JSON answer stays


def test_pages_read_with_a_search_count_as_reading(tmp_path):
    """A researcher whose searches brought back 203 pages was told it had read none."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from mavo.database import ActionRequest, Base
    from mavo.tasks import TaskRunner

    engine = create_engine(f"sqlite:///{tmp_path / 'x.db'}")
    Base.metadata.create_all(engine)
    runner = TaskRunner.__new__(TaskRunner)
    runner.factory = sessionmaker(engine)
    since = datetime.now(UTC) - timedelta(minutes=1)
    assert not runner.read_since("agent", since)
    with runner.factory() as session:
        for n, pages in enumerate(([], [{"url": "https://a.example", "view": "x"}])):
            session.add(
                ActionRequest(
                    crew_id="agent", operation="browser.search", arguments={"query": "q"},
                    account_subject="local", fingerprint=f"f{n}", status="completed",
                    result={"results": [], "pages": pages},
                )
            )
            session.commit()
            assert runner.read_since("agent", since) is bool(pages)


def test_a_step_whose_model_wrote_no_answer_is_done_by_another_model():
    """A research step's model wrote no answer twice; the whole GATE task failed in 51 seconds
    while other models were set up. The step goes to another model, once."""
    from types import SimpleNamespace

    from mavo.task_plan import TaskPlan
    from mavo.tasks import MODEL_FAULT, TaskRunner

    plan = TaskPlan.model_validate(
        {
            "title": "t",
            "deliver": "d",
            "steps": [{"id": "research", "kind": "helper", "title": "R", "instructions": "x"}],
        }
    )
    step = plan.steps[0]
    models = [
        SimpleNamespace(id=i, name=i, provider="airouter", model=i, credential_id=None)
        for i in ("thinker", "writer")
    ]
    runner = TaskRunner.__new__(TaskRunner)
    runner.models = lambda: models
    first = runner.route(plan, step, run_id="run").id
    switched = runner.other_model("run", plan, step)
    assert switched and runner.route(plan, step, run_id="run").id != first
    assert runner.other_model("run", plan, step) is None  # once only
    assert MODEL_FAULT.search("The model wrote no answer twice (it used its reply thinking).")
    assert not MODEL_FAULT.search("The provider rejected the saved API key")


def test_a_model_that_failed_a_step_is_not_given_the_rest_of_the_run():
    """A thinking model wrote no answer for one step, then for the Notion step after it."""
    from types import SimpleNamespace

    from mavo.task_plan import TaskPlan
    from mavo.tasks import TaskRunner

    plan = TaskPlan.model_validate(
        {
            "title": "t",
            "deliver": "d",
            "steps": [
                {"id": f"s{n}", "kind": "helper", "title": "R", "instructions": "x"}
                for n in range(4)
            ],
        }
    )
    models = [
        SimpleNamespace(id=i, name=i, provider="airouter", model=i, credential_id=None)
        for i in ("a", "b")
    ]
    runner = TaskRunner.__new__(TaskRunner)
    runner.models = lambda: models
    assert {runner.route(plan, s, run_id="run").id for s in plan.steps} == {"a", "b"}
    runner.avoid_in_run("run", "b")
    assert {runner.route(plan, s, run_id="run").id for s in plan.steps} == {"a"}
    runner.avoid_in_run("run", "a")  # the last model is always kept
    assert {runner.route(plan, s, run_id="run").id for s in plan.steps} == {"a"}
    # Another run is not affected.
    assert {runner.route(plan, s, run_id="other").id for s in plan.steps} == {"a", "b"}


def test_core_model_is_left_out_of_agent_work_when_there_is_another():
    from types import SimpleNamespace

    from mavo.crew_planner import agent_order

    class Session:
        def __init__(self, values):
            self.values = values

        def get(self, _model, key):
            value = self.values.get(key)
            return SimpleNamespace(value={"route_id": value}) if value else None

    routes = {"core": 1, "small": 2, "other": 3}
    order = agent_order(Session({"planning-route": "core", "agent-route": "small"}), routes)
    assert order == ["small", "other"]
    assert agent_order(Session({"planning-route": "core"}), {"core": 1}) == ["core"]


def test_need_further_details_is_giving_up():
    from mavo.tasks import GAVE_UP

    assert GAVE_UP.search("Need further details.")
    assert not GAVE_UP.search("The two cheapest flights are listed with full details below.")


@pytest.mark.parametrize(
    "question,settles_itself",
    [
        ("Please provide the source output (or confirm where to fetch the 2016-2025 GATE CSE "
         "papers) so I can populate the dataset.", True),
        ("Can you share the PDF links for the papers?", True),
        ("Please send me your resume file.", False),
    ],
)
def test_where_to_find_public_material_is_never_asked(question, settles_itself):
    from mavo.tasks import PERSONAL_CHOICE, SELF_DECIDE

    assert bool(SELF_DECIDE.search(question) and not PERSONAL_CHOICE.search(question)) is (
        settles_itself
    )


def test_a_step_that_collects_sources_searches_for_them():
    """"Collect syllabus and PYQ sources" was planned with no tools: it answered "no data to
    process", and the next step asked the person where to fetch the papers."""
    from mavo.task_plan import TaskPlan

    plan = TaskPlan.model_validate(
        {
            "title": "GATE",
            "deliver": "d",
            "steps": [
                {
                    "id": "sources",
                    "kind": "helper",
                    "title": "Collect syllabus and PYQ sources",
                    "instructions": "Collect syllabus and PYQ sources",
                },
                {
                    "id": "analysis",
                    "kind": "helper",
                    "title": "Analyse",
                    "instructions": "Using only the supplied source output, build a dataset",
                    "uses": ["sources"],
                },
            ],
        }
    )
    sources, analysis = plan.steps
    assert sources.kind == "agent" and set(sources.actions) == {"browser.search", "browser.fetch"}
    assert analysis.kind == "helper" and not analysis.actions


def test_research_that_gives_up_on_the_official_site_is_sent_to_dig_deeper():
    """A researcher found the official site broken, answered "no other trusted source is
    available", and the task made an empty Notion database and called it done."""
    from mavo.task_plan import RESEARCH_WAY
    from mavo.tasks import DIG_DEEPER, GAVE_UP

    said = (
        "Current browsing access is blocked for the official IIT KGP site (certificate issue) "
        "and the PDF cache confirms no other trusted source is available."
    )
    assert GAVE_UP.search(said)
    assert not GAVE_UP.search("Algorithms carries 8 marks on average (2016-2025), per GATE Overflow.")
    assert "secondary" in DIG_DEEPER and "secondary" in RESEARCH_WAY


def test_collect_previous_year_questions_is_a_research_step():
    from mavo.task_plan import TaskPlan

    step = TaskPlan.model_validate(
        {
            "title": "t",
            "deliver": "d",
            "steps": [
                {
                    "id": "pyq",
                    "kind": "helper",
                    "title": "Collect previous-year questions",
                    "instructions": "Collect previous-year questions",
                }
            ],
        }
    ).steps[0]
    assert step.kind == "agent" and "browser.fetch" in step.actions


def test_a_research_and_notion_step_given_only_notion_can_search_the_web():
    """GATE run 16: one step to research and build the database, with Notion tools only."""
    from mavo.task_plan import TaskPlan

    step = TaskPlan.model_validate(
        {
            "title": "t",
            "deliver": "d",
            "steps": [
                {
                    "id": "research_create",
                    "kind": "agent",
                    "title": "Research GATE CSE papers and build the Notion database",
                    "instructions": "Analyze the syllabus and previous question papers.",
                    "actions": ["notion.search", "notion.create_database"],
                }
            ],
        }
    ).steps[0]
    assert {"browser.search", "browser.fetch", "notion.create_database"} <= set(step.actions)
    assert "browser.open" not in step.actions and step.calls >= 10


def test_wrong_action_details_are_the_agents_to_correct():
    """A researcher's page read with the wrong details stopped a whole task as "needs you"."""
    from mavo.google_actions import ActionSlip, slip_words, validate_arguments

    with pytest.raises(ValueError) as wrong:
        validate_arguments("browser.fetch", {"urls": ["https://a.example"]})
    said = slip_words(wrong.value)
    assert "url" in said and "urls" in said and "https://a.example" not in said
    assert issubclass(ActionSlip, Exception)


@pytest.mark.parametrize(
    "question,to_person",
    [
        ("Do you need a full table of all topics with weightages or a summary of key topics?",
         False),
        ("Which primary official site should I use?", False),
        ("Do you prefer a table or a list?", False),
        ("Workspace root or a named page?", False),
        ("What city are you in?", True),
        ("Which Google account should I use?", True),
        ("Should I send the email now?", True),
        ("Please send me your resume file.", True),
        ("When should I schedule it?", True),
    ],
)
def test_only_the_persons_own_questions_reach_them(question, to_person):
    """The person asked for a result, not for choices: only what is theirs (their accounts and
    things, who gets something, money, when, a send or purchase) reaches them."""
    from mavo.tasks import PERSONAL_CHOICE

    assert bool(PERSONAL_CHOICE.search(question)) is to_person


def test_actions_under_another_name_are_its_actions():
    from mavo.crew_workers import parse_checkpoint

    checkpoint = parse_checkpoint(
        json.dumps(
            {
                "state": "continue",
                "summary": "Searching",
                "planned_actions": [
                    {"operation": "browser.search", "arguments": {"query": "GATE syllabus"}}
                ],
            }
        ),
        None,
    )
    assert [a.operation for a in checkpoint.actions] == ["browser.search"]
    # Both, as a CAT syllabus search wrote them: the later ones follow, once each; words about
    # them are not actions.
    search = {"operation": "browser.search", "arguments": {"query": "CAT syllabus"}}
    fetch = {"operation": "browser.fetch", "arguments": {"url": "https://iimcat.ac.in/"}}
    both = parse_checkpoint(
        json.dumps(
            {
                "state": "continue",
                "summary": "Searching",
                "actions": [search],
                "planned_actions": [search, fetch, "then read the official page"],
            }
        ),
        None,
    )
    assert [a.operation for a in both.actions] == ["browser.search", "browser.fetch"]


def test_a_search_on_a_site_that_does_not_exist_is_made_without_it(monkeypatch):
    from mavo import web_fetch
    from mavo.desktop_actions import DesktopActions

    asked = []

    async def search(query, recent=None):
        asked.append(query)
        if "site:" in query:
            return {"url": "u", "results": []}
        found = [{"title": "T", "url": "https://a.example", "snippet": ""}]
        return {"url": "u", "results": found}

    async def no_pages(self, results, rule):
        return []

    monkeypatch.setattr(web_fetch, "search_web", search)
    monkeypatch.setattr(DesktopActions, "read_results", no_pages)
    desktop = DesktopActions.__new__(DesktopActions)
    found = asyncio.run(desktop.real_search_plainly({"query": "GATE syllabus site:x.ac.in"}))
    assert asked == ["GATE syllabus site:x.ac.in", "GATE syllabus"]
    assert found["searched_as"] == "GATE syllabus" and found["results"]


def test_waiting_for_permission_to_read_public_pages_is_giving_up():
    from mavo.tasks import DIG_DEEPER, GAVE_UP

    said = (
        "Awaiting authorization to fetch the official GATE CSE syllabus and past question-papers."
        " Please grant permission to access the IISc and IIT websites."
    )
    assert GAVE_UP.search(said) and "no one's permission" in DIG_DEEPER


def test_a_one_time_task_asks_first_only_for_what_reaches_people_or_cannot_be_undone():
    from mavo.tasks import ASK_FIRST

    for asks in ("gmail.send", "whatsapp.send_message", "slack.send_message", "calendar.delete",
                 "files.delete", "gmail.trash", "calendar.invite", "project.run"):
        assert asks in ASK_FIRST, asks
    # A command line is gated by its safety reviewer, which asks the person when unsure.
    for free in ("browser.search", "browser.fetch", "notion.create_page", "gmail.draft",
                 "calendar.create", "tasks.create", "files.write", "user.remind", "terminal.run"):
        assert free not in ASK_FIRST, free


def test_database_columns_in_notions_api_shape_become_the_line_its_tool_takes():
    """Three tries to make a database failed on the column format; the agent then made a
    "tasks" database with the wrong columns, twice."""
    from mavo.mcp_connectors import database_tidied

    made = database_tidied({
        "parent": {"type": "workspace", "workspace": True},
        "title": "Laptops",
        "schema": {
            "Model": {"title": {}},
            "Brand": {"title": {}},
            "Price": {"number": {"format": "rupee"}},
            "Tier": {"select": {"options": [{"name": "Budget", "color": "green"},
                                            {"name": "Mid, upper", "color": "neon"}]}},
            "Tags": {"type": "multi_select", "multi_select": {"options": []}},
            "Notes": "rich_text",
            "Weird": {"rollup": {}},
        },
    })
    assert "parent" not in made  # the top of the workspace is where it goes with none
    assert made["schema"] == (
        'CREATE TABLE ("Model" TITLE, "Brand" RICH_TEXT, "Price" NUMBER FORMAT \'rupee\', '
        "\"Tier\" SELECT('Budget':green, 'Mid upper'), \"Tags\" RICH_TEXT, \"Notes\" RICH_TEXT)"
    )
    # The whole request written inside schema, as JSON text.
    inner = database_tidied({"schema": json.dumps(
        {"title": "Visa rules", "properties": {"Country": {"type": "title"}}}
    )})
    assert inner == {"title": "Visa rules", "schema": 'CREATE TABLE ("Country" TITLE)'}
    # Already the tool's own line, or a page parent: left as written.
    page = "43128fe0-0bf6-8129-9131-e8b487d3e677"
    ddl = {"parent": {"page_id": page}, "schema": 'CREATE TABLE ("Name" TITLE)'}
    assert database_tidied(ddl) == ddl


def test_database_lines_written_the_sql_way_are_what_notion_takes():
    """A small model wrote "Subtopic" TEXT and a made-up parent ("memory"), and Notion refused
    them nine times in one step."""
    from mavo.mcp_connectors import database_tidied

    made = database_tidied({
        "title": "Topics",
        "parent": "memory",
        "instructions_version": "1",
        "database_type": "",
        "schema": 'CREATE TABLE ("Topic" TEXT, "Subject" SELECT(), "Subtopic" VARCHAR, '
        '"Marks" INTEGER, "Done" BOOLEAN, "Years" MULTI_SELECT())',
    })
    assert made == {
        "title": "Topics",
        "schema": 'CREATE TABLE ("Topic" TITLE, "Subject" SELECT, "Subtopic" RICH_TEXT, '
        '"Marks" NUMBER, "Done" CHECKBOX, "Years" MULTI_SELECT)',
    }
    fake = database_tidied({"parent": {"page_id": "memory"}, "schema": 'CREATE TABLE ("A" TITLE)'})
    assert "parent" not in fake
    # Words Notion takes are kept as written.
    kept = """CREATE TABLE ("Name" TITLE, "Price" NUMBER FORMAT 'rupee', "Tier" SELECT('A':blue))"""
    assert database_tidied({"schema": kept})["schema"] == kept


def test_the_same_database_is_made_once_by_one_agent(tmp_path):
    """A small model made the same Notion database five times in one step, each try a little
    different. A second one with the same title by the same agent is the first one."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from mavo.database import ActionRequest, Base
    from mavo.google_actions import ActionDraft, made_before

    engine = create_engine(f"sqlite:///{(tmp_path / 'm.db').as_posix()}")  # no crews needed
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as session:
        session.add(ActionRequest(
            crew_id="c1", source="crew", generation=1, account_subject="n",
            operation="notion.create_database", arguments={"title": "GATE Topics"},
            fingerprint="f1", status="completed",
        ))
        session.commit()
        again = ActionDraft.model_construct(
            operation="notion.create_database", arguments={"title": " gate topics "}
        )
        assert made_before(session, "c1", again).fingerprint == "f1"
        assert made_before(session, "c2", again) is None  # another agent's is not this one's
        other = ActionDraft.model_construct(
            operation="notion.create_database", arguments={"title": "Other"}
        )
        assert made_before(session, "c1", other) is None


def test_a_step_that_makes_a_database_can_fill_it():
    """A step given only "create database" made an empty one and called the task done."""
    from mavo.task_plan import NOTION_ROWS, TaskPlan

    step = TaskPlan.model_validate({"title": "t", "deliver": "d", "steps": [
        {"id": "db", "kind": "agent", "title": "Create the Notion database",
         "instructions": "Create it from the rows supplied by the previous step.",
         "actions": ["notion.create_database", "notion.search"]},
    ]}).steps[0]
    assert {"notion.create_database", "notion.create_page", "notion.fetch"} <= set(step.actions)
    assert step.instructions.count(NOTION_ROWS) == 1


def test_one_title_column_in_a_database_line():
    """Notion refused "Multiple title properties provided"."""
    from mavo.mcp_connectors import database_tidied

    made = database_tidied({"schema": 'CREATE TABLE ("Subject" TITLE, "Topic" title, "N" NUMBER)'})
    assert made["schema"] == 'CREATE TABLE ("Subject" TITLE, "Topic" RICH_TEXT, "N" NUMBER)'


def test_an_action_written_as_the_reply_itself_is_its_action():
    """A Notion step failed on "extra 'plan_step'; extra 'replaces'; extra 'why'"."""
    from mavo.crew_workers import parse_checkpoint

    flat = parse_checkpoint(json.dumps({
        "state": "continue", "summary": "Adding the rows",
        "operation": "browser.fetch", "arguments": {"url": "https://a.example/"},
        "plan_step": "s1", "why": "read it",
    }), None)
    assert [(a.operation, a.why) for a in flat.actions] == [("browser.fetch", "read it")]
    stray = parse_checkpoint(json.dumps({
        "state": "wait_for_next_review", "summary": "Done", "why": "x", "plan_step": "s1",
        "replaces": None,
    }), None)
    assert stray.actions == [] and stray.summary == "Done"


@pytest.mark.parametrize(
    "rows,unsure",
    [
        # Refused by the service: it did not happen, nothing to check.
        ([("notion.create_database", "failed", 'Notion: {"code":"validation_error"}')], False),
        # Cut off: it may have happened.
        ([("notion.create_database", "failed", "Notion took too long to answer")], True),
        ([("notion.create_page", "completed", None)], True),
    ],
)
def test_only_changes_that_may_have_happened_stop_a_task_for_a_check(tmp_path, rows, unsure):
    """A Notion change Notion refused stopped a task with "Review uncertain tool outcomes", and
    the person was not told what to check."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from mavo.database import ActionRequest, Base, TaskRun
    from mavo.tasks import TaskRunner

    engine = create_engine(f"sqlite:///{tmp_path / 'x.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine)
    with factory() as session:
        run = TaskRun(
            id="run", title="t", request="r", plan={}, status="running",
            steps=[{"id": "db", "title": "Create the Notion database", "kind": "agent",
                    "status": "failed"}],
        )
        session.add(run)
        for n, (op, status, error) in enumerate(rows):
            session.add(ActionRequest(crew_id="agent", operation=op, arguments={},
                                      account_subject="notion", fingerprint=f"f{n}",
                                      status=status, error=error))
        session.commit()
        TaskRunner.mark_uncertain(session, "run", "db", "agent")
        session.commit()
        run = session.get(TaskRun, "run")
        assert bool(run.steps[0].get("interrupted")) is unsure
        if unsure:
            said = TaskRunner.unsure_words(session, run)
            assert said.startswith('"Create the Notion database" stopped partway.')
            assert "Create a Notion" in said and "nothing is done twice" in said
            assert "uncertain tool outcomes" not in said


def test_new_notion_pages_are_titled_the_way_their_tool_takes():
    """Notion refused a page written {"title": ..., "content": ...}: "'title' was unexpected"."""
    from mavo.mcp_connectors import pages_tidied

    one = pages_tidied({"title": "GATE Prep", "content": "## Weightage"})
    assert one == {"pages": [{"content": "## Weightage", "properties": {"title": "GATE Prep"}}]}
    each = pages_tidied({"pages": [{"title": "A", "content": "x"}, {"properties": {"title": "B"}}]})
    assert each["pages"] == [
        {"content": "x", "properties": {"title": "A"}},
        {"properties": {"title": "B"}},
    ]
    kept = {"parent": {"page_id": "p"}, "pages": [{"properties": {"title": "C"}}]}
    assert pages_tidied(kept) == kept
