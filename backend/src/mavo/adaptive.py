"""Run-local strategies for the existing guarded loop, not another task executor.

Models propose intentions. Only recorded tool outcomes advance this state; proposals
cannot grant access, change schedules, execute code, or declare their own steps done.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_REVISIONS = 6
MAX_DECISIONS = 400  # across interrupted/retried attempts of the same item/request
MAX_REPEAT_READS = 3
MAX_CORRECTIONS = 3
# Looks that change nothing (the same set as action_registry.READ_ACTIONS for the browser).
LOOK_TOOLS = frozenset(
    {
        "browser.open",
        "browser.read",
        "browser.search",
        "browser.navigate",
        "browser.scroll",
        "browser.wait",
        "browser.screenshot",
    }
)

# A step that says it repeats ("Read each remaining page", "Open every listing") is one round
# per action, not one action. A placement scout planned exactly those two steps; each was closed
# by its first click, only "report" was left, and it wrote up 40 of 133 rows knowing six pages
# were unread. Such a step stays open after a round: its next round, or the step after it, is
# ready. Moving on to that next step (or finishing) is what closes it. Only browser moves and
# looks repeat this way; a change (fill, send, create) stays one action per step.
REPEAT_WORDS = re.compile(r"\b(each|every|all|remaining|one by one|rounds?|per)\b", re.I)
REPEAT_TOOLS = frozenset({"browser.click", "browser.press"}) | LOOK_TOOLS


def repeating(step: dict) -> bool:
    """Says it repeats, or already has: an agent that retitled "Open each listing detail" to
    "one detail page per bounded round" mid-way must not have it closed by its next click."""
    return step.get("tool") in REPEAT_TOOLS and (
        int(step.get("rounds", 0)) > 0 or bool(REPEAT_WORDS.search(step.get("title", "")))
    )


def in_rounds(step: dict) -> bool:
    """A repeating step that has done at least one round and may do more, or be moved past."""
    return step.get("status") == "waiting" and int(step.get("rounds", 0)) > 0


# Executed browser interactions can change what a subsequent read sees. A model's
# revised strategy, a wait, or an unapproved proposal is not browser progress.
BROWSER_PROGRESS = {
    "browser.open",
    "browser.navigate",
    "browser.search",
    "browser.click",
    "browser.fill",
    "browser.select",
    "browser.press",
    "browser.scroll",
    "browser.back",
    "browser.forward",
    "browser.reload",
}

# Only presentation-safe action fields. Never copy passwords, shell text or mail
# bodies into a correction card. The original action retains its private arguments.
PREVIEW_FIELDS = {"start", "end", "due", "summary", "title", "to", "subject", "url"}


def argument_preview(arguments):
    return {
        k: str(v)[:200]
        for k, v in arguments.items()
        if k in PREVIEW_FIELDS and v is not None and isinstance(v, (str, int, float, bool))
    }


class StrategyStep(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,23}$")
    title: str = Field(min_length=1, max_length=160)
    tool: str = Field(min_length=1, max_length=80)
    depends_on: list[str] = Field(default_factory=list, max_length=12)


class Strategy(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=1, max_length=400)
    steps: list[StrategyStep] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def graph(self):
        ids = {s.id for s in self.steps}
        if len(ids) != len(self.steps):
            raise ValueError("Strategy step IDs must be unique")
        resolved = set()
        for step in self.steps:
            if not set(step.depends_on) <= ids or step.id in step.depends_on:
                raise ValueError("Strategy has an invalid dependency")
        while len(resolved) < len(ids):
            ready = {s.id for s in self.steps if set(s.depends_on) <= resolved} - resolved
            if not ready:
                raise ValueError("Strategy contains a dependency cycle")
            resolved |= ready
        return self


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    tool: str = Field(min_length=1, max_length=80)
    args: dict = Field(default_factory=dict)
    why: str = Field(default="", max_length=1000)
    plan_step: str | None = Field(default=None, max_length=24)
    strategy: Strategy | None = None
    replaces: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def bounded(self):
        if len(json.dumps(self.args, default=str)) > 65536:
            raise ValueError("Tool arguments exceed the allowed size")
        if self.replaces and not self.why:
            raise ValueError("Explain why these corrected arguments resolve the rejection")
        return self


class Finish(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    summary: str = Field(min_length=1, max_length=4000)
    status: Literal["completed", "no_match", "partial"] = "completed"


def fingerprint(tool, arguments):
    return hashlib.sha256(
        json.dumps([tool, arguments], sort_keys=True, default=str).encode()
    ).hexdigest()


class AdaptiveState:
    """A bounded journal, serialized in TaskRun.steps and the existing item checkpoint."""

    def __init__(self, saved=None):
        value = saved or {}
        self.value = {
            "version": 1,
            "revision": int(value.get("revision", 0)),
            "decisions": int(value.get("decisions", 0)),
            "steps": value.get("steps", []),
            "events": value.get("events", [])[-80:],
            "reads": value.get("reads", {}),
            "browser_generation": int(value.get("browser_generation", 0)),
            "scopes": value.get("scopes", []),
            "writes": value.get("writes", {}),
            "outcome": value.get("outcome", "running"),
            "receipts": value.get("receipts", []),
            "evidence_account": value.get("evidence_account"),
            "verification": value.get("verification"),
            "attempts": value.get("attempts", {}),
            "local_effects": value.get("local_effects", {}),
            "stalled_revisions": int(value.get("stalled_revisions", 0)),
            "revised_at": value.get("revised_at"),
        }

    def event(self, kind, **payload):
        self.value["events"] = [*self.value["events"], {"kind": kind, **payload}][-80:]

    def count(self):
        if self.value["decisions"] >= MAX_DECISIONS:
            raise ValueError(
                "The task reached its durable decision ceiling; review before continuing"
            )
        self.value["decisions"] += 1

    def progress(self) -> int:
        """How much has happened: pages changed, distinct reads, steps and changes done."""
        value = self.value
        return (
            int(value["browser_generation"])
            + sum(int(n) for n in value["reads"].values())
            + sum(1 for s in value["steps"] if s.get("status") == "done")
            + sum(1 for o in value["writes"].values() if o == "done")
        )

    def revise(self, strategy: Strategy, allowed: set[str]):
        # A plan is a living list: updating it as the work shows what is there is how a person
        # works too (a portal agent replanned as each listing opened, and a fixed count of six
        # revisions ended a run that was getting somewhere). Only replanning again and again
        # with nothing done in between is a loop, and only that is refused.
        moved = self.progress() != self.value.get("revised_at")
        stalled = 0 if moved else int(self.value.get("stalled_revisions", 0)) + 1
        if stalled >= MAX_REVISIONS:
            raise ValueError(
                "You have rewritten the plan several times without doing any of it. Keep the "
                "current plan (send no strategy) and take its next ready step now."
            )
        if any(s.tool not in allowed or s.tool in {"plan.update", "done"} for s in strategy.steps):
            raise ValueError(
                "Strategy contains an unavailable tool; it cannot request new permissions"
            )
        # Revisions replace only future intentions. Completed operations remain in receipts.
        self.value["revision"] += 1
        self.value["stalled_revisions"] = stalled
        self.value["steps"] = [{**s.model_dump(), "status": "waiting"} for s in strategy.steps]
        self.value["revised_at"] = self.progress()
        self.event(
            "replan",
            revision=self.value["revision"],
            reason=strategy.reason,
            steps=self.value["steps"],
        )

    def select(self, call: Decision, *, proposals=False):
        if call.tool in {"plan.update", "done"}:
            return None
        steps = self.value["steps"]
        if not steps:
            return None  # legacy models and simple tasks do not need a manager/planning call
        accepted = {"done", "proposed", "previewed"} if proposals else {"done"}
        completed = {s["id"] for s in steps if s["status"] in accepted or in_rounds(s)}
        open_now = [
            s
            for s in steps
            if s["tool"] == call.tool
            and s["status"] not in accepted
            and set(s["depends_on"]) <= completed
        ]
        ready = [s for s in open_now if call.plan_step is None or s["id"] == call.plan_step]
        # A label that is stale (a step already done) or not in the plan says no more than no
        # label at all, and no label goes to the one ready step with that tool. A placement
        # scout clicked to page 4 and read it under the finished "read3", so "read4" stayed
        # open; its next click was refused for that, twice, and the run failed with the page
        # read. A label naming an unfinished step that is not ready yet is still refused, and
        # changes (mail, events, tasks) stay bound to the exact step they name.
        if not ready and call.plan_step and call.tool in REPEAT_TOOLS and len(open_now) == 1:
            named = next((s for s in steps if s["id"] == call.plan_step), None)
            if named is None or named["status"] in accepted:
                ready = open_now
        if call.tool in {"remember", "ask_you"} and not ready:
            # Notes/questions may be out-of-band, including escalation from a
            # blocked dependency. A ready planned note still advances its graph.
            return None
        if len(ready) != 1:
            raise ValueError("Choose one ready strategy step, or revise the remaining strategy")
        return ready[0]

    def begin(self, call: Decision, *, readonly=False, write=False, proposals=False):
        try:
            selected = self.select(call, proposals=proposals)
        except ValueError:
            # A look (open, read, go to a page, scroll, wait, search) that fits no ready step is
            # evidence, never a refusal: it changes nothing, so it cannot skip ahead of anything,
            # and how to move through the pages is the agent's call. A placement scout's "go to
            # page 5" failed once (the browser had closed), which blocked its step; asked again
            # under that step it was refused twice and the run failed with five pages read.
            # Repeated identical looks are still capped below; changes stay bound to their steps.
            if not (readonly and not write):
                raise
            # It does the step it names when that step is ready (a Job Finder planned "open the
            # listings" as a "report" step and opened one for it); otherwise it does no step.
            accepted = {"done", "proposed", "previewed"} if proposals else {"done"}
            completed = {
                s["id"] for s in self.value["steps"] if s["status"] in accepted or in_rounds(s)
            }
            named = (
                next(
                    (
                        s
                        for s in self.value["steps"]
                        if s["id"] == call.plan_step
                        and s["status"] not in accepted
                        and set(s["depends_on"]) <= completed
                    ),
                    None,
                )
                if call.plan_step
                else None
            )
            selected = named
        key = fingerprint(call.tool, call.args)
        if write and any(
            other != key and item.get("outcome") in {"running", "unknown"}
            for other, item in self.value["attempts"].items()
        ):
            raise ValueError(
                "An earlier change needs reconciliation. Retry its exact arguments "
                "through its saved receipt before attempting another change"
            )
        if call.replaces:
            previous = self.value["attempts"].get(call.replaces)
            if (
                not write
                or not previous
                or key == call.replaces
                or previous["tool"] != call.tool
                or not previous.get("safe_to_replace")
                or previous.get("outcome") not in {"refused", "failed"}
                or previous.get("recovered_by")
            ):
                raise ValueError(
                    "Correct only a safely rejected action of the same type; "
                    "never replay an uncertain, denied or completed change"
                )
            depth, ancestor = 1, previous
            while ancestor.get("replaces"):
                depth += 1
                ancestor = self.value["attempts"].get(ancestor["replaces"], {})
                if depth > MAX_CORRECTIONS:
                    raise ValueError("Action correction ceiling reached; ask for input")
            existing = self.value["attempts"].get(key)
            if existing and not (
                existing.get("outcome") == "running" and existing.get("replaces") == call.replaces
            ):
                raise ValueError(
                    "These corrected arguments were already attempted; inspect their result"
                )
        if write:
            self.value["attempts"].setdefault(
                key,
                {
                    "tool": call.tool,
                    "outcome": "running",
                    "safe_to_replace": False,
                    "replaces": call.replaces,
                    "reason": call.why,
                    "fields": argument_preview(call.args),
                },
            )
        if readonly:
            generation = self.value["browser_generation"]
            # Every browser look counts again once the page has changed since: a scout going
            # "back to jobs" after each listing it opened was refused on the third as a
            # repeated read that made no progress, though a listing had been opened in between.
            read_key = (
                f"{key}:browser:{generation}"
                if call.tool.startswith("browser.") and generation
                else key
            )
            count = self.value["reads"].get(read_key, 0)
            if count >= MAX_REPEAT_READS:
                raise ValueError(
                    "Repeated identical reads made no progress; change the search or ask for input"
                )
            self.value["reads"][read_key] = count + 1
        if selected:
            # Taking the step after a repeating one is the agent's word that its rounds are done.
            for step in self.value["steps"]:
                if step["id"] in selected["depends_on"] and in_rounds(step):
                    step["status"] = "done"
            selected["status"] = "running"
        self.event(
            "tool_started",
            tool=call.tool,
            step=selected["id"] if selected else None,
            fingerprint=key,
        )
        return selected, key

    def result(self, call, selected, key, outcome, *, write=False, resolve=True):
        if outcome == "done" and call.tool in BROWSER_PROGRESS:
            self.value["browser_generation"] += 1
        if selected:
            selected["status"] = (
                outcome
                if outcome in {"proposed", "previewed"}
                else "done"
                if outcome == "done"
                else "blocked"
            )
            if outcome == "done" and repeating(selected):
                selected["rounds"] = int(selected.get("rounds", 0)) + 1
                selected["status"] = "waiting"  # open for its next round, or to be moved past
        if write:
            self.value["writes"][key] = outcome
            attempt = self.value["attempts"].setdefault(
                key,
                {
                    "tool": call.tool,
                    "replaces": call.replaces,
                    "reason": call.why,
                    "fields": argument_preview(call.args),
                },
            )
            attempt.update(outcome=outcome, safe_to_replace=outcome in {"refused", "failed"})
            if resolve:
                self.resolve_corrections()
        self.event(
            "tool_result",
            tool=call.tool,
            step=selected["id"] if selected else None,
            outcome=outcome,
            fingerprint=key,
        )

    def sync_receipts(self, receipts, *, proposals=False):
        """Statuses come from ActionRequest, never model text. Unknown means stop."""
        for receipt in receipts:
            key, status = receipt["fingerprint"], receipt["status"]
            outcome = (
                "done"
                if status == "completed"
                else "previewed"
                if proposals and status == "previewed"
                else "proposed"
                if proposals and status == "pending" and receipt.get("held_for_review")
                else "waiting"
                if status in {"pending", "executing"}
                else "unknown"
                if status == "unknown"
                else "failed"
                if status == "failed"
                else "refused"
            )
            attempt = self.value["attempts"].setdefault(
                key,
                {
                    "tool": receipt["operation"],
                    "fields": {},
                    "replaces": None,
                },
            )
            if (
                outcome == "done"
                and receipt["operation"] in BROWSER_PROGRESS
                and attempt.get("outcome") != "done"
            ):
                # An approved action may finish outside the worker. Advance once when
                # its authoritative receipt changes to completed, not on every refresh.
                self.value["browser_generation"] += 1
            attempt.update(
                outcome=outcome,
                safe_to_replace=status in {"blocked", "failed"},
                receipt=receipt["id"],
            )
            self.value["writes"][key] = outcome
        self.resolve_corrections()

    def resolve_corrections(self):
        for key, successful in self.value["attempts"].items():
            if successful.get("outcome") != "done":
                continue
            previous_key = successful.get("replaces")
            for _ in range(MAX_CORRECTIONS):
                previous = self.value["attempts"].get(previous_key)
                if not previous or not previous.get("safe_to_replace"):
                    break
                if previous.get("recovered_by") != key:
                    self.event(
                        "action_corrected",
                        tool=successful["tool"],
                        previous=previous_key,
                        replacement=key,
                        reason=successful.get("reason", ""),
                        before=previous.get("fields", {}),
                        after=successful.get("fields", {}),
                    )
                previous["recovered_by"] = key
                self.value["writes"][previous_key] = "superseded"
                previous_key = previous.get("replaces")

    def feedback(self):
        return [
            {
                "attempt": key,
                **{
                    k: v
                    for k, v in attempt.items()
                    if k
                    in {"tool", "outcome", "safe_to_replace", "recovered_by", "replaces", "fields"}
                },
            }
            for key, attempt in list(self.value["attempts"].items())[-12:]
        ]

    def finish(self, args, *, has_evidence):
        result = Finish.model_validate(args)
        if result.status in {"completed", "no_match"} and any(
            item.get("outcome") in {"running", "waiting", "unknown"}
            for item in self.value["attempts"].values()
        ):
            raise ValueError(
                "An action needs approval or reconciliation before reporting completion"
            )
        if result.status == "completed" and any(
            s["status"] != "done" and not in_rounds(s) for s in self.value["steps"]
        ):
            raise ValueError(
                "The strategy has unfinished steps; continue, revise, or report partial"
            )
        writes = self.value["writes"].values()
        if result.status in {"completed", "no_match"} and any(
            s in {"running", "waiting", "unknown"} for s in writes
        ):
            raise ValueError(
                "An action was refused, failed or awaits approval; do not claim completion"
            )
        if any(s in {"refused", "failed"} for s in self.value["writes"].values()):
            result.status = "partial"
        if result.status == "no_match" and (not has_evidence or any(s == "done" for s in writes)):
            raise ValueError("No-match needs read evidence and cannot conceal completed changes")
        for step in self.value["steps"]:
            if in_rounds(step):
                step["status"] = "done"  # finishing ends the rounds it was repeating
        self.value["outcome"] = result.status
        self.value["verification"] = "tool_receipts" if self.value["writes"] else "model_reported"
        self.event("finish", status=result.status, verification=self.value["verification"])
        return result


def direct_plan(base: dict, request: dict, *, agent_id: str | None = None):
    """An ephemeral strategy starting point; never edit the Crew's saved recipe/membership."""
    from mavo.desk import DeskSettings
    from mavo.task_plan import TaskPlan

    desk = next((s for s in base.get("steps", []) if s.get("automation") == "agent.desk"), {})
    return TaskPlan.model_validate(
        {
            "title": "Work on your request",
            "deliver": request["text"][:300],
            "final": "desk",
            "steps": [
                {
                    "id": "desk",
                    "kind": "automation",
                    "automation": "agent.desk",
                    "title": "Choose and verify actions for this task",
                    "agent_id": agent_id,
                    "instructions": request["text"][:3000],
                    "params": DeskSettings.model_validate(desk.get("params") or {}).model_dump(),
                }
            ],
        }
    )
