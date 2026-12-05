"""An inbox agent's playbooks: its job, split by the model into the kinds of email it handles.

One prompt ("manage my inbox: book meetings people ask for, send my résumé when a recruiter asks,
just tell me about newsletters") covers mail that needs very different handling. A single
planner deciding a whole inbox at once mixed them up; separate agents per case would each read
the same inbox and answer the same email twice. So one agent keeps the inbox, and its job is
split once into playbooks: when each applies, how it is handled, and which of the agent's
actions it may use. Each run, the model sorts the new emails into them, and each group is
decided on its own (three_stage.think), with only its playbook's instructions and actions.

The split is the model's, never keywords: it is made from the job's own words, again only when
the job or what the agent may do changes, and it always has a catch-all. When the job is not
about handling different kinds of mail, there are no playbooks and the agent decides as before.
Nothing here can fail a run: without playbooks, or when sorting fails, it decides as one.
"""

from __future__ import annotations

import hashlib
import json

MAX_PLAYBOOKS = 6
CATCH_ALL = "Anything else"

SPLIT = """You organise a Mavo agent's work. Its JOB is below. When the job is handling the
person's incoming email, and different kinds of email need different handling, split it into
playbooks: one for each kind of email the job names or clearly implies (for example meeting
requests, someone asking for a document, things to add as tasks, newsletters to only report).
Use the job's own words; add nothing it does not ask for.

THE JOB: {job}

WHAT THE AGENT MAY DO: {actions}

Reply with ONLY one JSON object:
{{"playbooks": [{{"name": "<2 to 4 words, e.g. Meeting requests>",
  "when": "<which emails this is for, in one plain sentence>",
  "how": "<how to handle them, from the job: what to check, what to do, when to ask the
  person first>",
  "actions": [<the operations above this playbook may use; none for only reporting>]}}]}}

At most {most} playbooks. Give an empty list when the job is not about handling different kinds
of email (one kind only, or not email at all)."""

SORT = """You sort a Mavo agent's new emails into its playbooks. For each email, choose the one
playbook it belongs to, from what the email is actually about (not its sender alone). When none
fits, choose "{catch_all}".

PLAYBOOKS:
{playbooks}

Reply with ONLY one JSON object: {{"sorted": {{"<email id>": "<playbook name>"}}}}"""


def key_of(job: str, ops: list[str]) -> str:
    """What the playbooks were made from: they are made again when it changes."""
    return hashlib.sha256((job + "|" + ",".join(sorted(ops))).encode()).hexdigest()[:16]


def tidy(value, ops: list[str]) -> list[dict]:
    """The model's playbooks, only their shape tidied: names unique and short, actions only the
    agent's own, and a catch-all for mail that fits none of them."""
    kept: list[dict] = []
    for p in (value or {}).get("playbooks") or [] if isinstance(value, dict) else []:
        if not isinstance(p, dict):
            continue
        name = " ".join(str(p.get("name") or "").split())[:40]
        if not name or name.casefold() in {k["name"].casefold() for k in kept}:
            continue
        kept.append(
            {
                "name": name,
                "when": " ".join(str(p.get("when") or "").split())[:300],
                "how": " ".join(str(p.get("how") or "").split())[:1200],
                "actions": [a for a in p.get("actions") or [] if a in ops],
            }
        )
        if len(kept) == MAX_PLAYBOOKS:
            break
    if len(kept) < 2:
        return []  # one kind of mail, or none: decided as one, as before
    if not any(k["name"].casefold() == CATCH_ALL.casefold() for k in kept):
        kept.append(
            {
                "name": CATCH_ALL,
                "when": "Email that fits none of the other playbooks.",
                "how": "Tell the person briefly what it is and whether it needs them. Act only "
                "when it is clearly part of the job; when unsure, ask.",
                "actions": [],
            }
        )
    return kept


async def playbooks_for(runner, run_id, route, crew_id, job: str, ops: list[str]) -> list[dict]:
    """The agent's playbooks, made by the model from its job the first time (and again when the
    job or its actions change), kept with the agent. [] when its job needs none."""
    from mavo.database import CrewInstance
    from mavo.three_stage import action_lines, ask

    key = key_of(job, ops)
    with runner.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        saved = ((crew.configuration_plan or {}).get("playbooks") or {}) if crew else {}
    if saved.get("for") == key:
        return list(saved.get("items") or [])
    try:
        value, _ = await ask(
            runner,
            run_id,
            route,
            SPLIT.format(job=job, actions=action_lines(ops) or "(only report)", most=MAX_PLAYBOOKS),
            "Split the job into playbooks.",
        )
    except Exception:  # noqa: BLE001 - without playbooks it decides as one, as before
        return []
    items = tidy(value, ops)
    with runner.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        if crew is not None:
            crew.configuration_plan = {
                **(crew.configuration_plan or {}),
                "playbooks": {"for": key, "items": items},
            }
            session.commit()
    return items


async def sort_mail(
    runner, run_id, route, playbooks: list[dict], emails: list[dict], texts: dict | None = None
) -> dict:
    """{email id: playbook name} for these emails; an email the model leaves out or puts in a
    playbook that does not exist goes to the catch-all."""
    from mavo.three_stage import ask

    names = {p["name"].casefold(): p["name"] for p in playbooks}
    catch_all = next(
        (p["name"] for p in playbooks if p["name"] == CATCH_ALL), playbooks[-1]["name"]
    )
    listed = "\n".join(f"- {p['name']}: {p['when']}" for p in playbooks)
    shown = [
        {
            "id": str(e.get("id")),
            "from": e.get("sender") or e.get("from"),
            "subject": e.get("subject"),
            # What it says, from its full text when read: a resume request was in the body,
            # under a subject that only said "You've Been Shortlisted".
            "says": str(
                (texts or {}).get(str(e.get("id"))) or e.get("snippet") or e.get("text") or ""
            )[:1500],
        }
        for e in emails
    ]
    value, _ = await ask(
        runner,
        run_id,
        route,
        SORT.format(catch_all=catch_all, playbooks=listed),
        json.dumps(shown, default=str)[:40000],
    )
    picked = value.get("sorted") if isinstance(value.get("sorted"), dict) else {}
    return {
        e["id"]: names.get(str(picked.get(e["id"]) or "").strip().casefold(), catch_all)
        for e in shown
    }
