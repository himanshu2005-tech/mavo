"""A one-time task: the steps, who does each, and what the person needs back.

The chat plans a task the moment someone asks for a job rather than a lasting responsibility
("create a Microsoft form with name and email and tell me the link", "research X, write it up,
have it checked"). Each step is done by one of:
- a helper: a one-time, think-only agent (a critic, a verifier, a writer...). No tools. It reads
  what it is given and answers. It exists for one call.
- an agent: a one-time agent that may use tools once, under the person's own default Actions
  settings (never more than they have turned on). It lives for the task and is deleted after.
- a crew: one of the person's existing Crew, handed an instruction.
- an automation: something saved earlier, run without any model.
"""

from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_STEPS = 8
INTERNAL_STEPS = 72  # with the steps Mavo adds and a team's expanded members
CALL_CEILING = 40  # the model chooses a budget for the job; nothing may exceed this
STEP_ID = re.compile(r"^[a-z][a-z0-9_]{0,23}$")


# Connected apps whose reads a one-time agent may use (Notion, Slack: mcp_connectors; WhatsApp).
CONNECTOR_READERS = {"notion", "slack", "whatsapp"}
# A step that makes or changes something in Notion, by its own words.
NOTION_CHANGE = re.compile(
    r"\b(create|add|make|build|write|update|edit|insert|populate|fill|put)\b[^.\n]{0,60}"
    r"\bnotion\b",
    re.I,
)
# A step that finds things on the web, by its own words. Planned as a think-only step ("Collect
# syllabus and PYQ sources", no tools) it answered "no data to process", and the next step asked
# the person where to fetch the papers. It is given search and the page reader.
RESEARCH_NEED = re.compile(
    r"\b(?:research|collect|gather|find|look ?up|search|fetch|download|scrape|compile|source"
    r"|analy[sz]|compar|investigat|survey|explor|evaluat|benchmark|discover|find out|study"
    r"|identif|track down)\w*"
    r"\b[^.\n]{0,80}\b(?:sources?|papers?|syllabus|pdfs?|websites?|sites?|web|online|internet"
    r"|articles?|reports?|prices?|pricing|costs?|fees?|news|reviews?|ratings?|rankings?|pyqs?"
    r"|documents?|links?|official|questions?|exams?|tests?|statistics|stats|facts|figures"
    r"|information|info|details|listings?|jobs?|openings?|products?|brands?|models?|specs"
    r"|specifications?|features?|alternatives?|options|competitors?|companies|startups?"
    r"|market|industry|trends?|studies|research|publications?|data|datasets?|laws?"
    r"|regulations?|rules|policies|guidelines|guides?|tutorials?|courses?|universities"
    r"|colleges?|programs?|scholarships?|events?|conferences?|schedules?|timetables?|rates?"
    r"|scores?|results|deals?|offers?|hotels?|flights?|restaurants?|places|destinations?"
    r"|recipes?|libraries|frameworks?|tools|apps?|software|history|background|examples?)\b"
    # Or simply named for it: "Collect previous-year questions", "Research the market".
    r"|^\s*(?:research|collect|gather|look ?up|search|scrape|compile|analy[sz]e|compare"
    r"|investigate|survey)\b",
    re.I,
)
# What a step may do beside researching and still be given the web: write up or file what it
# found (a Notion page, a draft, a reminder, a file). A step that reads the person's own mail,
# calendar or files works on those, not the web.
RESEARCH_OUTPUTS = {
    "notion.search", "notion.fetch", "notion.create_page", "notion.create_database",
    "notion.update_page", "calendar.create", "tasks.create", "gmail.draft", "files.write",
    "project.write", "user.remind",
}
# Words of a step that works from what earlier steps gave it: not one that searches.
FROM_EARLIER = re.compile(
    r"\b(?:supplied|provided|given|above|previous step|earlier step|from step|the source output"
    r"|using only)\b",
    re.I,
)
# Changes in the person's Google account an agent plans and Mavo then makes, one act step each.
# Never a send: an email goes out only from an act step the planner itself wrote.
HANDED_ON = ("calendar.create", "tasks.create", "gmail.draft")
NOTION_TOOLS = (
    "notion.search",
    "notion.fetch",
    "notion.create_page",
    "notion.create_database",
    "notion.update_page",
)
# Browser actions that only look at a page: replaced by reading without the browser.
BROWSING = (
    "browser.open", "browser.read", "browser.navigate", "browser.scroll", "browser.wait",
    "browser.close", "browser.fetch",
)
# Actions that do something on a page: those steps keep the browser.
INTERACTS = {
    "browser.click", "browser.double_click", "browser.hover", "browser.drag", "browser.fill",
    "browser.upload", "browser.select", "browser.press",
}
# Pages of the person's own: signed in, their account. Those steps keep the browser.
# Account words count only when they are the person's ("my dashboard", "your credits balance"):
# "a trusted educational portal" kept the browser for a public syllabus search, and the agent
# stumbled through invented addresses in it.
PERSONAL_PAGE = re.compile(
    r"\b(?:sign[ -]?in|signed[ -]?in|log[ -]?in|login|logged in|account page"
    r"|(?:my|your|our|their|the person's|the user's)\s+(?:[\w-]+\s+){0,2}"
    r"(?:accounts?|dashboard|profile|balance|credits?|billing|orders?|bookings?"
    r"|subscriptions?|wallet|cart|inbox|portal|forms?|applications?))\b",
    re.I,
)
# A site that is an app the person works in when signed in (forms.example.com, docs., mail.,
# app., my., dashboard., console.): its steps keep the browser.
PERSONAL_SITE = re.compile(
    r"(?:^|[./])(?:forms?|docs|sheets|slides|drive|mail|inbox|calendar|app|apps|my|account"
    r"|accounts|dashboard|console|admin|portal|billing|login|signin|auth)(?:[./]|$)",
    re.I,
)
RESEARCH_WAY = (
    "How to research: search the web a few times with different words; from the results, "
    "pick every site that fits (official ones first) and read each with browser.fetch (one "
    "address per action, several actions in one batch); follow a page's LINKS with "
    "browser.fetch when the details are a level deeper (a linked PDF, a detail page). When "
    "official data cannot be reached (a broken site, a missing file), use reputable secondary "
    "sources (well-known reference and review sites, established publications, community "
    "archives, published comparisons and analyses) and say which you used; "
    "never stop with nothing because the official site failed. Then answer from what those "
    "pages say, naming where each fact came from."
)
NOTION_MAKES = ("notion.create_page", "notion.create_database")
NOTION_ROWS = (
    "A Notion database: make it once (its columns in schema as one CREATE TABLE line, for "
    "example CREATE TABLE (\"Topic\" TITLE, \"Subject\" SELECT('A', 'B'), \"Marks\" NUMBER)), "
    "then add every row with notion.create_page into that database (parent: its data source, "
    "several rows in one batch). The job is done only when the rows are in it."
)
NOTION_WHERE = (
    "Where in Notion: if the person named a page, put it there (find it with notion.search). "
    "If they did not, do not ask: leave the parent out, so Notion makes it a private page at the "
    "top of their workspace, and say in your answer where it is."
)


