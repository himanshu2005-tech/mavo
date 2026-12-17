"""Assigned-worker journal over AdaptiveState and TaskRunner; never a tool executor."""

import re
from copy import deepcopy

from mavo.action_registry import READ_ACTIONS
from mavo.adaptive import AdaptiveState, Decision, fingerprint, in_rounds, repeating
from mavo.database import ActionRequest, TaskRun

GUIDE = (
    "\nRUN-LOCAL PLANNING: include strategy:{reason,steps:[{id,title,tool,depends_on:[]}]} "
    "in your first checkpoint (at most 12 concrete steps). Use ONLY the exact offered action "
    "names, plus observe (context already supplied) and report (your final artifact/verdict). "
    "For each action, plan_step names its strategy step; each step is one action. "
    "A click completes ONE interaction, never 'scan all pages' or the Crew objective. A browser "
    'step titled with each/every/all/remaining ("Open each listing") is done in rounds: it '
    "stays in ready_steps with its rounds count, take it again for the next page or listing, "
    "and take the step after it only once the coverage is complete. "
    "Use the supplied ready_steps for your next action. An old completed step ID is not "
    "a reusable loop label. Read each new page and track actual coverage separately. "
    "You may plan the next bounded batch, then replace remaining intentions with a new strategy. "
    "Omit strategy when unchanged. Read ACTUAL tool results before deciding what to do next. "
    "Do not repeat a completed action or pretend a proposed action executed. When an action "
    "was safely rejected, a correction may include replaces:<attempt hash> and why. Never "
    "correct by bypassing permissions, or retry an uncertain write. Pending review proposals "
    "are not execution. Return continue to examine results/replan; final completion requires "
    "the strategy finished, or its proposed changes ready for the separate critic. A missing "
    "necessary detail can be asked in waiting_for_input without inventing a plan. Plans never "
    "change saved responsibilities, schedules, memberships, accounts, access or model routes."
)


