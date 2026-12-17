"""What an agent is told before it decides, found by following links, never by handing it all:

- what its teammates (the person's other agents) already did about the same mail or people: an
  email thread, an address, or a name links their action to what this run gathered, and an action
  made in the same piece of work (the same agent, minutes apart) comes along with it. An inbox
  brief asked the person to pick a meeting time that another agent had already booked.
- the facts about the person that concern this run: each fact is linked to the people, places
  and words it mentions, and those linked to what was gathered come first (rare links count for
  more), plus the facts one link away from them ("Rahul Mehta is their mentor" brings "Rahul
  Mehta's number is ..."). The planner can look up more by name (recall).
"""

from __future__ import annotations

import json
import math
import re
from datetime import UTC, timedelta

from sqlalchemy import select

from mavo.database import ActionRequest, utcnow

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
WORD = re.compile(r"[A-Za-z][A-Za-z0-9-]{2,}")  # "Acme's" links as Acme
# Words that link nothing: they are in almost every email, event and fact.
STOP = set(
    "the and for with you your their they them this that from have has are was were will "
    "would can could should not but all any our out about into over after before when what "
    "which who whom how why where there here then than also just more most some such only "
    "very each other its his her she him new now may might must shall been being his hers "
    "re fw fwd fyi subject dear hello thanks thank regards best mail email message reply sent "
    "via per get got let lets meeting please today tomorrow yesterday monday tuesday wednesday "
    "thursday friday saturday sunday mon tue wed thu fri sat sun am pm ist utc com org net www "
    "http https gmail noreply no-reply".split()
)
WINDOW = timedelta(days=7)  # what teammates did this week
SAME_WORK = timedelta(minutes=10)  # an agent's actions this close together are one piece of work
LIVE = {"completed", "pending", "executing"}
IDS = ("id", "thread_id", "threadId", "message_id", "in_reply_to")


def words(text: str) -> set[str]:
    return {w.lower() for w in WORD.findall(text or "") if w.lower() not in STOP}


def emails(text: str) -> set[str]:
    return {e.casefold() for e in EMAIL.findall(text or "")}


def name_words(text: str) -> set[str]:
    """The words of a display name ("Rahul Mehta <rahul@x.com>" gives rahul, mehta)."""
    return words(EMAIL.sub(" ", text or "").replace("<", " ").replace(">", " "))


def items_of(inputs: dict) -> list[dict]:
    """Every item a run gathered (an email, an event, a task), from each read's JSON."""
    found = []
    for value in inputs.values():
        try:
            data = json.loads(value) if isinstance(value, str) else value
        except ValueError:
            continue
        rows = data.get("items") if isinstance(data, dict) else data
        if isinstance(rows, list):
            found.extend(r for r in rows if isinstance(r, dict))
    return found


def links_of_items(items: list[dict]) -> tuple[set[str], set[str], set[str]]:
    """Exact links (ids, threads, addresses), people's name words, and topic words."""
    exact, names, topic = set(), set(), set()
    for item in items:
        exact |= {str(item[k]) for k in IDS if item.get(k)}
        for k in ("sender", "from", "to", "cc", "organizer", "attendees"):
            text = json.dumps(item.get(k), default=str) if item.get(k) else ""
            exact |= emails(text)
            names |= name_words(text)
        topic |= words(" ".join(str(item.get(k) or "") for k in ("subject", "summary", "title")))
    return exact, names, topic


def action_links(row: ActionRequest) -> tuple[set[str], set[str]]:
    args = row.arguments or {}
    exact = {str(args[k]) for k in IDS if args.get(k)} | emails(json.dumps(args, default=str))
    text = " ".join(
        str(args.get(k) or "") for k in ("summary", "subject", "title", "description", "to")
    )
    return exact, words(f"{text} {row.target_summary or ''}")