def app_change(operation) -> bool:
    """A change in Notion or Slack (their MCP servers' own forms): done by an agent."""
    from mavo.action_registry import READ_ACTIONS

    return (
        isinstance(operation, str)
        and operation.split(".")[0] in {"notion", "slack"}
        and operation not in READ_ACTIONS
    )


class TaskStep(BaseModel):
    # A model writes these plans, and a small slip (a messy address, an agent with no actions
    # listed, a step reading one that is not there) must not throw away a plan whose intent is
    # clear. What can be put right is put right, quietly; only what has no sensible reading is
    # refused.
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    id: str
    kind: Literal["helper", "agent", "crew", "automation", "skill", "read", "act"]
    title: str = Field(min_length=1, max_length=80)
    # What the person sees while this step runs, in plain present-tense words ("Reading your
    # recent emails", "Picking today's quote"): never a step name like "Final Output".
    run_text: str | None = Field(default=None, max_length=80)
    instructions: str = Field(min_length=1, max_length=3000)
    completion_criteria: str = Field(
        default="Return a verifiable deliverable or state what is blocked.", max_length=1000
    )
    deliverables: list[str] = Field(default_factory=list, max_length=8)
    role: str | None = Field(default=None, max_length=80)  # matches canonical AgentSpec roles
    uses: list[str] = Field(default_factory=list, max_length=72)  # bounded expanded fan-in
    actions: list[str] = Field(default_factory=list, max_length=10)  # agent: tools it needs
    sites: list[str] = Field(default_factory=list, max_length=5)  # agent: sites it will open
    crew_id: str | None = Field(default=None, max_length=80)
    agent_id: str | None = Field(default=None, max_length=36)
    automation: str | None = Field(default=None, max_length=60)
    skill: str | None = Field(default=None, max_length=60)  # a built-in skill (site_skills.py)
    params: dict = Field(default_factory=dict)  # the skill's parameters
    calls: int = Field(default=6, ge=1, le=20)  # agent: its own cap on model calls
    open_data: bool = False  # agent: looks things up in open data (resources/open_data.py)
    # agent: the person's own Google data it reads, read-only (calendar, tasks, gmail, drive,
    # contacts). "Plan my day" gave this to a helper, which cannot see anything, and the plan
    # was empty slots.
    google: list[str] = Field(default_factory=list, max_length=6)
    # Recipe steps (recipes.py), replayed with no model: a read of one source, and one action
    # tag run through the person's permissions with arguments from a think step's JSON.
    source: str | None = Field(default=None, max_length=60)
    new_only: bool = False
    operation: str | None = Field(default=None, max_length=60)
    args: dict = Field(default_factory=dict)
    args_from: str | None = Field(default=None, max_length=24)
    # Runs only when a step's output is empty / not empty / has a word: an empty run costs nothing.
    # Or on a field: {"step", "field", "in" | "equals" | "min" | "max" | "is"} (workflow.py).
    when: dict | None = None
    # A workflow's contracts and gates (workflow.py): what a think step must hand on, checked
    # by code before the next step gets it; and the only items of an input a step takes.
    returns: dict | None = None
    where: dict | None = None

    @model_validator(mode="before")
    @classmethod
    def tidy(cls, data):
        from mavo.action_rules import CATALOG

        if not isinstance(data, dict):
            return data
        d = dict(data)
        from mavo.workflow import tidy_contract, tidy_gate

        if d.get("when") is not None:
            d["when"] = tidy_gate(d["when"]) or cls.tidy_when(d["when"])
        d["returns"] = tidy_contract(d.get("returns"))
        d["where"] = tidy_gate(d.get("where"))
        if d.get("kind") == "act" and app_change(d.get("operation")):
            d = cls.act_as_agent(d)
        if d.get("kind") in {"read", "act"}:
            return cls.tidy_recipe_step(d)
        step_id = re.sub(r"[^a-z0-9_]", "_", str(d.get("id") or "").lower()).strip("_")[:24]
        if not step_id or not step_id[0].isalpha():
            step_id = ("s" + step_id)[:24]
        d["id"] = step_id
        d["title"] = (str(d.get("title") or "").strip() or step_id)[:80]
        d["instructions"] = (str(d.get("instructions") or "").strip() or d["title"])[:3000]
        ops = [a for a in (d.get("actions") or []) if isinstance(a, str) and a in CATALOG]
        from mavo.connectors.catalog import provider_for

        # A one-time agent cannot change the person's connected accounts (Google, GitHub):
        # "Save the plan as tasks" was given tasks.create, stopped on "Needs a connected
        # account", and the task never finished. It writes out what to add instead.
        # Persistent Crew assignments are different: their executor intersects the saved
        # Crew/member grants with account consent and action policies. Stripping their
        # actions here turned an authorized calendar writer into a copy-only planner on
        # every TaskPlan reload (including a recurring cycle's review and repair).
        # Notion, Slack and WhatsApp stay, reads and changes: that is how a one-time agent
        # works there ("what did I miss on Slack today" was planned with no tools and said it
        # could read nothing; "add a poem to my Notion page" could only search). A change is
        # granted at run time only as the person's own Actions settings allow it, their "ask
        # first" included (TaskRunner.grant_one_time); otherwise the agent says what to do.
        remote = [
            a
            for a in ops
            if provider_for(a) != "local" and provider_for(a) not in CONNECTOR_READERS
        ]
        crew_assignment = d.get("kind") == "crew" and bool(d.get("crew_id"))
        if remote and not crew_assignment:
            ops = [a for a in ops if a not in remote]
            handed = [a for a in remote if a in HANDED_ON]
            if handed:
                # "Add them to my calendar" was given to an agent that could not add: told so,
                # it still answered "All three added" and nothing was. Mavo adds them in the
                # step after it (TaskPlan.coherent), through the person's own Action rules.
                d["params"] = {**(d.get("params") or {}), "hand_on": handed[:2]}
                d["instructions"] = (
                    str(d.get("instructions") or "").strip()
                    + "\n\nDo not add or change anything yourself, and never say it was "
                    "done: list exactly each item to add, with all its details (title, date, "
                    "start and end time). Mavo adds them in the next step and reports what "
                    "was really done."
                ).strip()
            else:
                d["instructions"] = (
                    str(d.get("instructions") or "").strip()
                    + "\n\nYou cannot add to or change the person's accounts (Google Tasks, "
                    "Calendar, Gmail, GitHub) in this task: list exactly what they should add, "
                    "ready to copy."
                ).strip()
        d["actions"] = list(dict.fromkeys(ops))[:10]
        d["sites"] = clean_sites(d.get("sites"))
        d["uses"] = [u for u in (d.get("uses") or []) if isinstance(u, str)][:72]
        try:
            d["calls"] = max(1, min(20, int(d.get("calls", 6))))
        except (TypeError, ValueError):
            d["calls"] = 6
        kind = d.get("kind")
        if kind == "skill":
            kind = cls.tidy_skill(d)
        d["open_data"] = bool(d.get("open_data"))
        from mavo.google_permissions import GOOGLE_SERVICES

        wanted = [
            str(g).lower().removeprefix("google:").split(":")[0] for g in d.get("google") or []
        ]
        wanted = ["gmail" if g in {"mail", "email"} else g for g in wanted]
        d["google"] = [g for g in dict.fromkeys(wanted) if g in GOOGLE_SERVICES]
        if d["google"] and kind in {"helper", "agent", None}:
            kind = "agent"  # only an agent is given the person's data; a helper sees nothing
        if kind == "agent" and not d["actions"] and not d["google"]:
            # An agent that names a site needs to open and read it; one that looks things up in
            # open data needs no actions at all; with nothing to do, it only thinks.
            d["actions"] = ["browser.open", "browser.read"] if d["sites"] else []
            kind = "agent" if d["actions"] or d["open_data"] else "helper"
        elif kind == "helper" and d["actions"]:
            kind = "agent"  # it asked for tools: it is an agent
        elif kind == "crew" and not d.get("crew_id"):
            kind = "helper"
        elif kind == "automation" and not d.get("automation"):
            kind = "helper"
        elif kind not in {"helper", "agent", "crew", "automation", "skill"}:
            kind = "agent" if d["actions"] else "helper"
        if "browser.search" in d["actions"]:
            # Searching is only half of it: a result has to be opened and read. A plan that left
            # browser.open out had an agent search 26 times and never open one result.
            d["actions"] += [
                op for op in ("browser.open", "browser.read") if op not in d["actions"]
            ]
        words = f"{d.get('title') or ''} {d.get('instructions') or ''}"
        if (
            kind == "helper"
            and RESEARCH_NEED.search(words)
            and not FROM_EARLIER.search(words)
            and not d.get("uses")
        ):
            kind = "agent"
            d["actions"] = ["browser.search", "browser.fetch"]
            d["calls"] = max(d["calls"], 10)
        elif (
            kind == "agent"
            and RESEARCH_NEED.search(words)
            and not FROM_EARLIER.search(words)
            and not d.get("uses")
            and not d["google"]
            and set(d["actions"]) <= RESEARCH_OUTPUTS
        ):
            # One step that researches and then files what it found (in Notion, a draft, a
            # file), given only the filing tools: it searched Notion, found nothing on the
            # subject, and failed with nothing read from the web.
            d["actions"] = [*d["actions"], "browser.search", "browser.fetch"]
            d["calls"] = max(d["calls"], 10)
        if (
            kind == "agent"
            and set(d["actions"]) & {"browser.search", "browser.open", "browser.read"}
            and not set(d["actions"]) & INTERACTS
            and not PERSONAL_PAGE.search(words)
            and not any(PERSONAL_SITE.search(str(site)) for site in d.get("sites") or [])
        ):
            # Public research reads without the browser: search, then fetch each result. The
            # browser opens only for the person's own accounts (a sign-in, their balance).
            d["actions"] = [op for op in d["actions"] if op not in BROWSING] + ["browser.fetch"]
            if RESEARCH_WAY not in (d.get("instructions") or ""):
                d["instructions"] = f"{d.get('instructions') or ''}\n\n{RESEARCH_WAY}".strip()
        if kind == "helper" and NOTION_CHANGE.search(
            f"{d.get('title') or ''} {d.get('instructions') or ''}"
        ):
            # "Create Notion database" planned as a think-only step: it wrote "Add pages for
            # each row" and the task was marked done with nothing made. Only an agent can.
            kind = "agent"
            d["actions"] = list(NOTION_TOOLS)
            d["calls"] = max(d["calls"], 8)
        if kind == "helper":
            d["actions"], d["sites"], d["open_data"], d["google"] = [], [], False, []
        if any(op in d["actions"] for op in NOTION_MAKES) and NOTION_WHERE not in (
            d.get("instructions") or ""
        ):
            # A GATE database was ready to make, and the agent stopped to ask "workspace root or
            # a named page?". Nobody was there, so the task ended with nothing made.
            d["instructions"] = f"{d.get('instructions') or ''}\n\n{NOTION_WHERE}".strip()
        if "notion.create_database" in d["actions"]:
            # A database is made to hold rows: a step given only "create database" made an
            # empty one and called the task done. Its rows are pages in it.
            for op in ("notion.create_page", "notion.fetch"):
                if op not in d["actions"]:
                    d["actions"].append(op)
            if NOTION_ROWS not in (d.get("instructions") or ""):
                d["instructions"] = f"{d.get('instructions') or ''}\n\n{NOTION_ROWS}".strip()
        d["kind"] = kind
        return d

    @staticmethod
    def tidy_when(value):
        """{"step": id, "is": "empty" | "not_empty"} or {"step": id, "has": "word"}; else none."""
        if not isinstance(value, dict) or not isinstance(value.get("step"), str):
            return None
        step = re.sub(r"[^a-z0-9_]", "_", value["step"].lower()).strip("_")[:24]
        if value.get("is") in {"empty", "not_empty"}:
            return {"step": step, "is": value["is"]}
        if isinstance(value.get("has"), str) and value["has"].strip():
            return {"step": step, "has": value["has"].strip()[:80]}
        return {"step": step, "is": "not_empty"}

    @staticmethod
    def act_as_agent(d: dict) -> dict:
        """A change in Notion or Slack is made by an agent, not sent as planned: their actions
        take the app's own forms (Notion's page list, its markdown), which only an agent that
        reads them gets right, and corrects when the app refuses. "Create Weekend plans" was
        planned as {title, content} from a helper's JSON and stopped on "is not of type
        'array'", with nobody to fix it."""
        from mavo.action_rules import CATALOG

        operation = d["operation"]
        service = operation.split(".")[0]
        label = CATALOG[operation][1] if operation in CATALOG else operation
        looks = {"notion": ["notion.search", "notion.fetch"],
                 "slack": ["slack.search", "slack.find_channels"]}.get(service, [])
        said = str(d.get("instructions") or d.get("title") or label).strip()
        args = d.get("args") if isinstance(d.get("args"), dict) else {}
        frm = d.get("args_from") if isinstance(d.get("args_from"), str) else None
        said += f"\n\nMake this change yourself with '{label}', filled in exactly as its own " \
            "instructions ask."
        if args:
            said += " What was planned (put it in that form): " + json.dumps(args)[:1500]
        if frm:
            said += f" The step '{frm}' prepared what to write: use it, in that form."
        uses = [u for u in (d.get("uses") or []) if isinstance(u, str)]
        if frm and frm not in uses:
            uses.append(frm)
        params = d.get("params") if isinstance(d.get("params"), dict) else {}
        return {
            **{k: v for k, v in d.items() if k not in {"operation", "args", "args_from"}},
            "params": {**params, "args_step": frm} if frm else params,
            "kind": "agent",
            "instructions": said[:3000],
            "actions": [operation, *looks],
            "uses": uses,
            "calls": max(int(d.get("calls") or 6), 6),
        }

    @classmethod
    def tidy_recipe_step(cls, d: dict) -> dict:
        from mavo.action_rules import CATALOG

        step_id = re.sub(r"[^a-z0-9_]", "_", str(d.get("id") or "").lower()).strip("_")[:24]
        d["id"] = step_id if step_id and step_id[0].isalpha() else ("s" + step_id)[:24]
        d["uses"] = [u for u in (d.get("uses") or []) if isinstance(u, str)][:72]
        if d["kind"] == "read":
            source = str(d.get("source") or "").strip().lower()
            source = {"mail": "gmail", "email": "gmail", "inbox": "gmail"}.get(source, source)
            d["source"] = source
            d["title"] = str(d.get("title") or f"Read {source}")[:80]
            d["instructions"] = str(d.get("instructions") or d["title"])[:3000]
            d["new_only"] = bool(d.get("new_only"))
            if isinstance(d.get("params"), dict) and d["params"].get("filters") is not None:
                from mavo.google_lookups import LOOKUPS

                operation = source + ".search"
                if operation not in LOOKUPS:
                    raise ValueError("Filtered reads support Gmail, Calendar and Tasks only")
                LOOKUPS[operation][0].model_validate(d["params"]["filters"])
        else:
            if d.get("operation") not in CATALOG:
                raise ValueError(f"Unknown action {d.get('operation')!r}")
            d["title"] = str(d.get("title") or CATALOG[d["operation"]][1])[:80]
            d["instructions"] = str(d.get("instructions") or d["title"])[:3000]
            d["args"] = d.get("args") if isinstance(d.get("args"), dict) else {}
            frm = d.get("args_from")
            d["args_from"] = frm if isinstance(frm, str) and frm else None
            if d["args_from"] and d["args_from"] not in d["uses"]:
                d["uses"].append(d["args_from"])
        for key in ("actions", "sites", "google"):
            d[key] = []
        return d

    @staticmethod
    def tidy_skill(d: dict) -> str:
        """A skill step runs Mavo's own code for a known job, so what it needs comes from the skill,
        not from the plan. A skill that does not exist, or parameters that do not fit it, still
        leave a plan whose instructions say what to do: an agent does it from those."""
        from mavo.site_skills import SKILLS

        skill = SKILLS.get(str(d.get("skill") or ""))
        if skill is not None and skill.id == "web.read":
            # Web research goes through Mavo's rounds (search, read the results, judge, repeat):
            # the browser skill returned one raw search and read no page, and the Notion step
            # after it had nothing to file.
            params = d.get("params") if isinstance(d.get("params"), dict) else {}
            words = [str(params.get("query") or "").strip()]
            words += [str(w).strip() for w in params.get("also") or [] if str(w).strip()]
            asked = "; ".join(w for w in words if w)
            given = str(d.get("instructions") or "").strip()
            d["instructions"] = (
                given + (f"\nSearch for: {asked}." if asked and asked not in given else "")
            ).strip() or f"Find out: {asked or d.get('title') or 'what the task needs'}."
            d["skill"], d["params"], d["sites"] = None, {}, []
            d["actions"] = ["browser.search", "browser.fetch"]
            d["calls"] = max(int(d.get("calls") or 0), 10)
            return "agent"
        try:
            if skill is None:
                raise ValueError("no such skill")
            d["params"] = skill.model.model_validate(d.get("params") or {}).model_dump()
        except ValueError:
            d["skill"], d["params"] = None, {}
            if d["actions"] or d["sites"]:
                return "agent"
            d["actions"] = ["browser.open", "browser.read"] if d["sites"] else []
            return "agent" if d["actions"] else "helper"
        d["actions"], d["sites"] = list(skill.actions), list(skill.sites)
        return "skill"


