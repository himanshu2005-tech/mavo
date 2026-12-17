"""Registry inventory and executor contracts. Temporary DBs/mocked providers only."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from types import SimpleNamespace
from typing import get_args

import pytest
from pydantic import ValidationError

from mavo.action_registry import (
    ACTION_SPECS,
    CATALOG,
    READ_ACTIONS,
    argument_models,
    build_registry,
    get_action,
)
from mavo.action_results import ActionReceipt, receipt_for, validate_result
from mavo.connectors.catalog import ACTIONS, action_grant, provider_for
from mavo.google_actions import MODELS, ActionDraft, ActionPolicyError, Operation
from tests.test_actions import action_env  # noqa: F401


def test_every_advertised_action_has_one_schema_policy_adapter_and_result_contract():
    # 63 with mark unread, star, unstar, back to inbox, invite; 12 more for Notion and Slack (MCP);
    # one to read a page without the browser; one to delete old temp files.
    assert len(ACTION_SPECS) == 100
    assert set(CATALOG) == set(MODELS) == set(get_args(Operation)) == set(ACTION_SPECS)
    from mavo.action_rules import CATALOG as policies
    from mavo.verification_preview import PREVIEW_ACTIONS
    from mavo.verification_preview import READ_ACTIONS as preview_reads

    assert policies is CATALOG
    assert preview_reads == READ_ACTIONS
    assert set(PREVIEW_ACTIONS) | READ_ACTIONS == set(ACTION_SPECS)
    from mavo.action_rules import ALWAYS_ASKS
    from mavo.projects import NEEDS_APPROVAL

    assert ALWAYS_ASKS == {"files.delete"}
    assert NEEDS_APPROVAL == {"project.run"}
    for key, spec in ACTION_SPECS.items():
        assert key == spec.operation
        assert spec.grant == action_grant(key)
        assert spec.provider == provider_for(key)
        assert spec.input_model() is MODELS[key]
        assert spec.label and spec.group and spec.result_contract
        details = spec.describe()
        assert details["input_schema"]["additionalProperties"] is False
        assert details["output_schema"] == ActionReceipt.model_json_schema()
        assert details["required_capabilities"] == [spec.grant]
        assert details["retry_policy"] in {"read_after_policy_recheck", "reconcile_before_retry"}
    assert set(ACTIONS) == {k for k, spec in ACTION_SPECS.items() if spec.adapter == "connector"}


def test_adapter_model_catalogs_cannot_silently_add_unregistered_tools():
    from mavo.action_inputs import MODELS as services
    from mavo.connectors.actions import MODELS as connectors
    from mavo.desktop_actions import DESKTOP_MODELS
    from mavo.local_files import FILE_MODELS
    from mavo.pc_controls import PC_MODELS
    from mavo.projects import PROJECT_MODELS

    expected = set(services) | set(connectors) | set(DESKTOP_MODELS) | set(FILE_MODELS)
    expected |= set(PC_MODELS) | set(PROJECT_MODELS) | {"helper.ask"}
    assert expected == set(ACTION_SPECS)
    with pytest.raises(TypeError):
        argument_models()["invented.tool"] = object
    sample = get_action("gmail.send")
    with pytest.raises(ValueError, match="Duplicate"):
        build_registry([sample, sample])
    with pytest.raises(ValueError, match="Incomplete"):
        build_registry([replace(sample, capability="")])


@pytest.mark.parametrize("operation", sorted(ACTION_SPECS))
def test_model_cannot_embed_approval_or_an_unknown_argument_in_any_action(operation):
    with pytest.raises(ValidationError):
        ActionDraft(operation=operation, arguments={"approved": True, "approval_id": "forged"})


def test_model_cannot_add_approval_at_the_action_envelope_boundary():
    with pytest.raises(ValidationError):
        ActionDraft(operation="tasks.create", arguments={"title": "Pack"}, approved=True)
    with pytest.raises(ValidationError):
        ActionDraft(operation="invented.send", arguments={})


@pytest.mark.parametrize("operation", [k for k, s in ACTION_SPECS.items() if s.adapter == "google"])
def test_provider_contract_rejects_fabricated_wrong_or_malformed_success(operation):
    spec = get_action(operation)
    for result in [
        {},
        {"id": True},
        {"id": "x", "verification": "done"},
        {"id": "x", "verification": spec.verification, "ok": False},
    ]:
        with pytest.raises(ValueError):
            validate_result(operation, {}, result)
    if operation != "gmail.draft":
        assert validate_result(operation, {}, {"id": "x", "verification": spec.verification})
    with pytest.raises(ValueError):
        validate_result(
            operation, {"item_id": "expected"}, {"id": "another", "verification": spec.verification}
        )


def test_draft_evidence_is_not_a_sent_email_or_a_completed_goal():
    action = SimpleNamespace(
        id="a",
        operation="gmail.draft",
        status="completed",
        arguments={},
        result={
            "id": "d",
            "message_id": "m",
            "verification": "draft_created_not_sent",
            "body": "NEVER_COPY_PRIVATE_CONTENT",
            "token": "NEVER_COPY_TOKEN",
        },
    )
    receipt = receipt_for(action)
    assert receipt["verification"] == "verified"
    assert not receipt["goal_verified"]
    assert "NEVER_COPY" not in json.dumps(receipt)
    action.operation = "gmail.send"
    action.result = {"id": "m", "verification": "provider_acknowledged"}
    assert receipt_for(action)["verification"] == "acknowledged"  # not delivered/read


def test_github_numeric_identifiers_are_not_confused_with_google_ids_or_booleans():
    valid = {"id": 42, "verification": "read_back_verified"}
    assert validate_result("github.create_issue", {}, valid) is valid
    for identifier in [True, False, 0, -1]:
        with pytest.raises(ValueError):
            validate_result("github.create_issue", {}, {**valid, "id": identifier})
    with pytest.raises(ValueError):
        validate_result("tasks.create", {}, valid)


def test_login_wall_read_is_not_misrepresented_as_goal_success():
    action = SimpleNamespace(
        id="a",
        operation="browser.read",
        status="completed",
        arguments={},
        result={
            "url": "https://example.org",
            "sign_in_required": True,
            "text": "PRIVATE",
            "verification": "local_tool_result",
        },
    )
    receipt = receipt_for(action)
    assert receipt["blockers"] == ["sign_in_required"]
    assert receipt["verification"] == "adapter_reported"
    assert receipt["recovery"] == "review"
    assert not receipt["goal_verified"] and "PRIVATE" not in json.dumps(receipt)


def test_preview_unknown_and_legacy_results_are_not_promoted_to_verified():
    action = SimpleNamespace(
        id="a",
        operation="tasks.create",
        status="previewed",
        arguments={},
        result={"verification": "validated_proposal_only"},
    )
    assert receipt_for(action)["verification"] == "not_executed"
    action.status = "unknown"
    assert receipt_for(action)["recovery"] == "reconcile"
    action.status = "completed"
    assert receipt_for(action)["verification"] == "unverified"
    action.result = ["old malformed audit result"]
    assert receipt_for(action)["verification"] == "unverified"
    action.operation = "retired.action"
    assert receipt_for(action)["blockers"] == ["unsupported_operation"]


def test_bypassing_pydantic_constructor_does_not_bypass_proposal_validation(action_env):
    _, _, engine, provider = action_env
    forged = ActionDraft.model_construct(operation="gmail.send", arguments={"approved": True})
    with pytest.raises(ActionPolicyError, match="do not fit"):
        engine.propose(forged)
    assert not provider["writes"]


def test_malformed_adapter_result_is_unknown_and_never_automatically_replayed(
    action_env, monkeypatch
):
    client, auth, engine, provider = action_env
    calls = []

    async def malformed(action):
        calls.append(action.id)
        return {"id": True, "verification": "read_back_verified"}

    monkeypatch.setattr(engine, "perform", malformed)
    action = engine.propose(ActionDraft(operation="tasks.create", arguments={"title": "Pack"}))
    result = client.portal.call(engine.maybe_execute, action["id"])
    assert result["status"] == "unknown"
    assert result["receipt"]["recovery"] == "reconcile"
    assert not result["receipt"]["goal_verified"]
    client.portal.call(engine.maybe_execute, action["id"])
    restored = next(
        r for r in client.get("/api/v1/actions", headers=auth).json() if r["id"] == action["id"]
    )
    assert restored["receipt"] == result["receipt"]
    assert calls == [action["id"]] and not provider["writes"]


def test_concurrent_duplicate_assignment_has_one_durable_action_id(action_env):
    from sqlalchemy import select

    from mavo.database import ActionRequest, CrewInstance

    client, auth, engine, provider = action_env
    with engine.factory() as session:
        crew = CrewInstance(
            name="Packing",
            template_id="schedule",
            status="active",
            responsibilities="Prepare a packing task",
            provider="ollama",
            model="test",
            permissions=["model:invoke", "google:tasks:write"],
        )
        session.add(crew)
        session.commit()
        crew_id, generation = crew.id, crew.runtime_generation
    client.put(
        "/api/v1/action-policies",
        headers=auth,
        json={
            "operation": "tasks.create",
            "crew_id": crew_id,
            "rule": {"enabled": True, "mode": "unrestricted"},
        },
    ).raise_for_status()
    with engine.factory() as session:
        generation = session.get(CrewInstance, crew_id).runtime_generation

    def propose(_):
        return engine.propose(
            ActionDraft(operation="tasks.create", arguments={"title": "Pack"}),
            crew_id,
            generation,
            event_key="same-assignment",
        )["id"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = list(pool.map(propose, range(4)))
    assert len(set(ids)) == 1
    with engine.factory() as session:
        assert len(session.scalars(select(ActionRequest)).all()) == 1
    assert not provider["writes"]


@pytest.mark.parametrize(
    "field,value", [("notes", "WRONG"), ("due", "2026-11-03T00:00:00Z"), ("id", "another-task")]
)
def test_task_readback_must_match_requested_details(action_env, field, value):
    import httpx

    client, _, engine, provider = action_env

    async def handler(request):
        if request.method == "POST":
            provider["writes"].append(request)
        item = {"id": "task-1", "title": "Pack", "notes": "Passport", "due": "2026-11-02T00:00:00Z"}
        if request.method == "GET":
            item[field] = value
        return httpx.Response(200, json=item)

    engine.auth.transport = httpx.MockTransport(handler)
    action = engine.propose(
        ActionDraft(
            operation="tasks.create",
            arguments={"title": "Pack", "notes": "Passport", "due": "2026-11-02"},
        )
    )
    outcome = client.portal.call(engine.maybe_execute, action["id"])
    assert outcome["status"] == "unknown"
    assert outcome["receipt"]["recovery"] == "reconcile"
    client.portal.call(engine.maybe_execute, action["id"])
    assert len(provider["writes"]) == 1


@pytest.mark.parametrize("payload", [[], None, {"id": True}, {"id": "draft", "message": None}])
def test_malformed_http_success_is_unknown_instead_of_a_server_error(action_env, payload):
    import httpx

    client, _, engine, provider = action_env

    async def handler(request):
        provider["writes"].append(request)
        return httpx.Response(200, json=payload)

    engine.auth.transport = httpx.MockTransport(handler)
    action = engine.propose(
        ActionDraft(
            operation="gmail.draft",
            arguments={
                "to": "fixture@example.com",
                "subject": "Fixture",
                "body": "Synthetic only",
            },
        )
    )
    outcome = client.portal.call(engine.maybe_execute, action["id"])
    assert outcome["status"] == "unknown"
    assert outcome["receipt"]["recovery"] == "reconcile"
    client.portal.call(engine.maybe_execute, action["id"])
    assert len(provider["writes"]) == 1
