"""Local authentication and rendering helpers never trust a browser origin or malformed token."""

import pytest
from fastapi import HTTPException

from mavo.security import token_guard


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "value", [None, "", "Basic token", "Bearer wrong", "Bearer 東京", "Bearer é"]
)
async def test_bad_tokens_fail_closed_instead_of_raising_server_errors(value):
    with pytest.raises(HTTPException) as error:
        await token_guard("a-local-session-token-with-32-characters")(value)
    assert error.value.status_code == 401


@pytest.mark.asyncio
async def test_exact_bearer_token_is_required():
    await token_guard("the-exact-test-token")("bEaReR the-exact-test-token")


def test_unrelated_websites_cannot_preflight_mutating_calls(client):
    response = client.options(
        "/api/v1/crew",
        headers={
            "Origin": "https://attacker.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_health_does_not_disclose_private_configuration(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/api/v1/tool-tags").status_code == 401