def clean_sites(values) -> list[str]:
    """Hostnames only: no scheme, path, port or credentials. What is not a hostname is dropped."""
    cleaned = []
    for value in values or []:
        host = str(value).strip().lower().removeprefix("https://").removeprefix("http://")
        host = host.split("/")[0].split("?")[0].split("@")[-1].split(":")[0].strip(".")
        if re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,251}[a-z0-9]", host) and "." in host:
            cleaned.append(host)
    return list(dict.fromkeys(cleaned))[:5]


class TaskPlan(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=80)
    deliver: str = Field(min_length=1, max_length=300)  # what the person needs back, and only that
    steps: list[TaskStep] = Field(min_length=1, max_length=72)
    expanded_crews: bool = False  # internal expansion of the <=8 public assignments
    final: str | None = Field(default=None, max_length=24)  # the step whose answer is the result
    model_calls: int = Field(default=12, ge=2, le=CALL_CEILING)  # chosen by the model, capped
    concurrency: int = Field(default=3, ge=1, le=4)
    timeout_seconds: int = Field(default=900, ge=30, le=3600)
    trigger_context: dict = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def tidy(cls, data):
        if not isinstance(data, dict):
            return data
        d = dict(data)
        build = next(
            (
                s
                for s in d.get("steps") or []
                if isinstance(s, dict) and s.get("skill") == "team.build"
            ),
            None,
        )
        # A build already made into the team's one step (it carries its project) stays as it is.
        given = build.get("params") if isinstance(build, dict) else None
        settled = isinstance(given, dict) and bool(given.get("project"))
        if build is not None and not (settled and len(d.get("steps") or []) == 1):
            # "Build me a ..." is the whole team, not whatever else the plan tried around it.
            from mavo.team_build import team_plan

            params = build.get("params") if isinstance(build.get("params"), dict) else {}
            request = str(
                params.get("request") or build.get("instructions") or d.get("title") or ""
            )
            if len(request.strip()) >= 3:
                d = team_plan(request, params.get("name"))
                if isinstance(data.get("model_calls"), int):
                    d["model_calls"] = data["model_calls"]
        d["title"] = (str(d.get("title") or "").strip() or "Task")[:80]
        d["deliver"] = (str(d.get("deliver") or "").strip() or "The result")[:300]
        if isinstance(d.get("steps"), list):
            # The planner's eight are checked where a plan comes in (validate_planning_graph).
            # Read back here, a plan keeps the steps Mavo added to it (the details each action
            # takes): cut to eight, a crew lost its last step, "Send & reply", on every run.
            d["steps"] = d["steps"][:INTERNAL_STEPS]
        try:
            d["model_calls"] = max(2, min(CALL_CEILING, int(d.get("model_calls", 12))))
        except (TypeError, ValueError):
            d["model_calls"] = 12
        return d

    def hand_on(self):
        """An agent that planned a change it cannot make (an event, a task, a draft) is
        followed by the step that makes it: an extract of its list as the action's fields, then
        the action, through the person's Action rules. Not when the plan already does it."""
        from mavo.action_rules import CATALOG

        ids = {s.id for s in self.steps}
        for agent in [s for s in self.steps if (s.params or {}).get("hand_on")]:
            for operation in agent.params["hand_on"]:
                if any(
                    s.kind == "act" and s.operation == operation and agent.id in s.uses
                    for s in self.steps
                ) or len(self.steps) + 2 > INTERNAL_STEPS:
                    continue
                short = operation.split(".")[0][:4]
                act_id, extract_id = f"{agent.id[:14]}_{short}", f"{agent.id[:14]}_{short}_args"
                if act_id in ids or extract_id in ids:
                    continue
                label = CATALOG[operation][1] if operation in CATALOG else operation
                extract = TaskStep.model_validate(
                    {
                        "id": extract_id,
                        "kind": "helper",
                        "role": "extract",
                        "title": f"Details for {label}"[:80],
                        "instructions": f"List each item the step before planned to add, for "
                        f"{operation}.",
                        "uses": [agent.id],
                    }
                )
                act = TaskStep.model_validate(
                    {
                        "id": act_id,
                        "kind": "act",
                        "title": label,
                        "operation": operation,
                        "args_from": extract_id,
                        "uses": [extract_id],
                    }
                )
                where = self.steps.index(agent) + 1
                self.steps[where:where] = [extract, act]
                ids |= {extract_id, act_id}
                if self.final == agent.id:
                    self.final = act_id  # what was really done, not the agent's word for it
            agent.params = {k: v for k, v in agent.params.items() if k != "hand_on"}

    def without_args_steps(self):
        """A Notion or Slack change is made by an agent that writes the app's own form itself
        (act_as_agent). A helper planned before it only to turn the content into that form
        ("Convert the schedule into JSON arguments for notion.create_page") is one more place
        to lose it: a small model wrote a half page of LaTeX, and the agent's page was refused.
        The agent is given what that helper was given instead, and the helper goes."""
        for agent in [s for s in self.steps if (s.params or {}).get("args_step")]:
            frm = agent.params["args_step"]
            helper = next((s for s in self.steps if s.id == frm), None)
            others = [s for s in self.steps if s is not agent and frm in s.uses]
            agent.params = {k: v for k, v in agent.params.items() if k != "args_step"}
            if helper is None or helper.kind != "helper" or others or not helper.uses:
                continue
            agent.uses = [u for u in dict.fromkeys([*helper.uses, *agent.uses]) if u != frm]
            titles = ", ".join(f"'{s.title or s.id}'" for s in self.steps if s.id in helper.uses)
            agent.instructions = agent.instructions.replace(
                f"The step '{frm}' prepared what to write: use it, in that form.",
                f"Put in it everything {titles} produced (all of it), in that form. "
                + (helper.instructions or "")[:600],
            )
            self.steps.remove(helper)

    @model_validator(mode="after")
    def coherent(self):
        seen: dict[str, int] = {}
        for step in self.steps:  # a repeated id gets its own
            seen[step.id] = seen.get(step.id, 0) + 1
            if seen[step.id] > 1:
                step.id = f"{step.id[:20]}_{seen[step.id]}"
        self.hand_on()
        known = {step.id for step in self.steps}
        for step in self.steps:  # a step cannot read itself or one that is not there
            if step.when and step.when["step"] in known and step.when["step"] not in step.uses:
                step.uses = [*step.uses, step.when["step"]]  # its condition runs first
            step.uses = [u for u in dict.fromkeys(step.uses) if u in known and u != step.id]
        from mavo.action_registry import READ_ACTIONS

        changed_before = False
        for index, step in enumerate(self.steps):
            changes = step.kind == "act" or (
                step.kind == "agent" and any(op not in READ_ACTIONS for op in step.actions)
            )
            if index and (changes or changed_before) and not step.uses:
                # A change planned with no inputs ran beside the research it was meant to use:
                # "Create Notion database" started at once, with nothing to put in it. And a
                # check listed after the changes ran before them ("all three missing"). Each
                # waits for what came before it that nothing else waits for.
                used = {u for s in self.steps[:index] for u in s.uses}
                step.uses = [s.id for s in self.steps[:index] if s.id not in used]
            changed_before = changed_before or changes
        if levels(self.steps) is None:  # steps waiting on each other in a loop: do them in order
            for index, step in enumerate(self.steps):
                step.uses = [self.steps[index - 1].id] if index else []
        self.without_args_steps()
        known = {step.id for step in self.steps}
        # Steps that only carry out what another wrote (its details, then the action) do not
        # take its place as the result: the report stays the answer, with what they did added.
        used = {
            u
            for s in self.steps
            if s.kind != "act" and (s.role or "").lower() != "extract"
            for u in s.uses
        }
        if self.final not in known or self.final in used:
            # The result is a step nothing else waits on: the final was named as the helper
            # that drafted the Notion page's details, and the person got that half-made draft
            # instead of what the Notion step did with it.
            ends = [s.id for s in self.steps if s.id not in used]
            self.final = ends[-1] if ends else self.steps[-1].id
        final = next(s for s in self.steps if s.id == self.final)
        if final.kind == "read":
            # A read is Mavo's own code fetching data: its output is the raw record ("Source:
            # calendar Count: 6 Items: [{"id": ..."), never an answer. "What's on my calendar
            # tomorrow?" was planned as one read and showed the person 30 days of JSON. One
            # think-only step answers from it, in plain words.
            answer_id = "answer" if "answer" not in known else f"answer_{len(self.steps)}"
            self.steps.append(
                TaskStep.model_validate(
                    {
                        "id": answer_id,
                        "kind": "helper",
                        "title": "Answering",
                        "run_text": "Writing the answer",
                        "instructions": (
                            f"Answer the person's request ({self.title}) from what the step "
                            f"'{final.id}' read. Give them: {self.deliver} Keep only what the "
                            "request asks for (a day, a sender, a count): leave the rest out. "
                            "Plain sentences or a short list: no JSON, ids, field names or "
                            "time-zone codes; dates and times as a person says them. When "
                            "nothing matches, say so plainly."
                        ),
                        "uses": [final.id],
                    }
                )
            )
            self.final = answer_id
        return self


