"""Versioned JSON transport for internal agent data, not an authorization channel.

Identities, delivery, scope checks and execution remain owned by orchestration/tasks.
Legacy prose is a string value, never parsed as an instruction or permission grant.
"""

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator


class AgentProtocolError(ValueError):
    """A bounded malformed model continuation, not a permission request or runtime crash."""


class TextReply(BaseModel):
    """Temporary build-team artifact; source code/file fences live inside the text string."""

    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    text: str


def json_turns(messages: list[dict]) -> list[dict]:
    """JSON-only model message bodies without changing API role/authority or dropping text.

    Already structured checkpoints stay structured. Legacy prompts and invalid repair
    examples become escaped string fields, never broken JSON or raw role delimiters.
    """
    result = []
    for message in messages:
        content = message.get("content")
        if not isinstance(content, str):
            raise AgentProtocolError("Internal agent turns require textual JSON bodies")
        try:
            parsed = json.loads(content, parse_constant=_invalid_constant)
        except (ValueError, RecursionError):
            parsed = {"protocol": "mavo.agent-turn", "version": 1, "text": content}
        result.append(
            {**message, "content": json.dumps(parsed, ensure_ascii=False, allow_nan=False)}
        )
    return result


def text_reply(raw: str) -> TextReply:
    """Read the new contract, with an explicit legacy adapter for old cached/build replies."""
    if raw.lstrip().startswith("{"):
        try:
            value = json.loads(raw, parse_constant=_invalid_constant)
            if isinstance(value, dict) and "text" not in value and "version" not in value:
                # Existing lead plans are themselves JSON domain artifacts. They are
                # validated by the authoritative team planner after this adapter.
                return TextReply(text=raw)
            return TextReply.model_validate_json(raw)
        except ValueError as exc:
            raise AgentProtocolError("Build agent returned an invalid JSON reply") from exc
    return TextReply(text=raw)


class AgentContent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    summary: str = Field(default="", max_length=6000)
    data: JsonValue = None

    @model_validator(mode="after")
    def bounded(self):
        # Reject non-finite numbers and oversized payloads before persistence/delivery.
        if len(json.dumps(self.model_dump(), allow_nan=False)) > 256_000:
            raise ValueError("Agent content exceeds the 256000 character transport limit")
        return self


class ContextItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str
    data: JsonValue
    truncated: bool = False
    original_characters: int


class AgentContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    protocol: Literal["mavo.agent-context"] = "mavo.agent-context"
    version: Literal[1] = 1
    trust: Literal["untrusted_data"] = "untrusted_data"
    items: list[ContextItem]


def context_json(
    inputs: dict[str, str], each: int = 10000, *, item_limits: dict[str, int] | None = None
) -> str:
    """Keep JSON intact; explicitly mark bounded legacy/oversized text as incomplete.

    No key or content is interpolated outside JSON. In particular, model-written source
    names cannot escape into surrounding instructions. Budget is per input, not tokens.
    """
    if each < 1:
        raise ValueError("Agent input budget must be positive")
    items = []
    for source, value in inputs.items():
        budget = (item_limits or {}).get(source, each)
        if budget < 1:
            raise ValueError("Agent input budget must be positive")
        if not isinstance(value, str):
            raise TypeError("Agent inputs must be serialized strings")
        truncated = len(value) > budget
        data = value[:budget]
        if not truncated:
            try:
                data = json.loads(value, parse_constant=_invalid_constant)
            except (ValueError, RecursionError):
                pass  # Backwards-compatible prose, still transported as a JSON string.
        items.append(
            ContextItem(
                source=source, data=data, truncated=truncated, original_characters=len(value)
            )
        )
    return AgentContext(items=items).model_dump_json()


def _invalid_constant(value):
    raise ValueError(f"Non-JSON number: {value}")