class WorkerPlanning:
    @staticmethod
    def ready_steps(state):
        accepted = {"done", "proposed", "previewed"}
        done = {s["id"] for s in state.value["steps"] if s["status"] in accepted or in_rounds(s)}
        return [
            {"id": s["id"], "tool": s["tool"]}
            | ({"repeats": True, "rounds": int(s.get("rounds", 0))} if repeating(s) else {})
            for s in state.value["steps"]
            if s["status"] not in accepted and set(s["depends_on"]) <= done
        ]

    @staticmethod
    def replace_strategy(candidate, strategy, allowed, *, reporting=False):
        """Reconcile the remaining graph without forgetting authoritative completed work.

        Pruning completed intentions is progress, not a correction loop. Unfinished work
        cannot disappear through that path; material changes still use the revision ceiling.
        """
        old = {s["id"]: s for s in candidate.value["steps"]}
        new = [s.model_dump() for s in strategy.steps]
        completed = {key for key, s in old.items() if s["status"] == "done"}

        def shape(step):
            return {
                **{k: step[k] for k in ("id", "tool")},
                "depends_on": sorted(set(step["depends_on"]) - completed),
            }

        remaining = {key: shape(s) for key, s in old.items() if key not in completed}
        retained = {s["id"]: shape(s) for s in new if s["id"] not in completed}
        same_completed = all(
            s["id"] not in completed or shape(s) == shape(old[s["id"]]) for s in new
        )
        progress = bool(old) and same_completed and remaining == retained
        final_report = (
            reporting
            and bool(old)
            and all(s["tool"] == "report" for s in new)
            and all(s["tool"] == "report" or s["status"] == "done" for s in old.values())
            and all(value == "done" for value in candidate.value["writes"].values())
        )
        if any(s["tool"] not in allowed | {"observe", "report"} for s in new):
            raise ValueError(
                "Strategy contains an unavailable tool; it cannot request new permissions"
            )
        if progress or final_report:
            candidate.value["steps"] = [
                {
                    **s,
                    "status": old[s["id"]]["status"]
                    if s["id"] in old and shape(s) == shape(old[s["id"]])
                    else "waiting",
                }
                | (
                    {"rounds": old[s["id"]]["rounds"]}
                    if s["id"] in old
                    and shape(s) == shape(old[s["id"]])
                    and "rounds" in old[s["id"]]
                    else {}
                )
                for s in new
            ]
            for step in candidate.value["steps"]:
                if step["id"] in completed and shape(step) == shape(old[step["id"]]):
                    step["title"] = old[step["id"]]["title"]
            candidate.event("plan_progress", reason=strategy.reason, steps=candidate.value["steps"])
        elif [shape(s) for s in old.values()] != [shape(s) for s in new]:
            candidate.revise(strategy, allowed | {"observe", "report"})
            for step in candidate.value["steps"]:
                previous = old.get(step["id"])
                if previous and shape(step) == shape(previous):
                    step["status"] = previous["status"]
                    if "rounds" in previous:
                        step["rounds"] = previous["rounds"]
                    if previous["status"] == "done":
                        step["title"] = previous["title"]

    @staticmethod
    def bind_page_turn(action, candidate, simulated):
        """A click (or key press) named at a ready step planned as a read: the way to the next
        page of a list ("Next", "2"), then its read. An agent reading a placement portal planned
        "page2" as a read, clicked for it, was refused twice and never read page 2. The click
        gets its own step just before that read, which now waits for it. Nothing else is
        rebound: an unknown or unready step is still refused, and the click is still checked
        against the person's action settings like any other."""
        if action.operation not in {"browser.click", "browser.press"} or not action.plan_step:
            return
        steps = simulated.value["steps"]
        done = {s["id"] for s in steps if s["status"] in {"done", "proposed", "previewed"}}
        named = next((s for s in steps if s["id"] == action.plan_step), None)
        if named is None:
            # Already bound by an earlier check of this same reply (it is checked when proposed
            # and again when accepted): "read_page_4_turn" is the turn for "read_page_4". A
            # scout's run crashed on the second check, which did not know the name it was given.
            named = next(
                (
                    s
                    for s in steps
                    if s["tool"] == "browser.read"
                    and re.fullmatch(
                        re.escape(s["id"][:18]) + r"_turn|" + re.escape(s["id"][:16]) + r"_turn\d+",
                        action.plan_step,
                    )
                ),
                None,
            )
        if (
            named is None
            or named["tool"] != "browser.read"
            or named["status"] in {"done", "proposed", "previewed"}
            or not set(named["depends_on"]) <= done
        ):
            return
        taken = {s["id"] for s in steps} | {s["id"] for s in candidate.value["steps"]}
        turn = f"{named['id'][:18]}_turn"
        n = 1
        while turn in taken:
            turn, n = f"{named['id'][:16]}_turn{n}", n + 1
        for state in (simulated, candidate):  # the same step in the plan and its simulation
            graph = state.value["steps"]
            read = next((s for s in graph if s["id"] == named["id"]), None)
            if read is None:
                continue
            graph.insert(
                graph.index(read),
                {
                    "id": turn,
                    "title": f"Go to {read['title']}"[:160],
                    "tool": action.operation,
                    "depends_on": list(read["depends_on"]),
                    "status": "waiting",
                },
            )
            read["depends_on"] = [turn]
        action.plan_step = turn

    @staticmethod
    def bind_inspection(action, candidate, simulated, *, extend=True):
        """Recover stale/missing labels for permitted, read-only browser inspection.

        A known but unready step is never bypassed. Writes are never rebound. An explicit
        replacement graph is never implicitly extended. Pending effects still block new work.
        """
        operation = action.operation
        if operation not in {
            "browser.open", "browser.read", "browser.search", "browser.navigate", "browser.fetch"
        }:
            return
        if operation not in READ_ACTIONS:
            return
        ids = {step["id"] for step in simulated.value["steps"]}
        named = next((s for s in simulated.value["steps"] if s["id"] == action.plan_step), None)
        if named and named["status"] != "done":
            return
        call = Decision(tool=operation, args=action.arguments)  # a look: no page scoping
        try:
            selected = simulated.select(call, proposals=True)
        except ValueError:
            selected = None
        if selected:
            action.plan_step = selected["id"]
            return
        if any(s["tool"] == operation and s["status"] != "done" for s in simulated.value["steps"]):
            # Unknown labels must not evade dependencies or ambiguous ready assignments.
            # The model must select the actual step or submit a validated replacement graph.
            return
        if operation == "browser.read" and any(
            s["tool"] == operation and s["status"] == "done" for s in simulated.value["steps"]
        ):
            action.plan_step = None  # bounded re-read; advances no other intention
            return
        if not extend:
            return
        if (
            any(
                s["tool"] not in READ_ACTIONS | {"observe", "report"}
                and not (s["status"] == "done" and s["tool"].startswith("browser."))
                for s in candidate.value["steps"]
            )
            or any(value != "done" for value in candidate.value["writes"].values())
            or any(
                not candidate.value["attempts"].get(key, {}).get("tool", "").startswith("browser.")
                for key in candidate.value["writes"]
            )
        ):
            return
        if len(candidate.value["steps"]) >= 12:
            raise ValueError(
                "Inspection needs a new bounded strategy; the current 12-step batch is full"
            )
        key = f"inspect_{len(candidate.value['steps']) + 1}"
        while key in ids:
            key += "_next"
        new = {"id": key, "title": "Inspect browser context", "tool": operation, "depends_on": []}
        for state in (candidate, simulated):
            # Appending one authorized read is ordinary evidence collection, not rewriting
            # the remaining graph. Step, decision, model, repeat-read and policy limits apply.
            state.value["steps"].append({**new, "status": "waiting"})
            state.event("inspection_added", step=key, tool=operation)
        action.plan_step = key

    def __init__(self, runtime, crew, task, step, *, context):
        self.runtime, self.crew = runtime, crew
        self.task_id, self.step_id = task.id, step["id"]
        self.context = context
        saved = step.get("adaptive") or {}
        self.replacing = bool(saved and saved.get("iteration", 0) != step.get("iteration", 0))
        self.state = AdaptiveState(saved)
        self.iteration = step.get("iteration", 0)
        self.state.value["mode"] = "agent"
        self.state.value["iteration"] = self.iteration
        if self.replacing:
            # A reviewer requested a complete replacement; retain receipts and ceilings.
            self.state.value["steps"] = []
            self.state.value["outcome"] = "running"
        self.refresh()

    @classmethod
    def load(cls, runtime, crew, *, context=False):
        config = crew.configuration_plan or {}
        if config.get("planning_mode") != "adaptive":
            return None
        with runtime.factory() as session:
            task = session.get(TaskRun, config.get("task_run_id"))
            if not task or task.status != "running":
                raise ValueError("Adaptive planning needs an active assigned task")
            step = next((s for s in task.steps if s["id"] == config.get("task_step_id")), None)
            if not step:
                raise ValueError("The adaptive assignment was removed")
            return cls(runtime, crew, task, step, context=context)

    def save(self):
        # Uses the existing CAS checkpoint authority; parallel agents cannot erase peers.
        self.runtime.task_runner.change(
            self.task_id, self.step_id, adaptive=deepcopy(self.state.value)
        )

    def refresh(self):
        receipts = self.state.value["receipts"]
        with self.runtime.factory() as session:
            for receipt in receipts:
                row = session.get(ActionRequest, receipt["id"])
                if not row or row.crew_id != self.crew.id:
                    raise ValueError(
                        "An assigned action receipt is unavailable; reconcile before retry"
                    )
                receipt["status"] = row.status
        # Replacement iterations may contain an unchanged operation/arguments pair.
        # Retain history, but only its latest receipt determines the active ledger state.
        latest = list({r["fingerprint"]: r for r in receipts}.values())
        self.state.sync_receipts(latest, proposals=True)
        for receipt in latest:
            if (
                receipt["status"] == "rejected"
                and receipt.get("held_for_review")
                and (self.replacing or receipt.get("superseded"))
            ):
                receipt["superseded"] = True
                key = receipt["fingerprint"]
                self.state.value["writes"][key] = "superseded"
                self.state.value["attempts"][key]["outcome"] = "superseded"
            if receipt.get("revision") == self.state.value["revision"]:
                for step in self.state.value["steps"]:
                    if step["id"] == receipt.get("step"):
                        step["status"] = self.state.value["writes"][receipt["fingerprint"]]
                        if step["status"] in {"waiting", "unknown", "refused", "failed"}:
                            step["status"] = "blocked"

    # Actions whose target ("ref": "e31") only means something on the page it was read from.
    ON_PAGE = {
        "browser.click",
        "browser.double_click",
        "browser.hover",
        "browser.fill",
        "browser.select",
        "browser.press",
        "browser.drag",
        "browser.upload",
    }

    def current_page(self) -> str:
        desktop = getattr(getattr(self, "runtime", None), "actions", None)
        page = getattr(getattr(desktop, "desktop", None), "page", None)
        try:
            return str(page.url) if page is not None and not page.is_closed() else ""
        except Exception:  # noqa: BLE001 - no page: identified by its arguments alone
            return ""

    def decision(self, action):
        args = dict(action.arguments)
        if action.operation in self.ON_PAGE and (page := self.current_page()):
            # The same "ref" on another page is another element: a placement portal's page 5
            # "Next" was refused as a repeat of page 1's ("That change already has a receipt")
            # and the pages after it were never read. Kept in the plan's journal only; the
            # action itself is unchanged. The same click on the same page is still a repeat.
            args["_on_page"] = page.split("#", 1)[0][:500]
        return Decision(
            tool=action.operation,
            args=args,
            plan_step=getattr(action, "plan_step", None),
            replaces=getattr(action, "replaces", None),
            why=getattr(action, "why", ""),
        )

    def prepare(self, checkpoint, allowed):
        candidate = AdaptiveState(deepcopy(self.state.value))
        candidate.value.update(mode="agent", iteration=self.iteration)
        if checkpoint.strategy:
            # A plan step names what it means to do; it runs nothing itself. One named for its
            # own thinking ("summarise") is its report work. One naming a real tool it was not
            # given ("check the calendar" for a reviewer without it) is kept as a step of its
            # own work, never a tool: a plan never grants access, and every action is still
            # checked on its own against what it may do. Refusing the whole plan failed a slot
            # reviewer's run twice. The step that refers to an action it does propose keeps it.
            proposed = {a.operation for a in checkpoint.actions}
            for step in checkpoint.strategy.steps:
                if (
                    step.tool not in allowed
                    and step.tool not in {"observe", "report"}
                    and step.tool not in proposed
                    and step.tool not in {"plan.update", "done"}
                ):
                    step.tool = "report"
            self.replace_strategy(
                candidate,
                checkpoint.strategy,
                set(allowed),
                reporting=checkpoint.state == "wait_for_next_review" and not checkpoint.actions,
            )
        if not candidate.value["steps"]:
            if checkpoint.question and not checkpoint.actions:
                return candidate
            if checkpoint.actions and any(
                a.operation not in READ_ACTIONS for a in checkpoint.actions
            ):
                # A change (send, book) is planned before it is made.
                raise ValueError("Write a strategy before executing actions")
            if checkpoint.actions:
                # Only looking things up, with no plan written: its plan is those look-ups, then
                # its report. Refused, a reviewer that checked the calendar failed its run.
                from mavo.adaptive import Strategy

                looks = [
                    {
                        "id": f"look_{n}",
                        "title": (getattr(a, "run_text", None) or a.operation)[:160],
                        "tool": a.operation,
                    }
                    for n, a in enumerate(checkpoint.actions[:11])
                ]
                candidate.revise(
                    Strategy.model_validate(
                        {
                            "reason": "Looked things up, then reported",
                            "steps": [
                                *looks,
                                {
                                    "id": "report",
                                    "title": "Write it up",
                                    "tool": "report",
                                    "depends_on": [s["id"] for s in looks],
                                },
                            ],
                        }
                    ),
                    set(allowed) | {"observe", "report"},
                )
                for n, action in enumerate(checkpoint.actions[:11]):
                    if not action.plan_step:
                        action.plan_step = f"look_{n}"
            else:
                # A report written straight from what it was given, with nothing to act on: its
                # plan is that. (Refusing it failed a news brief's test on its plan's form.)
                from mavo.adaptive import Strategy

                steps = [{"id": "report", "title": "Write it up", "tool": "report"}]
                if self.context:
                    steps = [
                        {"id": "observe", "title": "Look at what it was given", "tool": "observe"},
                        {**steps[0], "depends_on": ["observe"]},
                    ]
                candidate.revise(
                    Strategy.model_validate(
                        {
                            "reason": "Reported from what it was given; nothing to act on",
                            "steps": steps,
                        }
                    ),
                    set(allowed) | {"observe", "report"},
                )
        for s in candidate.value["steps"]:
            if s["tool"] == "observe":
                # Looking at what it was given runs nothing, wherever it sits in the plan. Only
                # with nothing given is it a claim to have seen what does not exist.
                if not self.context:
                    raise ValueError(
                        "Nothing was given to look at: plan a read with an offered action instead"
                    )
                s["status"] = "done"
        # Validate the WHOLE batch on a detached copy before executing its first action.
        simulated = AdaptiveState(deepcopy(candidate.value))
        for action in checkpoint.actions:
            if action.operation not in allowed:
                raise ValueError(
                    f"The strategy cannot use an unavailable action: {action.operation}. "
                    "Available actions: " + (", ".join(sorted(allowed)) or "none (report only)")
                )
            self.bind_inspection(action, candidate, simulated, extend=not checkpoint.strategy)
            self.bind_page_turn(action, candidate, simulated)
            call = self.decision(action)
            if action.operation not in READ_ACTIONS and any(
                outcome in {"waiting", "unknown"} for outcome in simulated.value["writes"].values()
            ):
                raise ValueError(
                    "A prior change needs approval or reconciliation before another write"
                )
            key = fingerprint(call.tool, call.args)
            if simulated.value["writes"].get(key) in {"done", "proposed", "previewed"}:
                raise ValueError(
                    "That change already has a receipt; revise remaining work, do not repeat it"
                )
            try:
                selected, attempt = simulated.begin(
                    call,
                    proposals=True,
                    write=action.operation not in READ_ACTIONS,
                    readonly=action.operation in READ_ACTIONS,
                )
            except ValueError as problem:
                raise ValueError(
                    f"{problem}. Requested {action.operation} at {action.plan_step!r}. "
                    f"Ready steps: {self.ready_steps(simulated)}"
                ) from problem
            # Preflight only; this detached simulation is never persisted as execution.
            simulated.result(
                call, selected, attempt, "done", write=action.operation not in READ_ACTIONS
            )
        return candidate

    def accept(self, checkpoint, allowed):
        self.state = self.prepare(checkpoint, allowed)
        self.state.count()
        self.save()

    def begin(self, action):
        call = self.decision(action)
        selected, key = self.state.begin(
            call,
            readonly=action.operation in READ_ACTIONS,
            write=action.operation not in READ_ACTIONS,
            proposals=True,
        )
        self.state.count()
        self.save()  # durable intention BEFORE any effect
        return call, selected, key

    def attach(self, action, outcome, prepared, *, held=False):
        call, selected, key = prepared
        status = outcome["status"]
        result = (
            "done"
            if status == "completed"
            else "previewed"
            if status == "previewed"
            else "proposed"
            if status == "pending" and held
            else "waiting"
            if status in {"pending", "executing"}
            else "unknown"
            if status == "unknown"
            else "failed"
            if status == "failed"
            else "refused"
        )
        self.state.result(call, selected, key, result, write=action.operation not in READ_ACTIONS)
        if action.operation not in READ_ACTIONS:
            self.state.value["receipts"] = [
                r for r in self.state.value["receipts"] if r["id"] != outcome["id"]
            ] + [
                {
                    "id": outcome["id"],
                    "operation": action.operation,
                    "fingerprint": key,
                    "status": status,
                    "held_for_review": held or status == "previewed",
                    "step": selected["id"] if selected else None,
                    "revision": self.state.value["revision"],
                }
            ]
        self.save()

    def reject(self, action, prepared, *, safe=False):
        call, selected, key = prepared
        self.state.result(
            call, selected, key, "refused", write=action.operation not in READ_ACTIONS
        )
        if key in self.state.value["attempts"]:
            self.state.value["attempts"][key]["safe_to_replace"] = safe
        self.save()

    def local_result(self, action, prepared, success):
        call, selected, key = prepared
        self.state.result(call, selected, key, "done" if success else "refused", write=True)
        self.save()

    def conclude(self, checkpoint):
        if checkpoint.state != "wait_for_next_review":
            return
        accepted = {"done", "proposed", "previewed", "skipped"}
        # A change Mavo refused or that failed is settled: its outcome is known and the agent was
        # shown it. A meeting agent's booking was refused (the slot was busy), every finish was
        # then refused as "unresolved", and it inspected the same refusal 41 times until it ran
        # out of steps with its reply to the sender already held for its checker.
        settled_writes = {
            key for key, outcome in self.state.value["writes"].items()
            if outcome in {"refused", "failed", "superseded"}
        }
        for s in self.state.value["steps"]:
            if s["status"] == "blocked":
                s["status"] = "skipped"
        status = {x["id"]: x for x in self.state.value["steps"]}
        # A look it did not take changes nothing: finishing without it leaves no half-made
        # change behind, which is what this check guards. An agent rewrote its plan each turn
        # with a fresh "read the Credits page" step (the read had been done the turn before),
        # was refused finishing every time, and read the same page 18 times until stopped.
        for s in self.state.value["steps"]:
            if s["tool"] in READ_ACTIONS and s["status"] not in accepted:
                s["status"] = "skipped"
        settled = True
        while settled:  # its writing steps in any order they were listed
            settled = False
            for s in self.state.value["steps"]:
                if (
                    s["tool"] == "report"
                    and s["status"] not in accepted
                    and all(
                        status[dep]["status"] in accepted
                        for dep in s["depends_on"]
                        if dep in status
                    )
                ):
                    s["status"] = "done"  # the checkpoint itself, not a claim about tool work
                    settled = True
        unfinished = [s for s in self.state.value["steps"] if s["status"] not in accepted]
        if unfinished:
            # Refused once, it is told and may go on. Refused again with nothing done in between,
            # going on is only a loop: it finishes with what it has, as partial, and says so.
            moved = self.state.progress()
            if self.state.value.get("finish_refused_at") != moved:
                self.state.value["finish_refused_at"] = moved
                self.save()
                raise ValueError(
                    "The strategy has unfinished work: "
                    + ", ".join(f'"{s["id"]}" ({s["tool"]})' for s in unfinished[:4])
                    + ". Do it now, or finish again to report what is done and what is not."
                )
            for s in unfinished:
                s["status"] = "skipped"
            settled_writes.add("unfinished")
        if any(
            s in {"running", "waiting", "unknown"} for s in self.state.value["writes"].values()
        ):
            raise ValueError("A change is unresolved; inspect its actual outcome before finishing")
        values = self.state.value["writes"].values()
        self.state.value["outcome"] = (
            "awaiting_review"
            if "proposed" in values
            else "previewed"
            if "previewed" in values
            else "partial"
            if settled_writes
            else "completed"
        )
        self.state.value["verification"] = (
            "tool_receipts" if self.state.value["receipts"] else "model_reported"
        )
        self.save()


