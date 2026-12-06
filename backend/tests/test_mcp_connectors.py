"""Notion and Slack through their MCP servers: actions, permissions, sign-in rules and calls.
No real account or network: the MCP session is replaced where a call would go out."""

import asyncio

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
        return await work(S()), None

    monkeypatch.setattr(mcp, "_session", session)
    yield hub, mcp, calls
    mcp.disconnect("notion")


def test_a_call_checks_the_tools_schema_and_returns_untrusted_text(connected):
    hub, mcp, calls = connected
    assert hub.status("notion")["connected"]
    assert "notion:read" in hub.status("notion")["capabilities"]
    out = asyncio.run(mcp.call("notion.search", {"query": "project plan"}))
    assert calls == [("notion-search", {"query": "project plan"})]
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
    assert calls[-1] == ("notion-search", {"query": "roadmap"}) and len(guarded) == 2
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


def test_a_one_time_agent_keeps_slack_reads_but_not_sends():
    """'what did I miss on Slack today' was planned with no tools: every connector action was
    taken from one-time agents, reads too, and it reported it could read nothing."""
    from mavo.task_plan import TaskStep

    step = TaskStep(id="s1", kind="agent", title="Read Slack", instructions="Catch up",
                    actions=["slack.search", "slack.read_channel", "slack.send_message", "notion.search"])
    assert step.actions == ["slack.search", "slack.read_channel", "notion.search"]
    assert step.kind == "agent"
