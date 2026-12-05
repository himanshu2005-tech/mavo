"""Approval/session tests with fake browser execution; never touches real accounts."""

import asyncio
from types import SimpleNamespace

import pytest

from mavo.database import ActionRequest, WorkspaceSetting
from tests.test_actions import action_env, propose  # noqa: F401


@pytest.mark.parametrize("change", ["none", "read", "closed", "owner", "url", "legacy"])
def test_approved_browser_action_is_bound_to_its_original_page(action_env, monkeypatch, change):
    client, auth, engine, _ = action_env
    engine.desktop.snapshot_token = "read-1"
    engine.desktop.snapshot_url = "https://example.com/form"
    engine.desktop.browser_owner = "core"
    engine.desktop.snapshot_targets = {"e1": "Open jobs filter"}
    engine.desktop.page = SimpleNamespace(
        url="https://example.com/form", is_closed=lambda: change == "closed"
    )
    executed = []

    async def perform(action, rule, guard):
        guard()
        executed.append(action.id)
        return {"clicked": True}

    monkeypatch.setattr(engine.desktop, "perform", perform)
    assert (
        client.put(
            "/api/v1/action-policies",
            headers=auth,
            json={
                "operation": "browser.click",
                "rule": {"enabled": True, "mode": "unrestricted", "ask": True},
            },
        ).status_code
        == 200
    )
    action_id = propose(action_env, "browser.click", {"ref": "e1"})
    policy = next(
        p
        for p in client.get("/api/v1/action-policies", headers=auth).json()["actions"]
        if p["operation"] == "browser.click"
    )
    assert policy["read_only"] is False and policy["confirmation"] == "every_time"
    with engine.factory() as session:
        assert session.get(ActionRequest, action_id).status == "pending"
        # What it does, where: Click "Open jobs filter" (site).
        assert '"Open jobs filter"' in session.get(ActionRequest, action_id).target_summary
        assert (
            session.get(WorkspaceSetting, f"browser-context:{action_id}").value["token"] == "read-1"
        )
        if change == "legacy":
            session.delete(session.get(WorkspaceSetting, f"browser-context:{action_id}"))
            session.commit()
    if change == "read":
        engine.desktop.snapshot_token = "read-2"
    if change == "owner":
        engine.desktop.browser_owner = "another-crew"
    if change == "url":
        engine.desktop.page.url = "https://example.com/different"
    assert client.post(f"/api/v1/actions/{action_id}/approve", headers=auth).status_code == 200

    async def settled():
        for _ in range(100):
            with engine.factory() as session:
                status = session.get(ActionRequest, action_id).status
            if status not in {"pending", "executing"}:
                return
            await asyncio.sleep(0.01)
        pytest.fail("Approval execution did not settle")

    client.portal.call(settled)
    with engine.factory() as session:
        row = session.get(ActionRequest, action_id)
        if change == "none":
            assert row.status == "completed", row.error
            assert executed == [action_id]
        else:
            assert row.status == "failed", row.error
            assert (
                "no verified page context" if change == "legacy" else "page changed or closed"
            ) in row.error
            assert not executed