def teammates(session, crew_id: str | None, inputs: dict, limit: int = 10) -> list[dict]:
    """What the person's other agents did this week about what this run gathered, linked by a
    thread, an address or a name, with the rest of the same piece of work."""
    from mavo.action_rules import CATALOG

    items = items_of(inputs)
    if not items:
        return []
    exact, names, topic = links_of_items(items)
    since = utcnow() - WINDOW
    rows = [
        r
        for r in session.scalars(
            select(ActionRequest)
            .where(ActionRequest.crew_id.is_not(None), ActionRequest.crew_id != (crew_id or ""))
            .order_by(ActionRequest.created_at)
        )
        if r.status in LIVE and aware(r.created_at) >= aware(since)
    ]
    linked: dict[str, ActionRequest] = {}
    for row in rows:
        ids, said = action_links(row)
        if ids & exact or (said & names) or len(said & topic) >= 2:
            linked[row.id] = row
    # The same piece of work: a booking made seconds before the reply that said so.
    for row in rows:
        if row.id not in linked and any(
            other.crew_id == row.crew_id
            and abs(aware(other.created_at) - aware(row.created_at)) <= SAME_WORK
            for other in list(linked.values())
        ):
            linked[row.id] = row
    # What they DID: their changes. Their searches and page reads only matched by time.
    from mavo.action_loop import catalog

    entries = catalog()
    # Nor work on this computer (commands, files, windows): never about a mail or a person,
    # it matched by the workplace path's words, and one install filled the list.
    linked = {
        k: r
        for k, r in linked.items()
        if not (entries.get(r.operation) and entries[r.operation].read_only)
        and r.operation.split(".")[0] not in {"terminal", "windows", "files", "project", "helper"}
    }
    out = []
    for row in sorted(linked.values(), key=lambda r: aware(r.created_at))[-limit:]:
        args = row.arguments or {}
        name = row.crew_name or "another agent"
        out.append(
            {
                "agent": "a one-time task" if name.startswith("One-time access") else name,
                "did": CATALOG.get(row.operation, ("", row.operation))[1],
                "about": row.target_summary or args.get("summary") or args.get("subject") or "",
                **({"to": args["to"]} if args.get("to") else {}),
                **(
                    {"when": f"{args.get('start')} to {args.get('end')}"}
                    if args.get("start")
                    else {}
                ),
                "status": "done" if row.status == "completed" else "waiting for the person's OK",
                "at": aware(row.created_at).astimezone().strftime("%a %d %b, %I:%M %p"),
            }
        )
    return out


def own_work(session, crew_id: str | None, inputs: dict, limit: int = 8) -> list[dict]:
    """What THIS agent already did this week about what this run is about: its own case log.

    An interview agent offered Rahul two times, and when he chose one its checker refused the
    confirmation ("no evidence of that agreement"): the run had his answer, not its own offer.
    Asked by the person to send him a link, it no longer knew which thread or address. Linked
    as teammates() links (thread, address, name); with nothing gathered (the person answering
    it), its latest own work."""
    from mavo.action_rules import CATALOG

    if not crew_id:
        return []
    since = utcnow() - WINDOW
    rows = [
        r
        for r in session.scalars(
            select(ActionRequest)
            .where(ActionRequest.crew_id == crew_id)
            .order_by(ActionRequest.created_at)
        )
        if r.status in LIVE and aware(r.created_at) >= aware(since)
    ]
    items = items_of(inputs)
    if items:
        exact, names, topic = links_of_items(items)
        rows = [
            r
            for r in rows
            if (lambda ids, said: ids & exact or said & names or len(said & topic) >= 2)(
                *action_links(r)
            )
        ]
    out = []
    for row in rows[-limit:]:
        args = row.arguments or {}
        wrote = args.get("body") or args.get("text") or args.get("description") or ""
        out.append(
            {
                "did": CATALOG.get(row.operation, ("", row.operation))[1],
                "about": row.target_summary or args.get("summary") or args.get("subject") or "",
                **{
                    k: args[k]
                    for k in ("to", "thread_id", "message_id", "in_reply_to")
                    if args.get(k)
                },
                **(
                    {"when": f"{args.get('start')} to {args.get('end')}"}
                    if args.get("start")
                    else {}
                ),
                **({"you_wrote": str(wrote)[:500]} if wrote else {}),
                "status": "done" if row.status == "completed" else "waiting for the person's OK",
                "at": aware(row.created_at).astimezone().strftime("%a %d %b, %I:%M %p"),
            }
        )
    return out


def aware(moment):
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def recall(lines: list[str], about: str, limit: int = 12) -> list[str]:
    """The facts linked to these words, strongest first, then those one link away."""
    if not lines:
        return []
    index = [words(line) | emails(line) for line in lines]
    seen: dict[str, int] = {}
    for links in index:
        for link in links:
            seen[link] = seen.get(link, 0) + 1
    weight = {link: math.log(1 + len(lines) / n) for link, n in seen.items()}
    wanted = words(about) | emails(about)
    score = [sum(weight[x] for x in links & wanted) for links in index]
    picked = [i for i in sorted(range(len(lines)), key=lambda i: -score[i]) if score[i] > 0]
    picked = picked[:limit]
    # One link away: a rare name or place a chosen fact shares with another fact.
    rare = {x for i in picked for x in index[i] if seen[x] <= 3 and x not in wanted}
    for i in range(len(lines)):
        if len(picked) >= limit:
            break
        if i not in picked and index[i] & rare:
            picked.append(i)
    return [lines[i] for i in sorted(picked)]
