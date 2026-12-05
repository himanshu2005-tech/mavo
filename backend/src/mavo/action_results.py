"""Typed, evidence-based action receipts. Never a model-authored completion claim.

The existing ActionRequest remains authoritative. These receipts are an additive
view of it and a bounded result contract at the adapter boundary, not another queue.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from mavo.action_registry import ACTION_SPECS, get_action


class IdentifierEvidence(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)
    id: str = Field(min_length=1, max_length=1024)
    verification: str = Field(min_length=1, max_length=100)

    @field_validator("id")
    @classmethod
    def valid_reference(cls, value):
        if not value.strip() or any(ord(c) < 32 for c in value):
            raise ValueError("Invalid provider result identifier")
        return value


class ActionReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    action_id: str
    operation: str
    status: str
    verification: Literal[
        "verified", "acknowledged", "adapter_reported", "unverified", "not_executed", "unknown"
    ]
    evidence: dict[str, str] = Field(default_factory=dict)
    blockers: list[str] = Field(default_factory=list)
    recovery: Literal["continue", "wait", "review", "reconcile", "retry_read_after_recheck"]
    # Tool success is not the same as finding jobs, preparing a trip or reaching a Crew goal.
    goal_verified: Literal[False] = False


def validate_result(operation, arguments, result):
    """Fail closed on empty/malformed success; do not blindly repeat an uncertain write."""
    spec = get_action(operation)
    if not isinstance(result, dict) or not set(result) - {"verification"}:
        raise ValueError("The adapter returned no usable result evidence")
    if result.get("ok") is False or result.get("success") is False or result.get("error"):
        raise ValueError("The adapter did not confirm a successful operation")
    if spec.adapter in {"google", "connector"}:
        # GitHub uses positive numeric database IDs; Google uses strings. Never
        # coerce booleans (a Python int subclass) or arbitrary objects into IDs.
        identifier = result.get("id")
        checked = (
            {**result, "id": str(identifier)}
            if spec.provider == "github" and type(identifier) is int and identifier > 0
            else result
        )
        evidence = IdentifierEvidence.model_validate(checked)
        if evidence.verification != spec.verification:
            raise ValueError(
                "The adapter result does not match this action's verification contract"
            )
        expected = arguments.get("item_id") or arguments.get("message_id")
        if expected is not None and evidence.id != expected:
            raise ValueError("The adapter result identifies a different target")
        if operation == "gmail.draft" and (
            not isinstance(result.get("message_id"), str) or not result["message_id"].strip()
        ):
            raise ValueError("The draft result does not identify its message")
    return result


def receipt_for(action):
    """Only small references, never mail bodies, shell text, credentials or whole page content."""
    spec = ACTION_SPECS.get(action.operation)
    if spec is None:
        # Retired integrations can still have audit rows; never reactivate them.
        return ActionReceipt(
            action_id=action.id,
            operation=action.operation,
            status=action.status or "unknown",
            verification="unverified",
            blockers=["unsupported_operation"],
            recovery="review",
        ).model_dump(mode="json")
    result = action.result if isinstance(action.result, dict) else {}
    status = action.status or "pending"
    verification = "not_executed"
    evidence = {}
    blockers = []
    recovery = "wait" if status in {"pending", "executing"} else "review"
    if status == "completed":
        verification = "unverified"
        try:
            validate_result(action.operation, action.arguments, result)
        except ValueError:
            recovery = "reconcile"
        else:
            verification = (
                "acknowledged"
                if spec.verification == "provider_acknowledged"
                else "verified"
                if spec.adapter in {"google", "connector"}
                else "adapter_reported"
            )
            recovery = "continue"
            for key in ("id", "verification"):
                if isinstance(result.get(key), str):
                    evidence[key] = result[key][:1024]
            if spec.provider == "github" and type(result.get("id")) is int:
                evidence["id"] = str(result["id"])
        # A page read can succeed while the user's task is still blocked by login.
        if result.get("sign_in_required"):
            blockers.append("sign_in_required")
        if result.get("site_error"):
            blockers.append("source_unavailable")
        if blockers:
            recovery = "review"
    elif status == "unknown":
        verification = "unknown"
        recovery = "retry_read_after_recheck" if spec.read_only else "reconcile"
    return ActionReceipt(
        action_id=action.id,
        operation=action.operation,
        status=status,
        verification=verification,
        evidence=evidence,
        blockers=blockers,
        recovery=recovery,
    ).model_dump(mode="json")