def settle_plans(session, run):
    """After critic release, mirror authoritative receipts into the recorded source plan."""
    from mavo.database import CrewAgent

    changed = []
    for step in run.steps:
        saved = step.get("adaptive") or {}
        if saved.get("mode") != "agent":
            changed.append(step)
            continue
        state = deepcopy(saved)
        source = next((s for s in run.plan["steps"] if s["id"] == step["id"]), {})
        member = session.get(CrewAgent, source.get("agent_id"))
        for receipt in state.get("receipts", []):
            row = session.get(ActionRequest, receipt["id"])
            if not row or not member or row.crew_id != member.worker_id:
                continue
            receipt["status"] = row.status
            if receipt.get("revision") == state["revision"]:
                for intention in state["steps"]:
                    if intention["id"] == receipt.get("step"):
                        intention["status"] = (
                            "done"
                            if row.status == "completed"
                            else "previewed"
                            if row.status == "previewed"
                            else "blocked"
                        )
        journal = AdaptiveState(state)
        latest = list({r["fingerprint"]: r for r in state.get("receipts", [])}.values())
        journal.sync_receipts(latest, proposals=True)
        state.update(journal.value)
        for receipt in latest:
            if receipt.get("superseded") and receipt["status"] == "rejected":
                key = receipt["fingerprint"]
                state["writes"][key] = "superseded"
                state["attempts"][key]["outcome"] = "superseded"
        if state.get("outcome") == "awaiting_review":
            state["outcome"] = (
                "completed" if all(s["status"] == "done" for s in state["steps"]) else "blocked"
            )
        changed.append({**step, "adaptive": state})
    run.steps = changed
