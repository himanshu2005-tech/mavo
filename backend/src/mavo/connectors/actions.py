"""Typed optional-provider actions. No arbitrary URLs, shell, or executable plugins."""

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

from mavo.connectors.catalog import action_grant, provider_for
from mavo.connectors.hub import ConnectorError


def repository_name(value):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", value) or any(
        p in {".", ".."} for p in value.split("/")
    ):
        raise ValueError("Use an exact owner/repository name")
    return value


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Repository(Arguments):
    repository: str = Field(min_length=3, max_length=250)
    validate_repository = field_validator("repository")(repository_name)


class Issue(Repository):
    title: str = Field(min_length=1, max_length=250)
    body: str = Field(default="", max_length=16000)


class Comment(Repository):
    number: int = Field(ge=1, le=2147483647)
    body: str = Field(min_length=1, max_length=16000)


from mavo.mcp_connectors import MODELS as MCP_MODELS  # noqa: E402 - Notion, Slack (MCP)
from mavo.whatsapp import MODELS as WHATSAPP_MODELS  # noqa: E402

MODELS = {
    "github.create_issue": Issue,
    "github.comment": Comment,
    **MCP_MODELS,
    **WHATSAPP_MODELS,
}


async def perform(hub, action, guard):
    from mavo.mcp_connectors import OPERATIONS

    if action.operation in OPERATIONS:
        # Notion, Slack (MCP): the server's tool, under the same permission and audit path.
        from mavo.connectors.hub import ConnectorRejected
        from mavo.mcp_connectors import McpError, McpRefused

        guard()
        try:
            result = await hub.mcp.call(action.operation, dict(action.arguments or {}))
        except McpRefused as exc:
            raise ConnectorRejected(str(exc)) from exc  # not done, and why
        except McpError as exc:
            raise ConnectorError(str(exc)) from exc  # may have gone: said as uncertain
        guard()
        # As the server reported it: its own id when it gave one, else the tool that ran.
        data = result.get("data") if isinstance(result.get("data"), dict) else {}
        if not data:
            # Notion answers in its text: {"pages": [{"id": ..., "url": ...}]}.
            import json

            try:
                said = json.loads(result.get("text") or "")
            except ValueError:
                said = None
            if isinstance(said, dict):
                made = next((v for v in said.values() if isinstance(v, list) and v), [None])[0]
                data = made if isinstance(made, dict) else said
        found = data.get("id") or data.get("url") or result.get("tool") or action.operation
        return {**result, "id": str(found), "verification": "adapter_reported"}
    if action.operation.startswith("whatsapp."):
        # WhatsApp (whatsapp.py): read what arrived, or send as the person.
        from mavo.connectors.hub import ConnectorRejected
        from mavo.whatsapp import WhatsAppError, WhatsAppUncertain

        guard()
        try:
            result = await hub.whatsapp.perform(action.operation, dict(action.arguments or {}))
        except WhatsAppUncertain as exc:
            raise ConnectorError(str(exc)) from exc  # may have gone: said as uncertain
        except WhatsAppError as exc:
            raise ConnectorRejected(str(exc)) from exc  # nothing was sent
        guard()
        # A send carries the id WhatsApp gave the message; a read, what it read.
        return {"id": "messages", **result, "verification": "adapter_reported"}
    if action.operation not in MODELS:
        raise ConnectorError("Unsupported connector action")
    provider = provider_for(action.operation)
    capability = action_grant(action.operation)
    args = action.arguments

    async def request(method, path, **kwargs):
        guard()
        response = await hub.request(provider, method, path, capability=capability, **kwargs)
        guard()
        return response

    repository = args["repository"]
    if repository not in hub.account("github").get("repositories", []):
        raise ConnectorError("Repository is outside this connection's selected repositories")
    path = "/repos/" + repository + "/issues"
    if action.operation == "github.comment":
        path += f"/{args['number']}/comments"
    payload = {"body": args.get("body", "")}
    if action.operation == "github.create_issue":
        payload["title"] = args["title"]
    result = (await request("POST", path, json=payload)).json()
    if not isinstance(result, dict) or type(result.get("id")) is not int or result["id"] <= 0:
        raise ConnectorError("GitHub returned no outcome identifier")
    if action.operation == "github.create_issue" and (
        type(result.get("number")) is not int or result["number"] <= 0
    ):
        raise ConnectorError("GitHub returned no issue number")
    observed = (
        await request(
            "GET",
            "/repos/"
            + repository
            + (
                f"/issues/comments/{result['id']}"
                if action.operation == "github.comment"
                else f"/issues/{result['number']}"
            ),
        )
    ).json()
    if (
        not isinstance(observed, dict)
        or observed.get("id") != result["id"]
        or any(observed.get(k) != v for k, v in payload.items())
    ):
        raise ConnectorError("GitHub outcome did not match the request")
    hub.cache.clear()
    return {"id": result["id"], "url": result.get("html_url"), "verification": "read_back_verified"}