def levels(steps) -> list[list[str]] | None:
    """Steps grouped so each group only needs earlier ones (those in a group can run together).
    None when the steps depend on each other in a loop."""
    ids = {step.id for step in steps}
    # "after": runs later without reading it (a confirmation after its booking), so nothing it
    # did, skipped or failed passes on: params, as a workflow's writer sets it.
    pending = {
        step.id: set(step.uses) | {a for a in (step.params or {}).get("after") or [] if a in ids}
        for step in steps
    }
    order, done = [], set()
    while pending:
        ready = sorted(i for i, needs in pending.items() if needs <= done)
        if not ready:
            return None
        order.append(ready)
        done.update(ready)
        for i in ready:
            del pending[i]
    return order


def readable_source(source) -> bool:
    """A source a read step can read (the names read_source knows, and the aliases above)."""
    from mavo.recipes import GOOGLE_READS

    name = str(source or "").strip().lower()
    name = {"mail": "gmail", "email": "gmail", "inbox": "gmail"}.get(name, name)
    return (
        name in GOOGLE_READS
        or name.startswith("feeds:")
        or name
        in {
            "files",
            "memory",
            "weather",
        }
    )


def validate_planning_graph(raw: dict) -> None:
    """New planner/API boundary is strict; old saved plans retain their legacy normalization."""
    from mavo.action_rules import CATALOG

    steps = raw.get("steps", [])
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise ValueError("task.steps: a task must have between one and eight bounded steps")
    ids = [s.get("id") for s in steps if isinstance(s, dict)]
    if (
        len(ids) != len(steps)
        or any(not isinstance(i, str) for i in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("Task step IDs must be present and unique")
    dependencies = {}
    for step in steps:
        needs = step.get("uses") or []
        if any(dep not in ids or dep == step["id"] for dep in needs):
            raise ValueError("Task has an invalid dependency")
        if any(op not in CATALOG for op in step.get("actions", [])):
            raise ValueError("Task asks for an unsupported tool")
        if step.get("kind") == "crew" and not step.get("crew_id"):
            raise ValueError("Crew assignments require an agent ID")
        if step.get("kind") == "read" and not readable_source(step.get("source")):
            # Caught here the planner writes it again; caught when the run reads, four read
            # steps with no source stopped a whole task with "Mavo cannot read ''".
            raise ValueError(
                f"Read step {step['id']!r} needs `source`: gmail, calendar, tasks, drive, "
                "contacts, feeds:<id>, files, memory or weather"
            )
        dependencies[step["id"]] = set(needs)
    done = set()
    while dependencies:
        ready = {sid for sid, needs in dependencies.items() if needs <= done}
        if not ready:
            raise ValueError("Task dependencies must not form a cycle")
        done |= ready
        dependencies = {sid: needs for sid, needs in dependencies.items() if sid not in ready}
    if raw.get("final") and raw["final"] not in ids:
        # A final that names no step ("work", "chat"): the one step nothing else uses is it.
        used = {dep for step in steps for dep in step.get("uses") or []}
        last = [i for i in ids if i not in used]
        if len(last) != 1:
            raise ValueError("Final deliverable step does not exist")
        raw["final"] = last[0]
    # The model's call count is not checked: limits.CYCLE_MAX caps the task, whatever it wrote.


def orchestration_view(run_id: str, plan: TaskPlan) -> dict:
    """Consistent interface, without changing persistent Crew or build-member identities."""
    return {
        "id": run_id,
        "owner": "core",
        "model_calls": plan.model_calls,
        "deliverable": plan.deliver,
        "final": plan.final,
        "levels": levels(plan.steps),
        "assignments": [
            {
                "task_id": f"{run_id}:{s.id}",
                "step_id": s.id,
                "agent_id": (
                    f"agent:{s.agent_id}"
                    if s.agent_id
                    else f"crew:{s.crew_id}"
                    if s.kind == "crew"
                    else f"task:{run_id}:{s.id}"
                ),
                "dependencies": [f"{run_id}:{dep}" for dep in s.uses],
                "model_calls": s.calls,
                "completion_criteria": s.completion_criteria,
                "deliverables": s.deliverables,
                "required_capabilities": s.params.get(
                    "required_capabilities", s.actions + [f"google:{g}:read" for g in s.google]
                ),
            }
            for s in plan.steps
        ],
    }


SOURCE_WORDS = {
    "gmail": "Reading your email",
    "calendar": "Checking your calendar",
    "tasks": "Looking at your tasks",
    "drive": "Looking through your Drive",
    "contacts": "Looking at your contacts",
    "memory": "Remembering what you told Mavo",
    "files": "Reading your saved files",
}


def run_text_of(step: dict) -> str:
    """What a step is doing, for the person: its own run_text, else plain words from what it
    is (a run planned before steps had one, or a planner that left it out)."""
    kind = step.get("kind")
    said = str(step.get("run_text") or "").strip()
    # A read says what it really reads, whatever its planner wrote: a memory read called
    # "Checking your current tasks" claimed a task list it never had.
    if said and kind != "read":
        return said[:80]
    if kind == "read":
        source = str(step.get("source") or "")
        return SOURCE_WORDS.get(source.split(":")[0], "Reading " + source.split(":")[0])
    if kind == "act":
        from mavo.action_rules import CATALOG

        return CATALOG.get(step.get("operation") or "", ("", "Doing it"))[1]
    if kind == "skill" and step.get("skill") == "web.read":
        return "Searching the web"
    title = str(step.get("title") or "").strip()
    # A planner that named a step by its id ("s2") said nothing a person can read.
    if not title or title == step.get("id") or re.fullmatch(r"(?i)s(tep)?[\s_-]*\d+", title):
        return {"agent": "Working on it", "automation": "Checking"}.get(kind, "Thinking it through")
    return title[:80]
