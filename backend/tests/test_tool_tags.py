"""Tool discovery uses fixture accounts only. No live provider or model calls."""

from mavo.database import CrewInstance
from mavo.resource_pool import set_level
from tests.test_desk import Desk


def indexed(client, auth, crew_id=None):
    response = client.get(
        "/api/v1/tool-tags", headers=auth, params={"crew_id": crew_id} if crew_id else {}
    )
    assert response.status_code == 200, response.text
    return {tag["id"]: tag for tag in response.json()["tags"]}


def test_tools_are_authenticated_and_do_not_call_a_model(client, auth, monkeypatch):
    runtime = client.app.state.crew_runtime

    async def never(*args, **kwargs):
        raise AssertionError("Catalog browsing must not call AI")

    monkeypatch.setattr(runtime.router, "chat", never)
    assert client.get("/api/v1/tool-tags").status_code == 401
    tags = indexed(client, auth)
    assert not tags["find_free_times"]["available"]
    assert all(
        not tags[key]["uses_model"]
        for key in ("find_free_times", "when", "where", "remember", "ask_you", "done")
    )
    assert tags["summarise"]["uses_model"]
    assert "gmail.send" not in tags  # no fake connection


def test_calendar_tools_require_account_consent_crew_access_and_pool_access(
    client, auth, monkeypatch
):
    desk = Desk(client, auth, monkeypatch, [])
    monkeypatch.setattr(
        desk.runtime.google_pool.auth,
        "status",
        lambda: {"signed_in": True, "capabilities": ["calendar:read", "calendar:write"]},
    )
    assert indexed(client, auth)["find_free_times"]["available"]
    assert not indexed(client, auth, desk.crew_id)["find_free_times"]["available"]
    with desk.runtime.factory() as session:
        crew = session.get(CrewInstance, desk.crew_id)
        crew.permissions = [*crew.permissions, "google:calendar:read"]
        session.commit()
    tags = indexed(client, auth, desk.crew_id)
    assert tags["find_free_times"]["available"]
    assert "calendar.create" not in tags  # read access does not become write access
    with desk.runtime.factory() as session:
        set_level(session, "calendar", "off")
    assert "off" in indexed(client, auth, desk.crew_id)["find_free_times"]["blocked"]


def test_account_write_consent_alone_does_not_enable_action(client, auth, monkeypatch):
    runtime = client.app.state.crew_runtime
    monkeypatch.setattr(
        runtime.google_pool.auth,
        "status",
        lambda: {"signed_in": True, "capabilities": ["calendar:read", "calendar:write"]},
    )
    tag = indexed(client, auth)["calendar.create"]
    assert not tag["available"] and "Enable this action" in tag["blocked"]
    assert not tag["uses_model"]  # execution is code; policy still applies
    assert tag["required_capabilities"] == ["google:calendar:write"]
    assert tag["input_schema"]["additionalProperties"] is False
    assert tag["result_contract"] and tag["verification"] == "read_back_verified"
    assert tag["retry_policy"] == "reconcile_before_retry"


def test_unknown_crew_is_not_replaced_with_workspace_access(client, auth):
    assert client.get("/api/v1/tool-tags?crew_id=missing", headers=auth).status_code == 404


def test_query_tags_show_real_arguments_and_do_not_promote_header_consent(
    client, auth, monkeypatch
):
    runtime = client.app.state.crew_runtime
    caps = ["gmail:read"]
    monkeypatch.setattr(
        runtime.google_pool.auth, "status", lambda: {"signed_in": True, "capabilities": caps}
    )
    tags = indexed(client, auth)
    assert tags["gmail.get"]["available"]
    assert not tags["gmail.search"]["available"]
    assert "gmail:body" in tags["gmail.search"]["blocked"]
    assert {"on", "from_day", "to_day", "from_address", "page_token"} <= set(
        tags["gmail.search"]["parameters"]
    )
    assert "calendar.search" not in tags  # no account consent; not falsely connected
    caps.append("gmail:body")
    assert indexed(client, auth)["gmail.search"]["available"]
