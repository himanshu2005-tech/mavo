"""Agents work the way people do.

A person doing a recurring job knows what day and time it is and where they are, has a usual
way of doing the job, notices when today is different and changes course, and remembers what
went wrong last time. An agent here gets the same three things:

- its SITUATION: the date, time, part of day, time zone, when it runs and when it last ran, and
  the person's saved place (a name only, never coordinates, and only with location access);
- its ROUTINE: the steps it took on its last successful run, which it starts from next time
  (so it runs the same way unless something calls for a change);
- its LESSONS: why it had to change its plan on earlier runs.

The model decides when the routine fits and when to change it; code only records what it did.
Permissions, budgets, approvals and completed-action protection stay with code, as before.
"""

from __future__ import annotations

import re
from datetime import datetime

ROUTINE_STEPS = 12
LESSONS_KEPT = 6
SHAPES_KEPT = 5


def part_of_day(hour: int) -> str:
    if hour < 5:
        return "night"
    if hour < 12:
        return "morning"
    if hour < 17:
        return "afternoon"
    if hour < 21:
        return "evening"
    return "night"


def ago(then: datetime | None, now: datetime) -> str:
    if then is None:
        return "never (this is its first run)"
    if then.tzinfo is None:
        from datetime import UTC

        then = then.replace(tzinfo=UTC)
    minutes = int((now - then).total_seconds() // 60)
    if minutes < 2:
        return "just now"
    if minutes < 90:
        return f"{minutes} minutes ago"
    if minutes < 48 * 60:
        return f"{minutes // 60} hours ago"
    return f"{minutes // 1440} days ago"


def place(session) -> str | None:
    """The person's saved place, as words, only when Mavo may use it."""
    from mavo.database import WorkspaceSetting
    from mavo.resource_access import read_access

    saved = session.get(WorkspaceSetting, "weather-location")
    value = dict(saved.value or {}) if saved else {}
    if not value:
        return None
    access = read_access(session)
    allowed = (
        access.location if value.get("source") == "device" else (access.location or access.weather)
    )
    if not allowed:
        return None
    parts = [
        str(value.get(k) or "").strip()
        for k in ("name", "region", "country")
        if str(value.get(k) or "").strip() and value.get(k) != "Current location"
    ]
    return ", ".join(dict.fromkeys(parts))[:160] or None


def owner_of(session, crew):
    """The agent the person made: a member's worker answers to its Crew."""
    from mavo.database import CrewAgent, CrewInstance

    if crew is None:
        return None
    member = session.query(CrewAgent).filter(CrewAgent.worker_id == crew.id).first()
    if member is not None and member.crew_id != crew.id:
        return session.get(CrewInstance, member.crew_id) or crew
    return crew


def situation(session, crew, now: datetime | None = None) -> str:
    """Facts about when and where the agent is working, for it to use when they matter."""
    from mavo.recipes import trigger_words

    now = (now or datetime.now()).astimezone()
    owner = owner_of(session, crew) or crew
    offset = now.strftime("%z")
    lines = [
        f"Today is {now:%A, %d %B %Y}. It is {now:%H:%M} ({part_of_day(now.hour)}), "
        f"time zone {now.tzname()} (UTC{offset[:3]}:{offset[3:]}).",
    ]
    if owner is not None:
        lines.append(f"You run {trigger_words(owner)}.")
        from sqlalchemy import select

        from mavo.database import TaskRun

        # Its last FINISHED run: last_run_at is set as this very run starts.
        last = session.scalar(
            select(TaskRun.finished_at)
            .where(TaskRun.crew_id == owner.id, TaskRun.finished_at.is_not(None))
            .order_by(TaskRun.finished_at.desc())
            .limit(1)
        )
        lines.append(f"Your last run was {ago(last, now)}.")
    where = place(session)
    if where:
        lines.append(f"The person is in {where}.")
    return (
        "\nSITUATION (facts; use them when they matter, such as 'today', 'tonight', 'since your "
        "last run' or 'near me'; do not recite them otherwise): " + " ".join(lines)
    )


def member_key(session, run_plan: dict, step_id: str) -> str | None:
    from mavo.database import CrewAgent

    source = next((s for s in run_plan.get("steps") or [] if s.get("id") == step_id), {})
    member = session.get(CrewAgent, source.get("agent_id")) if source.get("agent_id") else None
    return member.key if member else None


def job_mark(owner) -> str:
    import hashlib

    return hashlib.sha256((owner.responsibilities or "").encode()).hexdigest()[:16]


def memory_of(session, task_id: str, step_id: str) -> tuple[dict | None, list[str]]:
    """The routine and lessons of the member working this step, kept on its agent."""
    from mavo.database import CrewInstance, TaskRun

    run = session.get(TaskRun, task_id)
    owner = session.get(CrewInstance, run.crew_id) if run and run.crew_id else None
    key = member_key(session, run.plan or {}, step_id) if run else None
    if owner is None or key is None:
        return None, []
    plan = owner.configuration_plan or {}
    routine = (plan.get("routines") or {}).get(key)
    if routine and routine.get("for_job") and routine["for_job"] != job_mark(owner):
        routine = {**routine, "job_changed": True}
    return routine, list((plan.get("lessons") or {}).get(key) or [])


def memory_prompt(routine: dict | None, lessons: list[str]) -> str:
    text = ""
    if routine and routine.get("steps"):
        steps = "\n".join(
            f"{n}. {s['title']} ({s['tool']})" for n, s in enumerate(routine["steps"], 1)
        )
        runs = int(routine.get("runs") or 1)
        text += (
            f"\nYOUR ROUTINE (how you did this job on your last {runs} successful "
            f"run{'s' if runs != 1 else ''}):\n{steps}\n"
            "Start from it, the way a person does their usual job: keep what still fits, so "
            "your work is the same each time. Change it when today's input, the time, or a new "
            "need calls for something different, and say why in strategy.reason. Never repeat "
            "a step only because it is in the routine."
        )
        usual = usual_line(routine.get("shapes") or [])
        if usual:
            text += (
                f"\nA NORMAL RUN looks like this ({usual}). A day far from it (much more, much "
                "less, a source with nothing) is worth a different plan, and a word in your report."
            )
        if routine.get("failed_last"):
            text += "\nYour last run with this routine FAILED: plan another way this time."
        if routine.get("job_changed"):
            text += (
                " The person has changed your job since: check every step against the job as "
                "it is now, and drop, change or add steps so it fits."
            )
    if lessons:
        text += "\nWHAT YOU LEARNED ON EARLIER RUNS:\n" + "\n".join(f"- {x}" for x in lessons)
    return text


def member_of(session, run_plan: dict, step_id: str):
    from mavo.database import CrewAgent

    source = next((s for s in run_plan.get("steps") or [] if s.get("id") == step_id), {})
    return session.get(CrewAgent, source.get("agent_id")) if source.get("agent_id") else None


SECTION = re.compile(r"\\(?:sub)*section\b|^#{1,4} ", re.M)
ITEM = re.compile(r"\\item\b|^\s*(?:[-*\u2022]|\d+[.)])\s", re.M)


def shape_of(member, step: dict) -> dict:
    """What a run looked like, never what it said: how many items it was given from each
    source, and how long its report was (words, sections, list items)."""
    observation = (member.worker.observation or {}) if member and member.worker else {}
    sources: dict[str, int] = {}
    snapshots = (observation.get("source_receipts") or {}).get("snapshots") or {}
    for name, snap in snapshots.items():
        if isinstance(snap, dict) and isinstance(snap.get("items"), list):
            sources[str(name)] = len(snap["items"])
    for name, check in (observation.get("google_read_checks") or {}).items():
        if isinstance(check, dict):
            sources[str(name)] = int(check.get("supplied_item_count") or 0)
    text = str(step.get("output") or "")
    return {
        "sources": sources,
        "words": len(text.split()),
        "sections": len(SECTION.findall(text)),
        "items": len(ITEM.findall(text)),
    }


def usual_line(shapes: list[dict]) -> str:
    """The shapes of its recent good runs, as one line: what a normal day looks like."""
    if not shapes:
        return ""

    def middle(values):
        values = sorted(values)
        return values[len(values) // 2]

    names = sorted({n for s in shapes for n in s.get("sources", {})})
    parts = []
    if names:
        counts = ", ".join(
            f"{n} ~{middle([s.get('sources', {}).get(n, 0) for s in shapes])}" for n in names[:12]
        )
        parts.append(f"items given: {counts}")
    parts.append(
        f"your report: ~{middle([s.get('words', 0) for s in shapes])} words, "
        f"~{middle([s.get('sections', 0) for s in shapes])} sections, "
        f"~{middle([s.get('items', 0) for s in shapes])} list items"
    )
    return "; ".join(parts)


def learn_from_run(session, run) -> None:
    """After a run, what each member that plans its own work learned:

    - a run like its routine: the routine counts one more run, and its shape is kept;
    - a run that worked another way: kept as a candidate, and only when the same other way
      works again (or its routine had just failed, or its job changed) does it become the new
      routine. One odd day never rewrites how it works;
    - why it changed course: a lesson. A failed run teaches lessons, never sets a routine.
    """
    from mavo.database import CrewInstance

    if not run.crew_id or run.status not in {"done", "failed", "needs_you"}:
        return
    owner = session.get(CrewInstance, run.crew_id)
    if owner is None:
        return
    plan = dict(owner.configuration_plan or {})
    routines = dict(plan.get("routines") or {})
    lessons = {k: list(v) for k, v in (plan.get("lessons") or {}).items()}
    candidates = dict(plan.get("routine_candidates") or {})
    day = (run.finished_at or datetime.now()).astimezone().strftime("%d %b")
    changed = False
    if plan.get("pipeline") == "three_stage" and any(
        x.get("id") == "think" for x in run.steps or []
    ):
        # Three stages: its planner learns what its checker had to correct, and why a run of
        # its own failed (never the AI service or Google being down).
        think = next(x for x in run.steps if x.get("id") == "think")
        talk = think.get("conversation") or []
        # What the checker asked to change: its notes the planner then answered with a fix (its
        # later "the fix is right" is not a correction). A playbook's planner has its own name.
        fixes = [
            t.get("said")
            for t, then in zip(talk, talk[1:], strict=False)
            if t.get("who") == "Checker" and then.get("who") not in {"Checker", "Sorter"}
        ]
        corrected = bool(fixes)
        notes = [f"Your checker had to correct: {fixes[-1]}"] if corrected and fixes else []
        if run.status == "failed" and not any(x.get("outside") for x in run.steps or []):
            notes.append(f"A run failed: {str(run.error or '')[:200]}")
        kept = lessons.get("planner", [])
        for note in notes:
            if note.strip() and not any(note[:160] in old for old in kept):
                kept = [*kept, f"{day}: {note[:240]}"][-LESSONS_KEPT:]
                changed = True
        if kept:
            lessons["planner"] = kept
    for step in run.steps or []:
        state = step.get("adaptive") or {}
        if state.get("mode") != "agent":
            continue
        member = member_of(session, run.plan or {}, step["id"])
        if member is None:
            continue
        key = member.key
        taken = [
            {"title": str(s.get("title") or "")[:80], "tool": str(s.get("tool") or "")[:60]}
            for s in state.get("steps") or []
            if s.get("status") in {"done", "previewed"} and s.get("title")
        ][:ROUTINE_STEPS]
        path = [(s["title"], s["tool"]) for s in taken]
        before = routines.get(key)
        usual = [(s["title"], s["tool"]) for s in (before or {}).get("steps") or []]
        # Done, or, in a setup test, its changes shown instead of made ("previewed") or held for
        # its checker: an agent that acts learned nothing from a passing test otherwise.
        finished = run.status == "done" and state.get("outcome") in {
            "completed",
            "previewed",
            "awaiting_review",
        }
        # Why it changed course: a plan revised after it began, a failure it tried another
        # way after, or a first plan that left its routine. A first plan's own reason is none.
        reasons = [
            str(e.get("reason") or "").strip()
            for e in state.get("events") or []
            if e.get("kind") == "replan" and int(e.get("revision") or 0) > 1
        ]
        if step.get("repaired_from"):
            reasons.insert(0, "First try failed (" + str(step["repaired_from"])[:160] + ")")
        if finished and before and taken and path != usual:
            first = next((e for e in state.get("events") or [] if e.get("kind") == "replan"), None)
            if first and first.get("reason"):
                reasons.insert(0, str(first["reason"]).strip())
        kept = lessons.get(key, [])
        for reason in dict.fromkeys(r for r in reasons if r):
            if not any(reason[:240] in old for old in kept):
                kept = [*kept, f"{day}: {reason[:240]}"][-LESSONS_KEPT:]
                changed = True
        if kept:
            lessons[key] = kept
        if (
            not finished
            and run.status == "failed"
            and not any(x.get("outside") for x in run.steps or [])
        ):
            # Its own failure (not the AI service or Google being down): the next run is told
            # what went wrong, so it does not make the same mistake.
            why = str(step.get("error") or run.error or "").strip()
            if why and not any(why[:160] in old for old in kept):
                lessons[key] = [*kept, f"{day}: A run failed: {why[:200]}"][-LESSONS_KEPT:]
                changed = True
        if not finished:
            if before and not before.get("failed_last"):
                routines[key] = {**before, "failed_last": True}
                changed = True
            continue
        if not taken:
            continue
        shape = shape_of(member, step)
        if before is None or path == usual:
            routines[key] = {
                "steps": taken,
                "runs": int(before.get("runs") or 1) + 1 if before else 1,
                "since": before.get("since") if before else day,
                "for_job": job_mark(owner),
                "shapes": [*(before or {}).get("shapes", []), shape][-SHAPES_KEPT:],
            }
            candidates.pop(key, None)
            changed = True
            continue
        candidate = candidates.get(key)
        again = bool(candidate) and [(s["title"], s["tool"]) for s in candidate["steps"]] == path
        if again or before.get("failed_last") or before.get("for_job") != job_mark(owner):
            routines[key] = {
                "steps": taken,
                "runs": 2 if again else 1,
                "since": day,
                "for_job": job_mark(owner),
                "shapes": [shape],
                "replaced": [s["title"] for s in before["steps"]][:ROUTINE_STEPS],
            }
            candidates.pop(key, None)
        else:
            candidates[key] = {"steps": taken, "since": day}
        changed = True
    if changed:
        plan["routines"], plan["lessons"] = routines, lessons
        plan["routine_candidates"] = candidates
        owner.configuration_plan = plan


def carry_over(adapter_plan: dict, source) -> None:
    """A setup test's routine and lessons become the agent's own: what it was tested doing is
    how it starts its first real run."""
    found = {k: adapter_plan.get(k) for k in ("routines", "lessons") if adapter_plan.get(k)}
    if found:
        source.configuration_plan = {**(source.configuration_plan or {}), **found}


def add_lesson(session, worker_id: str, lesson: str) -> bool:
    """A lesson for the member whose worker this is, kept on its agent: the next run reads it.
    Each said once, the newest kept."""
    from mavo.database import CrewAgent, CrewInstance

    member = session.query(CrewAgent).filter(CrewAgent.worker_id == worker_id).first()
    owner = session.get(CrewInstance, member.crew_id) if member else None
    key = member.key if member else None
    if member is None:
        # An agent in three stages acts as itself: its planner learns (three_stage.py).
        owner = session.get(CrewInstance, worker_id)
        if owner is None or (owner.configuration_plan or {}).get("pipeline") != "three_stage":
            return False
        key = "planner"
    if owner is None or not lesson.strip():
        return False
    plan = dict(owner.configuration_plan or {})
    lessons = {k: list(v) for k, v in (plan.get("lessons") or {}).items()}
    kept = lessons.get(key, [])
    text = lesson.strip()[:240]
    if any(text in old for old in kept):
        return False
    day = datetime.now().astimezone().strftime("%d %b")
    lessons[key] = [*kept, f"{day}: {text}"][-LESSONS_KEPT:]
    owner.configuration_plan = {**plan, "lessons": lessons}
    return True


def turned_down(session, row, note: str | None = None) -> None:
    """The person said no to a change it proposed: it learns not to propose that again, in the
    person's own terms when they said what to do instead; and that instead reaches its next run
    as something they said."""
    from mavo.database import CrewInstance

    what = (row.target_summary or row.operation or "a change").strip()
    said = (note or "").strip()[:1000]
    add_lesson(
        session,
        row.crew_id,
        f"The person turned down: {what}."
        + (
            f" They said: {said}"
            if said
            else " Do not propose it again unless they ask; find what they would want instead."
        ),
    )
    if said:
        owner = owner_of(session, session.get(CrewInstance, row.crew_id))
        if owner is not None:
            heard = [
                *(owner.observation or {}).get("user_messages", []),
                f"About the change I turned down ({what[:160]}): {said}",
            ][-8:]
            owner.observation = {**(owner.observation or {}), "user_messages": heard}


def routine_titles(plan: dict, limit: int = 12) -> list[str]:
    """The routine to show the person: its own helpers' steps, in team order, each routine once.
    Mavo's Outcome Steward keeps one too (it checks the work and writes it up); that is Mavo's
    review, not the agent's job, so it is shown only when nothing else was kept."""
    from mavo.action_registry import CATALOG
    from mavo.crew_composition import is_steward

    routines = plan.get("routines") or {}
    agents = (plan.get("composition") or {}).get("agents") or []
    order = [a.get("key") for a in agents]
    steward = {a.get("key") for a in agents if is_steward(a)}
    keys = sorted(routines, key=lambda k: order.index(k) if k in order else len(order))
    own = [k for k in keys if k not in steward] or keys
    seen, titles = set(), []
    for key in own:
        # An agent sometimes titles a step with an action's own name ("notion.search"): the
        # person sees what it does ("Search Notion"), never the internal name.
        steps = [
            CATALOG[s["title"]][1] if s.get("title") in CATALOG else s.get("title")
            for s in (routines[key] or {}).get("steps") or []
            if s.get("title")
        ]
        if steps and tuple(steps) not in seen:
            seen.add(tuple(steps))
            titles += steps
    return titles[:limit]
