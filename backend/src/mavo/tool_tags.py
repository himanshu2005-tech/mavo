"""Read-only presentation of existing tools; never an execution or permission registry."""

from mavo.action_registry import get_action
from mavo.action_rules import CATALOG
from mavo.connectors.catalog import action_grant
from mavo.recipes import GOOGLE_READS, available_tags
from mavo.resource_pool import ceiling_error


def tool_tags(runtime, crew=None):
    tags = available_tags(runtime, crew)
    rows = []

    def add(key, label, kind, description, *, uses_model=False, blocked=None):
        rows.append(
            dict(
                id=key,
                label=label,
                kind=kind,
                description=description,
                uses_model=uses_model,
                available=not bool(blocked),
                blocked=blocked,
            )
        )

    with runtime.factory() as session:
        calendar_block = ceiling_error(session, capability="google:calendar:read")
        if "calendar" not in tags["read"]:
            calendar_block = (
                "Connect Calendar and grant calendar read access to this Crew."
                if crew
                else "Connect Calendar with calendar read access."
            )
        add(
            "find_free_times",
            "Find free calendar time",
            "code",
            "Checks offered times, busy events, working days, hours, duration and buffers. "
            "Finds alternative slots in the configured date window. Uses the existing "
            "calendar.slots calculation; never books or moves an event.",
            blocked=calendar_block,
        )
        add(
            "when",
            "Check a condition",
            "code",
            "Run a step only when its saved condition matches. No AI polling.",
        )
        add(
            "where",
            "Filter structured items",
            "code",
            "Pass only items matching a validated workflow gate to the next step.",
        )
        add(
            "remember",
            "Keep conversation context",
            "code",
            "Stores bounded private working notes for the Crew; "
            "does not grant access to other agents.",
        )
        add(
            "ask_you",
            "Ask you a question",
            "code",
            "Pauses the item for your answer. This is not permission to approve an action.",
        )
        add(
            "done",
            "Finish this item",
            "code",
            "Records the item's result without an additional report-writing model call.",
        )
        for source, description in tags["read"].items():
            capability = f"google:{source}:read" if source in GOOGLE_READS else source + ":read"
            add(
                source,
                "Read " + source.replace(":", " · "),
                "read",
                description,
                blocked=ceiling_error(session, capability=capability),
            )
        from mavo.google_lookups import LOOKUPS, missing

        for operation, (schema, capabilities, title, description) in LOOKUPS.items():
            if operation.split(".")[0] not in tags["read"]:
                continue  # do not imply a disconnected provider is usable
            add(operation, title, "read", description, blocked=missing(runtime, crew, capabilities))
            rows[-1]["parameters"] = list(schema.model_json_schema()["properties"])
            rows[-1]["required_capabilities"] = [f"google:{c}" for c in capabilities]
            rows[-1].update(
                input_schema=schema.model_json_schema(),
                result_contract="A bounded snapshot from the authorized account, with source "
                "identity and pagination. An empty snapshot is not a missing permission.",
                verification="source_snapshot",
                retry_policy="read_after_policy_recheck",
                risk="read",
            )
        rules = getattr(getattr(runtime, "actions", None), "rules", None)
        for operation, description in tags["act"].items():
            rule = rules.read(session, operation, getattr(crew, "id", None)) if rules else {}
            blocked = ceiling_error(session, operation=operation)
            if not blocked and rules and rules.paused(session):
                blocked = "Actions are paused."
            if not blocked and not rule.get("enabled"):
                blocked = "Enable this action in Actions. Account consent alone does not enable it."
            if not blocked and crew is not None and action_grant(operation) not in crew.permissions:
                blocked = "This Crew does not have the matching action grant."
            add(
                operation,
                CATALOG[operation][1],
                "action",
                description,
                uses_model=operation == "helper.ask",
                blocked=blocked,
            )
            rows[-1].update(get_action(operation).describe())
        route_block = (
            None
            if runtime.planner.agent_routes(session)
            else "Add an agent connection in Settings."
        )
        if crew is not None and "model:invoke" not in crew.permissions:
            route_block = "Allow this Crew to use its model route."
        for key, description in tags["think"].items():
            add(key, key.title(), "think", description, uses_model=True, blocked=route_block)
    return {"tags": rows}
