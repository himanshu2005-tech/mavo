"""Reviewed in-room job/access changes over ConfigurationEdit and the existing executor."""

from __future__ import annotations

from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from mavo.action_registry import get_action
from mavo.action_rules import RuleChange
from mavo.configuration import ConfigurationPatch, ConfigurationProposal, apply_edit, propose
from mavo.crew_composition import AgentSpec, CrewComposition
from mavo.database import CrewInstance, CrewRun, TaskRun, WorkspaceSetting, utcnow
from mavo.google_permissions import CAPABILITIES as GOOGLE
from mavo.resource_pool import ceiling_error


class UpdateSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    instructions: str = Field(min_length=1, max_length=4000)
    capabilities: list[str] = Field(default_factory=list, max_length=40)
    operations: list[str] = Field(default_factory=list, max_length=10)
    schedule_time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    every_minutes: int | None = Field(default=None, ge=5, le=1440)

    @model_validator(mode="after")
    def supported(self):
        if self.schedule_time and self.every_minutes not in {None, 1440}:
            raise ValueError("Choose a daily time or a recurring interval, not both.")
        member = AgentSpec(
            key="check",
            name="Check",
            role="Check",
            instructions=self.instructions[:3000],
            capabilities=self.capabilities,
            actions=self.operations,
            completion_criteria="Report verified results or blockers.",
        )
        self.capabilities, self.operations = member.capabilities, member.actions
        return self


def team_for_update(crew, suggestion, *, update_instructions=True):
    """Two useful stages: gather/plan, then execute or verify. These are proposals, not grants."""
    old = (crew.configuration_plan or {}).get("composition") or {}
    agents = old.get("agents") or []
    reads = {
        p
        for p in [*crew.permissions, *suggestion.capabilities]
        if p.endswith((":read", ":body")) or p == "model:invoke"
    }
    actions = set(suggestion.operations)
    for agent in agents:
        actions.update(agent.get("actions") or [])
    # Keep the first logical identity when converting an older one-member Crew.
    first = agents[0] if agents else {}
    primary = AgentSpec(
        key=first.get("key", "planner"),
        name=first.get("name", "Plan Architect"),
        role="Research and planning",
        instructions=(
            "Read the authorized sources and prepare the requested result. "
            "Make no external changes. Include dates, timezone, evidence, uncertainties "
            "and duplicates to avoid. " + suggestion.instructions
        )[:3000],
        route_id=first.get("route_id"),
        capabilities=sorted(reads),
        completion_criteria="A source-grounded plan or blocker; never claim changes were made.",
    )
    key = "executor" if primary.key != "executor" else "verifier"
    second = AgentSpec(
        key=key,
        name="Outcome Steward",
        role="Execution and verification",
        instructions=(
            "Use the preceding plan to fulfil the reviewed Crew instructions. Recheck current data "
            "before changes; verify dates, timezones, conflicts and duplicates. "
            "Use only allowed tools. Report actual or partial results and blockers, "
            "not a claim of success without evidence. " + suggestion.instructions
        )[:3000],
        capabilities=sorted({"model:invoke", *reads, *suggestion.capabilities}),
        actions=sorted(actions),
        depends_on=[primary.key],
        completion_criteria="Requested operations are verified, or exact blockers reported.",
    )
    if len(agents) > 1:
        # Existing team identities/dependencies stay; this is not an implicit membership rewrite.
        members = [AgentSpec.model_validate(a) for a in agents]
        members[-1] = AgentSpec.model_validate(
            {
                **members[-1].model_dump(),
                **(
                    {
                        "instructions": second.instructions,
                        "role": second.role,
                        "completion_criteria": second.completion_criteria,
                    }
                    if update_instructions
                    else {}
                ),
                "capabilities": sorted(
                    set(members[-1].capabilities) | set(suggestion.capabilities)
                ),
                "actions": sorted(set(members[-1].actions) | set(suggestion.operations)),
            }
        )
        return CrewComposition.model_validate({**old, "agents": [a.model_dump() for a in members]})
    return CrewComposition(agents=[primary, second])


def suggest(session, crew, data, request):
    suggestion = UpdateSuggestion.model_validate(data)
    if crew.trigger_type == "daily" or crew.template_id == "computer":
        raise ValueError("Use this fixed routine's settings to change its deterministic behaviour.")
    team = team_for_update(crew, suggestion)
    for old in session.scalars(
        select(WorkspaceSetting).where(
            WorkspaceSetting.key.startswith("crew-update:"),
            WorkspaceSetting.value["crew_id"].as_string() == crew.id,
        )
    ):
        if old.value.get("status") == "proposed":
            old.value = {**old.value, "status": "superseded"}
    # Include the actual role requirements, not just what the model remembered to list.
    required = sorted(
        set(suggestion.capabilities) | {c for a in team.agents for c in a.capabilities}
    )
    identifier = str(uuid4())
    session.add(
        WorkspaceSetting(
            key="crew-update:" + identifier,
            value={
                "id": identifier,
                "crew_id": crew.id,
                "base_version": crew.config_version,
                "status": "proposed",
                "request": request,
                "created_at": utcnow().isoformat(),
                "suggestion": suggestion.model_dump(),
                "composition": team.model_dump(),
                "required": required,
            },
        )
    )
    return identifier


class ApproveUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: Literal["run", "persistent"]
    grants: list[str] = Field(default_factory=list, max_length=40)
    actions: list[RuleChange] = Field(default_factory=list, max_length=10)


def build_updates_api(runtime):
    router = APIRouter()

    def found(session, crew_id, identifier):
        crew = session.get(CrewInstance, crew_id)
        row = session.get(WorkspaceSetting, "crew-update:" + identifier)
        if not crew or crew.hidden or not row or row.value.get("crew_id") != crew_id:
            raise HTTPException(404, "Crew update not found")
        return crew, row

    def connected(cap):
        if cap == "google:user:write":
            return True  # Runtime reminder utility, not a Google OAuth capability.
        if cap.startswith("google:"):
            status = runtime.planner.google.status()
            return cap[7:] in status.get("capabilities", []) and not status.get("expired", False)
        if cap.startswith(("github:", "feeds:")):
            return cap in runtime.connectors.status(cap.split(":")[0])["capabilities"]
        return True

    def view(session, crew, row):
        value = row.value
        suggestion = UpdateSuggestion.model_validate(value["suggestion"])
        return {
            **value,
            "required": [
                {
                    "id": cap,
                    "label": (GOOGLE[cap[7:]][0] + ": " + GOOGLE[cap[7:]][1])
                    if cap.startswith("google:") and cap[7:] in GOOGLE
                    else cap,
                    "connected": connected(cap),
                    "granted": cap in crew.permissions,
                    "blocked": ceiling_error(session, capability=cap),
                }
                for cap in value["required"]
                if cap != "model:invoke"
            ],
            "actions": [
                {
                    "operation": op,
                    "label": get_action(op).label,
                    "rule": runtime.actions.rules.read(session, op, crew.id),
                }
                for op in suggestion.operations
            ],
            "once_keeps_roles": len(
                (crew.configuration_plan or {}).get("composition", {}).get("agents", [])
            )
            > 1,
        }

    @router.get("/crew/{crew_id}/updates/{identifier}")
    def get_update(crew_id: str, identifier: str):
        with runtime.factory() as session:
            return view(session, *found(session, crew_id, identifier))

    @router.post("/crew/{crew_id}/updates/{identifier}")
    def approve(crew_id: str, identifier: str, payload: ApproveUpdate):
        with runtime.factory() as session:
            crew, row = found(session, crew_id, identifier)
            value = row.value
            if value["status"] == "applied":
                if value["scope"] != payload.scope:
                    raise HTTPException(
                        409, "This update was already saved with a different scope."
                    )
                return view(session, crew, row)
            if value["status"] != "proposed":
                raise HTTPException(
                    409, "A newer update replaced this proposal. Use the latest review."
                )
            if crew.config_version != value["base_version"]:
                raise HTTPException(409, "This Crew changed. Ask again to review a fresh update.")
            workers = {crew.id, *[a.worker_id for a in crew.agents if a.worker_id]}
            if session.scalar(
                select(CrewRun.id).where(CrewRun.crew_id.in_(workers), CrewRun.status == "running")
            ) or session.scalar(
                select(TaskRun.id).where(
                    TaskRun.crew_id == crew.id, TaskRun.status.in_(["running", "needs_you"])
                )
            ):
                raise HTTPException(
                    409, "Finish or stop the current run before updating access and roles."
                )
            if not set(payload.grants) <= set(value["required"]):
                raise HTTPException(
                    422, "Only the capabilities shown in this update can be granted."
                )
            if set(value["required"]) - {"model:invoke", *crew.permissions, *payload.grants}:
                raise HTTPException(409, "Review and allow the required access before updating.")
            if any(not connected(cap) for cap in value["required"]):
                raise HTTPException(
                    409, "Connect the required account permissions in Resources first."
                )
            suggestion = UpdateSuggestion.model_validate(value["suggestion"])
            for cap in value["required"]:
                if problem := ceiling_error(session, capability=cap):
                    raise HTTPException(409, problem)
            for op in suggestion.operations:
                if problem := ceiling_error(session, operation=op):
                    raise HTTPException(409, problem)
            selected = {a.operation: a for a in payload.actions}
            if len(selected) != len(payload.actions) or set(selected) - set(suggestion.operations):
                raise HTTPException(
                    422, "Only the action controls shown in this update can be changed."
                )
            for op in suggestion.operations:
                choice = selected.get(op)
                if choice and choice.crew_id != crew.id:
                    raise HTTPException(422, "Action access must belong to this Crew.")
                rule = (
                    choice.rule.model_dump()
                    if choice
                    else runtime.actions.rules.read(session, op, crew.id)
                )
                if not rule["enabled"]:
                    raise HTTPException(409, "Allow the required action: " + op)
            try:
                team = CrewComposition.model_validate(value["composition"])
                if payload.scope == "run":
                    old = (crew.configuration_plan or {}).get("composition") or {}
                    if len(old.get("agents", [])) < 2:
                        raise ValueError(
                            "Choose Every time to add the proposed specialist roles first."
                        )
                    # Once changes the job only. Approved capability restrictions are saved
                    # with existing members, explicitly disclosed in the review card.
                    team = team_for_update(crew, suggestion, update_instructions=False)
                changes = {"composition": team.model_dump()}
                if payload.scope == "persistent":
                    changes["responsibilities"] = suggestion.instructions
                    if suggestion.schedule_time or suggestion.every_minutes:
                        changes |= {
                            "trigger_type": "interval",
                            "review_interval_minutes": suggestion.every_minutes or 1440,
                        }
                        changes["schedule_time"] = suggestion.schedule_time
                edit = propose(
                    session,
                    ConfigurationProposal(
                        crew_id=crew.id, scope="persistent", changes=ConfigurationPatch(**changes)
                    ),
                    "crew-update:" + identifier,
                )
                apply_edit(session, edit, allow_deferred=False)
                crew.permissions = sorted(set(crew.permissions) | set(payload.grants))
                crew.resources = sorted(
                    set(crew.resources)
                    | {
                        "google:" + c.split(":")[1]
                        for c in payload.grants
                        if c.startswith("google:")
                    }
                )
                for op, choice in selected.items():
                    key = runtime.actions.rules.key(op, crew.id)
                    data = {**choice.rule.model_dump(), "revision": str(uuid4())}
                    rule_row = session.get(WorkspaceSetting, key)
                    if rule_row:
                        rule_row.value = data
                    else:
                        session.add(WorkspaceSetting(key=key, value=data))
                if payload.scope == "run":
                    once = propose(
                        session,
                        ConfigurationProposal(
                            crew_id=crew.id,
                            scope="run",
                            target_id="next",
                            changes=ConfigurationPatch(responsibilities=suggestion.instructions),
                        ),
                        "crew-update-once:" + identifier,
                    )
                    apply_edit(session, once)
                plan = dict(crew.configuration_plan or {})
                draft = dict(plan.get("draft") or {})
                if payload.scope == "persistent" and (
                    suggestion.schedule_time or suggestion.every_minutes
                ):
                    crew.daily_triggers = []
                    draft["daily_triggers"] = []
                draft["requested_google_capabilities"] = sorted(
                    {
                        *draft.get("requested_google_capabilities", []),
                        *(c[7:] for c in payload.grants if c.startswith("google:")),
                    }
                )
                draft["requested_google_resources"] = sorted(
                    {
                        *draft.get("requested_google_resources", []),
                        *(c.split(":")[1] for c in payload.grants if c.startswith("google:")),
                    }
                )
                requested = {a["operation"]: a for a in draft.get("requested_actions", [])}
                requested.update(
                    {
                        op: {"operation": op, "reason": "Approved in agent chat"}
                        for op in suggestion.operations
                    }
                )
                draft["requested_actions"] = list(requested.values())
                if draft:
                    plan["draft"] = draft
                crew.configuration_plan = plan
                row.value = {
                    **value,
                    "status": "applied",
                    "scope": payload.scope,
                    "saved_at": utcnow().isoformat(),
                }
                session.commit()
            except (ValueError, IntegrityError) as exc:
                session.rollback()
                crew, row = found(session, crew_id, identifier)
                if row.value.get("status") == "applied" and row.value.get("scope") == payload.scope:
                    return view(session, crew, row)
                raise HTTPException(
                    409,
                    "This update changed while saving. Reload the review."
                    if isinstance(exc, IntegrityError)
                    else str(exc),
                ) from None
            return view(session, crew, row)

    def describe(crew_id: str, identifier: str) -> dict:
        with runtime.factory() as session:
            return view(session, *found(session, crew_id, identifier))

    def approve_all(crew_id: str, identifier: str) -> dict:
        """Telegram's Apply: the update with the access and actions it listed, as the app's
        review does when everything in it is allowed (approve() above makes every check)."""
        from mavo.action_rules import Rule

        with runtime.factory() as session:
            crew, row = found(session, crew_id, identifier)
            suggestion = UpdateSuggestion.model_validate(row.value["suggestion"])
            actions = []
            for op in suggestion.operations:
                saved = runtime.actions.rules.read(session, op, crew.id)
                rule = Rule.model_validate({k: saved[k] for k in Rule.model_fields if k in saved})
                actions.append(
                    RuleChange(operation=op, crew_id=crew.id, rule=rule.model_copy(update={"enabled": True}))
                )
            grants = [
                c for c in row.value["required"] if c != "model:invoke" and c not in crew.permissions
            ]
        return approve(
            crew_id, identifier, ApproveUpdate(scope="persistent", grants=grants, actions=actions)
        )

    runtime.describe_update = describe
    runtime.approve_update = approve_all
    return router
