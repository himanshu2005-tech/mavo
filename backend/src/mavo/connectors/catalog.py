"""Server-owned connector/action metadata. A manifest is not an account connection."""

from pydantic import BaseModel, Field, field_validator

from mavo.action_registry import ACTION_SPECS, LOCAL_SERVICES, get_action
from mavo.mcp_connectors import CAPABILITIES as MCP_CAPABILITIES
from mavo.resources.feed_catalog import FEEDS
from mavo.whatsapp import CAPABILITIES as WHATSAPP_CAPABILITIES

CAPABILITIES = {
    "github:repo:read": ("GitHub", "Read selected repositories", ""),
    "github:issues:read": ("GitHub", "Read issues in selected repositories", ""),
    "github:pulls:read": ("GitHub", "Read pull requests in selected repositories", ""),
    "github:workflows:read": ("GitHub", "Read workflow and CI run status", ""),
    "github:issues:write": ("GitHub", "Create issues and comments", ""),
    **{
        f"feeds:{key}:read": ("Public feeds", f"Read {value[0]} titles and links", "")
        for key, value in FEEDS.items()
    },
    **MCP_CAPABILITIES,  # notion:read, notion:write, slack:read, slack:write (mcp_connectors)
    **WHATSAPP_CAPABILITIES,  # whatsapp:read, whatsapp:write (whatsapp.py)
}
# operation -> provider, capability suffix, group, label, consequential
ACTIONS = {
    key: (s.provider, s.grant.split(":", 1)[1], s.group, s.label, s.consequential)
    for key, s in ACTION_SPECS.items()
    if s.adapter == "connector"
}


def validate_capabilities(values):
    if any(value not in CAPABILITIES for value in values):
        raise ValueError("Unsupported connector capability")
    result = set(values)
    for key in list(result):
        if key.endswith(":body"):
            result.add(key.rsplit(":", 1)[0] + ":read")
    return sorted(result)


def provider_for(operation):
    if operation in ACTION_SPECS:
        return ACTION_SPECS[operation].provider
    return "local" if operation.split(".")[0] in LOCAL_SERVICES else "google"


def action_grant(operation):
    return get_action(operation).grant


class ConnectorAccess(BaseModel):
    connector_capabilities: list[str] = Field(default_factory=list, max_length=16)

    @field_validator("connector_capabilities")
    @classmethod
    def known_capabilities(cls, values):
        return validate_capabilities(values)
