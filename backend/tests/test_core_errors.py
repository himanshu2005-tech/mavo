"""Failure diagnosis across the publisher -> desktop boundary; no live model calls."""

import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from mavo.coordinator_client import CoordinatorUnavailable
from mavo.publisher_gateway import GatewaySettings, create_gateway
from tests.test_publisher_gateway import Identity, payload


def model_gateway(tmp_path, handler):
    settings = GatewaySettings(
        _env_file=None,
        data_dir=tmp_path,
        firebase_project_id="test-project",
        api_key="private-test-key",
    )
    return TestClient(create_gateway(settings, httpx.MockTransport(handler), Identity()))


@pytest.mark.parametrize(
    "status,code",
    [
        (400, "core_provider_request"),
        (401, "core_provider_key"),
        (403, "core_provider_key"),
        (402, "core_provider_credits"),
        (404, "core_model_unavailable"),
        (429, "core_provider_rate_limit"),
        (500, "core_provider_unavailable"),
    ],
)
def test_provider_failures_are_explicit_redacted_and_durable(tmp_path, status, code):
    calls = []

    def provider(request):
        calls.append(request)
        return httpx.Response(
            status, json={"error": {"message": "private-test-key and private user information"}}
        )

    request = payload()
    with model_gateway(tmp_path, provider) as client:
        response = client.post(
            "/v1/core/turn", json=request, headers={"Authorization": "Bearer account-a"}
        )
        assert response.json()["error"]["code"] == code
        assert response.json()["error"]["request_id"] == request["request_id"]
        assert "private-test-key" not in response.text
        assert "private user information" not in response.text
        repeat = client.post(
            "/v1/core/turn", json=request, headers={"Authorization": "Bearer account-a"}
        )
        assert repeat.status_code == 409 and repeat.json()["error"]["code"] == code
    assert len(calls) == 1
    with sqlite3.connect(tmp_path / "gateway.db") as db:
        state, raw = db.execute("SELECT state,response FROM turns").fetchone()
        assert state == "failed" and json.loads(raw)["error"]["code"] == code


@pytest.mark.parametrize(
    "content,reason,code",
    [
        (None, "stop", "core_empty_response"),
        ("", "stop", "core_empty_response"),
        ("{", "length", "core_truncated_response"),
    ],
)
def test_empty_and_truncated_answers_do_not_trigger_a_second_bill(tmp_path, content, reason, code):
    calls = []

    def provider(request):
        calls.append(request)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": content}, "finish_reason": reason}]}
        )

    with model_gateway(tmp_path, provider) as client:
        result = client.post(
            "/v1/core/turn", json=payload(), headers={"Authorization": "Bearer account-a"}
        )
    assert result.json()["error"]["code"] == code
    assert len(calls) == 1


def test_typed_problem_reaches_authenticated_local_api(client, auth):
    runtime = client.app.state.crew_runtime
    runtime.planner.coordinator = SimpleNamespace(
        complete=AsyncMock(side_effect=CoordinatorUnavailable(code="core_provider_credits"))
    )
    result = client.post(
        "/api/v1/core/turn", headers=auth, json={"message": "Hello", "request_id": str(uuid4())}
    )
    assert result.status_code == 503 and result.json()["error"]["code"] == "core_provider_credits"
    assert client.get("/api/v1/crew", headers=auth).json() == []


def test_selected_planning_route_failure_is_not_called_a_setup_conflict(client, auth):
    from mavo.model_router import ModelProviderError

    runtime = client.app.state.crew_runtime
    runtime.planner.coordinator = SimpleNamespace(
        complete=AsyncMock(side_effect=ModelProviderError("private provider content"))
    )
    result = client.post(
        "/api/v1/core/turn", headers=auth, json={"message": "Hello", "request_id": str(uuid4())}
    )
    assert result.status_code == 503 and result.json()["error"]["code"] == "core_planning_route"
    assert "private provider content" not in result.text


def test_an_answer_whose_only_fault_is_its_team_is_kept_without_the_team():
    """A good brief and question were lost to "Core could not answer" when the model drew a
    reviewer that also sends, three times. Only the team is dropped; anything else wrong still
    fails."""
    from pydantic import ValidationError

    from mavo.coordinator_contract import parse_decision, without_invalid_team

    def agent(key, **extra):
        return {
            "key": key,
            "name": key.title(),
            "role": key,
            "instructions": "Do the job.",
            "completion_criteria": "Done.",
            **extra,
        }

    decision = {
        "reply": "I'll set up an inbox assistant that asks you before attachments.",
        "questions": [],
        "crew_proposal": {
            "template_id": "communication",
            "name": "Inbox Reply Desk",
            "responsibilities": "I'll reply to routine mail and ask you before attachments.",
            "trigger_type": "gmail_message",
            "requested_google_capabilities": ["gmail:read", "gmail:body", "gmail:send"],
            "requested_google_resources": ["gmail"],
            "requested_actions": [{"operation": "gmail.send", "reason": "Reply"}],
            "requested_notifications": True,
            "composition": {
                "agents": [
                    agent("reader", capabilities=["google:gmail:read"]),
                    agent(
                        "delivery_reviewer",
                        actions=["gmail.send"],
                        depends_on=["reader"],
                        reviews=["reader"],
                    ),
                ]
            },
        },
    }
    raw = json.dumps(decision)
    with pytest.raises(ValidationError) as broken:
        parse_decision(raw)
    kept = without_invalid_team(raw, broken.value)
    assert kept is not None
    assert kept.reply.startswith("I'll set up an inbox assistant")
    assert kept.crew_proposal.composition is None
    assert kept.crew_proposal.name == "Inbox Reply Desk"
    worse = json.loads(raw)
    worse["crew_proposal"]["trigger_type"] = "whenever"
    with pytest.raises(ValidationError) as both:
        parse_decision(json.dumps(worse))
    assert without_invalid_team(json.dumps(worse), both.value) is None
