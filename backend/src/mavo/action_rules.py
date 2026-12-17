"""User-owned action policy. Models cannot create or change these settings."""

import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy import func, select

from mavo.action_help import describe, group_help
from mavo.action_registry import ALWAYS_ASKS as ALWAYS_ASKS
from mavo.action_registry import CATALOG as CATALOG
from mavo.action_registry import LOCAL_SERVICES as LOCAL_SERVICES
from mavo.action_registry import READ_ACTIONS as LOOKS_ONLY
from mavo.connectors.catalog import action_grant, provider_for
from mavo.database import ActionRequest, CrewInstance, WorkspaceSetting, utcnow
from mavo.projects import NEEDS_APPROVAL

# Never their own switch in Actions settings: Remind you, which Mavo runs itself for every agent
# that may reach the person, and reading a page without the browser, which follows the rule for
# opening pages.
BUILT_IN = frozenset({"user.remind", "browser.fetch"})
TRUST_PREFIX = "project:"
RUN_TOOLS = {"python.exe", "blender.exe"}


def project_trusted(session, name):
    """Has the person marked this project trusted, so its runs no longer ask each time?"""
    from mavo.projects import slug_of

    try:
        row = session.get(WorkspaceSetting, TRUST_PREFIX + slug_of(str(name)))
    except ValueError:
        return False
    return bool(row and row.value.get("trusted"))


BLOCKED_INPUT_APPS = {
    "cmd.exe",
    "powershell.exe",
    "pwsh.exe",
    "windowsterminal.exe",
    "conhost.exe",
    "openconsole.exe",
    "msedge.exe",
    "chrome.exe",
    "firefox.exe",
    "brave.exe",
    "regedit.exe",
    "mmc.exe",
    "wscript.exe",
    "cscript.exe",
    "rundll32.exe",
}


APP_WINDOW_ACTIONS = frozenset(
    f"windows.{verb}" for verb in ("list", "focus", "minimize", "type", "key")
)


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    mode: Literal["restricted", "unrestricted"] = "restricted"
    folders: list[str] = Field(default_factory=list, max_length=8)
    domains: list[str] = Field(default_factory=list, max_length=20)
    apps: list[str] = Field(default_factory=list, max_length=20)
    recipients: list[str] = Field(default_factory=list, max_length=20)
    repositories: list[str] = Field(default_factory=list, max_length=10)
    # Ask me first: this action always waits for the person's OK, even when allowed. Off, an
    # allowed action runs directly. Set per action, for each agent (its setup card's switch).
    ask: bool = False

    @field_validator("repositories")
    @classmethod
    def repository_scope(cls, values):
        import re

        if any(
            not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", v)
            or any(p in {".", ".."} for p in v.split("/"))
            for v in values
        ):
            raise ValueError("Use exact owner/repository names")
        return list(dict.fromkeys(values))

    @field_validator("folders")
    @classmethod
    def folders_exist(cls, values):
        if any(len(value) > 1024 for value in values):
            raise ValueError("Folder path is too long")
        return list(dict.fromkeys(value.strip() for value in values if value.strip()))

    @field_validator("domains", "apps", "recipients")
    @classmethod
    def safe_names(cls, values, info):
        import ipaddress
        import re

        result = []
        for value in values:
            value = value.strip().lower()
            if info.field_name == "domains":
                if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?", value):
                    raise ValueError("Use exact site hostnames without paths or wildcards")
                if "." not in value or value.endswith((".localhost", ".local", ".internal")):
                    raise ValueError("Local network sites are not supported")
                try:
                    ipaddress.ip_address(value)
                except ValueError:
                    pass
                else:
                    raise ValueError("Use public site hostnames, not IP addresses")
            elif info.field_name == "apps" and not re.fullmatch(r"[a-z0-9_. -]+\.exe", value):
                raise ValueError("Use application names such as notepad.exe")
            elif info.field_name == "recipients" and not re.fullmatch(
                r"[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+", value
            ):
                raise ValueError("Use exact recipient email addresses")
            result.append(value)
        return list(dict.fromkeys(result))


class RuleChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: str
    crew_id: str | None = None
    rule: Rule

    @model_validator(mode="after")
    def valid_scope(self):
        if self.operation not in CATALOG:
            raise ValueError("Unknown action")
        service = self.operation.split(".")[0]
        if self.rule.enabled and self.rule.mode == "restricted":
            if service == "terminal" and not self.rule.folders:
                raise ValueError("Choose a folder for terminal commands")
            if service == "terminal":
                try:
                    paths = [Path(value).resolve(strict=True) for value in self.rule.folders]
                except OSError:
                    raise ValueError("Choose an existing folder") from None
                if any(
                    not Path(value).is_absolute() or not path.is_dir() or path.parent == path
                    for value, path in zip(self.rule.folders, paths, strict=True)
                ):
                    raise ValueError("Choose existing folders, not entire drives")
                self.rule.folders = [str(path) for path in paths]
            if service == "project":
                if self.rule.folders:
                    try:
                        base = Path(self.rule.folders[0]).resolve(strict=True)
                    except OSError:
                        raise ValueError("Choose an existing projects folder") from None
                    if not base.is_absolute() or not base.is_dir() or base.parent == base:
                        raise ValueError("Choose a projects folder, not an entire drive")
                    self.rule.folders = [str(base)]
                if self.operation == "project.run":
                    if not self.rule.apps:
                        raise ValueError("Choose which tools may run: python.exe or blender.exe")
                    if not set(self.rule.apps) <= RUN_TOOLS:
                        raise ValueError("Only python.exe and blender.exe can run scripts")
            if service == "browser" and not self.rule.domains:
                raise ValueError("Choose allowed browser sites")
            # Only the actions that work inside an app's window are limited to apps; freeing
            # space, locking or the volume has none to name, and asking for one blocked them.
            if self.operation in APP_WINDOW_ACTIONS and not self.rule.apps:
                raise ValueError("Choose allowed Windows apps")
            if self.operation in {
                "windows.type",
                "windows.key",
            } and BLOCKED_INPUT_APPS.intersection(self.rule.apps):
                raise ValueError("Use scoped Terminal and Browser actions for those applications")
            if (
                self.operation in {"gmail.send", "gmail.draft"}
                and self.rule.mode == "restricted"
                and not self.rule.recipients
            ):
                raise ValueError("Choose recipients before enabling automatic sends")
            if service == "github" and not self.rule.repositories:
                raise ValueError("Choose exact repositories")
        return self


class BulkRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["off", "limited", "unrestricted"]
    crew_id: str | None = None
    confirm: bool = False


class ActionRules:
    def __init__(self, factory):
        self.factory = factory

    @staticmethod
    def key(operation, crew_id=None):
        if operation == "browser.fetch":
            # Saved where it is read (read() below): an agent turned on to read python.org
            # had its rule saved under browser.fetch, never found, and stayed a draft.
            operation = "browser.open"
        return "action:" + (crew_id or "core") + ":" + operation

    def read(self, session, operation, crew_id=None):
        if operation == "browser.fetch":
            # Reading a page without the browser follows the rule for opening pages.
            operation = "browser.open"
        if crew_id:
            from mavo.crew_composition import execution_agent

            owners = session.info.setdefault("agent_policy_owners", {})
            if crew_id not in owners:
                member = execution_agent(session, crew_id)
                owners[crew_id] = member.crew_id if member else crew_id
            # Parent ownership is immutable. Policies themselves are still read fresh below.
            crew_id = owners[crew_id]
        saved = session.get(WorkspaceSetting, self.key(operation, crew_id))
        if saved:
            return saved.value
        return {
            "enabled": False,
            "mode": "restricted",
            "revision": "default",
            "folders": [],
            "domains": [],
            "apps": [],
            "recipients": [],
            "repositories": [],
        }

    def paused(self, session):
        row = session.get(WorkspaceSetting, "actions-paused")
        return bool(row and row.value.get("paused"))

    def inherit_requested(self, session, crew, operations):
        """Snapshot user-approved defaults; never overwrite an explicit Crew decision."""
        for operation in operations:
            key = self.key(operation, crew.id)
            if session.get(WorkspaceSetting, key):
                continue
            default = self.read(session, operation)
            if not default["enabled"]:
                continue
            rule = Rule.model_validate({k: default[k] for k in Rule.model_fields if k in default})
            session.add(
                WorkspaceSetting(
                    key=key,
                    value={
                        **rule.model_dump(),
                        "revision": str(uuid4()),
                        "origin": "saved-default",
                    },
                )
            )
            if operation.split(".")[0] in LOCAL_SERVICES:
                grant = "action:" + operation
                if grant not in crew.permissions:
                    crew.permissions = [*crew.permissions, grant]

    def check(self, session, action):
        rule = self.read(session, action.operation, action.crew_id)
        if self.paused(session):
            raise ValueError("Actions are paused. Resume them in Actions.")
        if not rule["enabled"]:
            raise ValueError("This action is disabled. Enable it in Actions.")
        from mavo.resource_pool import ceiling_error

        limit = ceiling_error(session, operation=action.operation)
        if limit:
            raise ValueError(limit)
        if (action.policy_revision or "default") != rule["revision"]:
            raise ValueError("Action access changed. Create a new request.")
        args = action.arguments
        if action.operation == "terminal.run" and rule["mode"] == "restricted":
            path = Path(args["folder"]).resolve(strict=True)
            if not any(path.is_relative_to(Path(folder)) for folder in rule["folders"]):
                raise ValueError(
                    "The terminal folder is outside the approved scope. Run it in one of these "
                    "folders (or a folder inside one): " + "; ".join(rule["folders"])[:600]
                )
        if (
            action.operation in {"gmail.send", "gmail.draft"}
            and rule["mode"] == "restricted"
            and rule["recipients"]
            and args["to"].lower() not in rule["recipients"]
        ):
            raise ValueError("This recipient is outside the approved scope")
        if (
            action.operation == "project.run"
            and rule["mode"] == "restricted"
            and ({"python": "python.exe", "blender": "blender.exe"}[args["tool"]])
            not in rule["apps"]
        ):
            raise ValueError(f"{args['tool'].title()} is outside this action's allowed tools")
        if action.operation == "browser.search" and rule["mode"] == "restricted":
            from mavo.desktop_actions import SEARCH_HOST, host_allowed, search_url

            if not host_allowed(search_url(args["query"]), rule["domains"]):
                raise ValueError(f"Web search needs {SEARCH_HOST} in the allowed sites")
        if action.operation in {"browser.open", "browser.fetch"} and rule["mode"] == "restricted":
            from mavo.desktop_actions import host_allowed

            if not host_allowed(args["url"], rule["domains"]):
                raise ValueError("This site is outside the approved scope")
        if (
            action.operation.startswith("github.")
            and rule["mode"] == "restricted"
            and args["repository"] not in rule.get("repositories", [])
        ):
            raise ValueError("Repository is outside this action's allowed repositories")
        return rule

    def automatic(self, session, action):
        """May this action run now without anyone being asked? Running a script is the one action
        that waits: it needs the person's approval of these exact scripts, or a project they have
        marked trusted. Settings alone never allow it, even "without limits"."""
        rule = self.check(session, action)
        if not rule["enabled"]:
            return False
        if rule.get("ask") and action.approved_by != "user" and not browsing_ok(session, action):
            return False  # the person chose to be asked first for this one
        if action.approved_by != "user" and asks_first(session, action):
            return False
        if action.operation in ALWAYS_ASKS and action.approved_by != "user":
            return False  # deleting waits for the person's OK, whatever its rule says
        if action.approved_by not in {"user", "review"} and held_for_review(session, action):
            return False
        if action.operation in NEEDS_APPROVAL:
            return action.approved_by == "user" or project_trusted(
                session, action.arguments.get("project")
            )
        if action.operation == "terminal.run" and action.arguments.get("shell"):
            # Any command line runs on its own only when the safety reviewer allowed it; else
            # the person decides (terminal_safety).
            verdict = self.terminal_verdict(session, action.id)
            return action.approved_by == "user" or bool(verdict and verdict["verdict"] == "allow")
        return True

    def terminal_verdict(self, session, action_id):
        from mavo.terminal_safety import saved

        return saved(session, action_id)


ASK_FIRST = 3  # actions the person approves before an agent added without a test runs alone

BROWSING_OK_FOR = timedelta(hours=1)


def browsing_ok(session, action) -> bool:
    """ "Ask me first" on page steps means once per run, not once per click: an agent paging
    through a job portal asked for page 2, then 3, then 4, and never finished. The person's OK
    to one page step lets this agent's next page steps go ahead for the rest of that run (its
    run's start, or the last hour). Mail, files and anything else still ask every time."""
    # Typing into a form or attaching a file hands something of the person's to the site: those
    # keep asking each time.
    gives = action.operation in {"browser.fill", "browser.upload"}
    if gives or not action.operation.startswith("browser.") or not action.crew_id:
        return False
    crew = session.get(CrewInstance, action.crew_id)
    config = (crew.configuration_plan or {}) if crew else {}
    since = utcnow() - BROWSING_OK_FOR
    run_id = config.get("task_run_id") or config.get("held_for_review")
    if run_id:
        from mavo.database import TaskRun

        run = session.get(TaskRun, run_id)
        if run is not None and run.created_at:
            started = run.created_at
            started = started if started.tzinfo else started.replace(tzinfo=UTC)
            since = max(since, started)
    return bool(
        session.scalar(
            select(ActionRequest.id).where(
                ActionRequest.crew_id == action.crew_id,
                ActionRequest.operation.startswith("browser."),
                ActionRequest.approved_by == "user",
                ActionRequest.status == "completed",
                ActionRequest.created_at >= since,
                ActionRequest.id != action.id,
            )
        )
    )


def held_for_review(session, action) -> bool:
    """A change by an agent whose work a reviewer checks waits for that review: made at once, a
    closer's email went out before its reviewer could stop it (tasks.review releases it)."""
    looks = action.operation in LOOKS_ONLY or action.operation.startswith("helper.")
    if looks or not action.crew_id:
        return False
    crew = session.get(CrewInstance, action.crew_id)
    if crew and action.operation.startswith("browser."):
        # The automatically added Outcome Steward verifies evidence AFTER browsing.
        # Holding a filter click until that final report creates a dependency deadlock.
        # Explicit user-designed pre-action reviewers still hold browser changes.
        from mavo.crew_composition import is_steward
        from mavo.database import CrewAgent, TaskRun

        config = crew.configuration_plan or {}
        task = (
            session.get(TaskRun, config.get("held_for_review"))
            if config.get("held_for_review")
            else None
        )
        reviewers = (
            [
                s
                for s in (task.plan or {}).get("steps", [])
                if s.get("params", {}).get("review_target") == config.get("task_step_id")
            ]
            if task
            else []
        )
        members = [session.get(CrewAgent, s.get("agent_id")) for s in reviewers]
        if members and all(
            a and a.status == "active" and is_steward(a.definition) for a in members
        ):
            return False  # scopes, user approvals and setup previews are separate checks
    return bool(crew and (crew.configuration_plan or {}).get("held_for_review"))


# The words of a change, not what it changes: two versions of one reply differ in their body.
WORDING = frozenset(
    {
        "body",
        "description",
        "summary",
        "title",
        "text",
        "notes",
        "message",
        "content",
        "html",
        "label",
    }
)


def same_change(operation, a: dict, b: dict, other_operation=None) -> bool:
    """Two proposals that make one change twice: the same action on the same target (the same
    thread, the same address and subject, the same time), however differently worded. An agent
    proposed a booking and its reply, then again on its next turn, and its reviewer's pass made
    both: two events and two replies."""
    if other_operation is not None and other_operation != operation:
        return False

    def plain(value):
        return json.dumps(value, sort_keys=True, default=str).casefold().strip()

    shared = [k for k in a if k in b and k not in WORDING and a[k] not in (None, "", [], {})]
    return bool(shared) and all(plain(a[k]) == plain(b[k]) for k in shared)


def changes_things(crew, draft) -> bool:
    """Can this agent (or one of its members) change something: send, create, move, click?
    One that only reads and reports may skip its setup test with nothing more to it."""
    operations = {a.operation for a in draft.requested_actions}
    for agent in getattr(crew, "agents", None) or []:
        if agent.status == "active":
            operations |= set((agent.definition or {}).get("actions") or [])
    return any(op not in LOOKS_ONLY and not op.startswith("helper.") for op in operations)


# Changes that wait for the person's OK every time, whatever the rule: deleting files (to the
# Recycle Bin, but still the person's to decide).


def asks_first(session, action) -> bool:
    """An agent turned on without its setup test asks before each change it makes, until the
    person has approved ASK_FIRST of them: the test is where its mistakes were caught before
    they reached anyone (times nobody offered, a reply to the wrong address)."""
    if action.operation in ALWAYS_ASKS:
        return True  # its Approve answers it, like any held change
    looks = action.operation in LOOKS_ONLY or action.operation.startswith("helper.")
    if looks or not action.crew_id:
        return False
    from mavo.crew_notes import owner

    crew = session.get(CrewInstance, action.crew_id)
    if crew is None:
        return False
    parent = owner(session, crew)
    plan = parent.configuration_plan or {}
    trial = plan.get("ask_first")
    # Only when the person chose it: once a crew is set up and its actions allowed, it does not
    # stop to ask while it runs (a crew waited on approvals nobody knew how to give).
    if not trial or not plan.get("ask_first_choice"):
        return False
    workers = {parent.id, *[a.worker_id for a in parent.agents if a.worker_id]}
    approved = session.scalar(
        select(func.count(ActionRequest.id)).where(
            ActionRequest.crew_id.in_(workers),
            ActionRequest.approved_by == "user",
            ActionRequest.status == "completed",
            ActionRequest.created_at >= datetime.fromisoformat(trial["since"]),
        )
    )
    return (approved or 0) < int(trial.get("count", ASK_FIRST))


def needs_reason(crew) -> str:
    """Why an agent is waiting for the person, as one short line."""
    if crew.runtime_state == "needs_setup":
        return "Finish setting it up"
    text = (
        (crew.question if crew.runtime_state == "needs_input" else None)
        or crew.last_runtime_error
        or ""
    )
    line = next((part.strip() for part in text.splitlines() if part.strip()), "")
    if not line:
        return "Has a question" if crew.runtime_state == "needs_input" else "Stopped by a problem"
    return line if len(line) <= 90 else line[:87].rsplit(" ", 1)[0] + "…"


def put_back_driven(crew, next_run_at=None) -> None:
    """An agent paused for Let me drive, on again on its own schedule."""
    from datetime import datetime

    plan = dict(crew.configuration_plan or {})
    note = plan.pop("paused_for_drive", None) or {}
    if next_run_at is None and note.get("next_run_at"):
        next_run_at = datetime.fromisoformat(note["next_run_at"])
    plan["user_paused"] = False
    crew.configuration_plan = plan
    if crew.is_running:
        return
    crew.is_running = True
    crew.status = "active"
    crew.runtime_generation += 1
    crew.runtime_state = (
        "waiting_event" if crew.trigger_type.endswith(("_message", "_changed")) else "waiting"
    )
    crew.last_runtime_error = None
    crew.next_run_at = next_run_at or utcnow()


def resume_drives(session) -> int:
    """At start: agents left paused by a Let me drive that a restart cut short, on again."""
    resumed = 0
    for crew in session.scalars(select(CrewInstance)):
        if (crew.configuration_plan or {}).get("paused_for_drive") is not None:
            put_back_driven(crew)
            resumed += 1
    if resumed:
        session.commit()
    return resumed


DRIVING: dict = {}  # the one "Let me drive" in progress: crew id, its name, when it began
SHOWN: dict[str, list] = {}  # recorded steps shown back after Read, until Save or Don't save


def build_policy_api(engine, runtime):
    router = APIRouter()
    from mavo.desktop_actions import BrowserOpen

    @router.post("/crew/{crew_id}/browser-session")
    async def open_sign_in(crew_id: str, payload: BrowserOpen):
        from mavo.crew_workers import stop_crew
        from mavo.google_actions import ActionDraft, ActionPolicyError

        with engine.factory() as session:
            crew = session.get(CrewInstance, crew_id)
            if not crew:
                raise HTTPException(404, "Crew not found")
            if crew.configuration_plan.get("questions"):
                raise HTTPException(409, "Finish the setup questions first.")
            rule = engine.rules.read(session, "browser.open", crew.id)
            if not rule["enabled"] or "action:browser.open" not in crew.permissions:
                raise HTTPException(403, "Save browser.open access for this Crew first.")
            if engine.rules.paused(session):
                raise HTTPException(409, "Resume Actions before opening Mavo's browser.")
            if engine.desktop.browser_owner not in {None, crew_id}:
                raise HTTPException(409, "Another Crew is using Mavo's browser. Try again shortly.")
            try:
                engine.rules.check(
                    session,
                    SimpleNamespace(
                        operation="browser.open",
                        crew_id=crew_id,
                        arguments=payload.model_dump(),
                        policy_revision=rule["revision"],
                    ),
                )
            except ValueError as exc:
                raise HTTPException(403, str(exc)) from exc
            # Opening a sign-in window explicitly pauses automated work, not its permissions.
            stop_crew(session, crew)
            runtime.cancel(crew.id)
            session.commit()
            generation = crew.runtime_generation
            is_draft = crew.status == "draft"
        engine.desktop.hold_for_sign_in(crew_id, generation)
        try:
            action = engine.propose(
                ActionDraft(operation="browser.open", arguments=payload.model_dump()),
                crew_id,
                generation,
            )
            outcome = await engine.maybe_execute(action["id"])
            if outcome["status"] != "completed":
                raise HTTPException(
                    409, "The browser did not open. Check Activity for its outcome."
                )
            return {
                "opened": True,
                "paused": True,
                "url": payload.url,
                "message": "Sign in in Mavo's separate browser, then "
                + ("press Turn it on in its setup. " if is_draft else "Resume Crew. ")
                + "The sign-in window stays open for up to 15 minutes.",
            }
        except ActionPolicyError as exc:
            engine.desktop.interactive_owner = None
            raise HTTPException(409, str(exc)) from exc
        except Exception:
            engine.desktop.interactive_owner = None
            raise

    # Show me once (show_me.py): the person walks the site in this same window and marks the
    # lists to read; they become the agent's route.
    @router.post("/crew/{crew_id}/show-me")
    async def show_me_start(crew_id: str, payload: BrowserOpen):
        from mavo import show_me

        opened = await open_sign_in(crew_id, payload)  # same checks, same window
        show_me.start(crew_id, payload.url)
        return {**opened, "recording": True}

    @router.get("/crew/{crew_id}/show-me")
    async def show_me_state(crew_id: str):
        from mavo import show_me

        state = await show_me.look(crew_id, engine.desktop)
        if state is None:
            raise HTTPException(404, "Not showing Mavo anything right now.")
        return state

    @router.post("/crew/{crew_id}/show-me/mark")
    async def show_me_mark(crew_id: str):
        from mavo import show_me

        try:
            return await show_me.mark(crew_id, engine.desktop)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post("/crew/{crew_id}/show-me/unmark")
    def show_me_unmark(crew_id: str, payload: BrowserOpen):
        from mavo import show_me

        try:
            return show_me.unmark(crew_id, payload.url)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post("/crew/{crew_id}/show-me/done")
    async def show_me_done(crew_id: str):
        from mavo import show_me

        recording = show_me.RECORDINGS.get(crew_id)
        if recording is None:
            raise HTTPException(404, "Not showing Mavo anything right now.")
        await show_me.look(crew_id, engine.desktop)  # the last page shown counts as visited
        if not recording["marked"]:
            raise HTTPException(409, "Press “Read this list” on at least one page first.")
        with engine.factory() as session:
            crew = session.get(CrewInstance, crew_id)
            if not crew:
                raise HTTPException(404, "Crew not found")
            saved = show_me.save(session, crew, recording)
            session.commit()
        show_me.RECORDINGS.pop(crew_id, None)
        await close_shown(crew_id)
        return {"saved": True, **saved}

    @router.post("/crew/{crew_id}/show-me/cancel")
    async def show_me_cancel(crew_id: str):
        from mavo import show_me

        show_me.RECORDINGS.pop(crew_id, None)
        await close_shown(crew_id)
        return {"cancelled": True}

    # Let me drive: the person goes to the page themselves in Mavo's window (signing in on the
    # way), and presses Read on the bot that floats on their screen; that page, and only that
    # page, is handed to the agent. Mavo watches which page is in front, as Show me once does.
    @router.post("/crew/{crew_id}/drive")
    async def drive_start(crew_id: str, payload: BrowserOpen):
        with engine.factory() as session:
            crew = session.get(CrewInstance, crew_id)
            # Opening the window pauses the agent (open_sign_in); driving ends by putting it
            # back as it was. The Credit Monitor was left stopped, its 3-hourly check off.
            was = (
                {"running": True, "next_run_at": crew.next_run_at}
                if crew and crew.is_running
                else {"running": False}
            )
        opened = await open_sign_in(crew_id, payload)
        with engine.factory() as session:
            crew = session.get(CrewInstance, crew_id)
            name = crew.name if crew else "Agent"
            if crew and was.get("running"):
                # Kept on the agent too: a restart mid-drive forgot it and left the agent off.
                at = was.get("next_run_at")
                crew.configuration_plan = {
                    **(crew.configuration_plan or {}),
                    "paused_for_drive": {"next_run_at": at.isoformat() if at else None},
                }
                session.commit()
        DRIVING.clear()
        DRIVING.update(
            crew_id=crew_id, name=name, started=time.monotonic(), was=was, start=payload.url
        )
        return {**opened, "driving": True}

    def resume_after_driving(crew_id: str, was: dict | None) -> None:
        """Puts an agent that was on before Let me drive back on, on its own schedule."""
        with engine.factory() as session:
            crew = session.get(CrewInstance, crew_id)
            if crew is None:
                return
            if was and was.get("running"):
                put_back_driven(crew, was.get("next_run_at"))
            else:
                crew.configuration_plan = {
                    k: v for k, v in (crew.configuration_plan or {}).items()
                    if k != "paused_for_drive"
                }
            session.commit()

    @router.get("/browser/driving")
    async def drive_state():
        from mavo import show_me

        if not DRIVING:
            return {"driving": None}
        open_now = engine.desktop.user_window_open() or engine.desktop.context is not None
        if not open_now and time.monotonic() - DRIVING.get("started", 0) > 15:
            crew_id, was = DRIVING.get("crew_id"), DRIVING.get("was")
            from mavo import show_steps

            show_steps.stop_now(crew_id or "")
            DRIVING.clear()  # they closed the window themselves
            resume_after_driving(crew_id, was)
            return {"driving": None}
        pages = await show_me.showing(engine.desktop)
        public = {k: v for k, v in DRIVING.items() if k not in {"started", "was", "start"}}
        from mavo import show_steps

        recording = show_steps.state(DRIVING.get("crew_id", ""))
        return {
            "driving": {
                **public,
                "page": pages[0] if pages else None,
                "recording": bool(recording),
                "steps": recording["count"] if recording else 0,
                "recent": recording["recent"] if recording else [],
                "reads": recording["reads"] if recording else 0,
            }
        }

    # Let me do it first (show_steps.py): while driving, the person's clicks to the page are
    # recorded, shown back in plain words after Read, and saved as the agent's steps if they say so.
    class Record(BaseModel):
        model_config = ConfigDict(extra="forbid")
        on: bool

    @router.post("/crew/{crew_id}/drive/record")
    async def drive_record(crew_id: str, payload: Record):
        from mavo import show_steps

        if DRIVING.get("crew_id") != crew_id:
            raise HTTPException(404, "Not driving for this agent right now.")
        if not payload.on:
            show_steps.stop_now(crew_id)
            return {"recording": False, "steps": 0}
        try:
            return show_steps.start(crew_id, engine.desktop)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    # Read this page too: while recording, the page in front is marked to read on the way, in its
    # place among the clicks (click, read, click, read).
    @router.post("/crew/{crew_id}/drive/mark")
    async def drive_mark(crew_id: str):
        from mavo import show_me, show_steps

        if DRIVING.get("crew_id") != crew_id:
            raise HTTPException(404, "Not driving for this agent right now.")
        pages = await show_me.showing(engine.desktop)
        if not pages:
            raise HTTPException(409, "Open the page you want read in Mavo's window first.")
        try:
            return show_steps.mark(crew_id, pages[0])
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    class SaveSteps(BaseModel):
        model_config = ConfigDict(extra="forbid")
        save: bool

    @router.post("/crew/{crew_id}/drive/steps")
    def drive_steps(crew_id: str, payload: SaveSteps):
        """Saves (or drops) the steps shown back after Read. Saving is the person allowing the
        clicks, choices and typing they did themselves, on the sites they did them on."""
        from mavo import show_steps

        steps = SHOWN.pop(crew_id, None)
        if steps is None:
            raise HTTPException(404, "There are no recorded steps to save.")
        if not payload.save:
            return {"saved": False}
        from urllib.parse import urlsplit

        with engine.factory() as session:
            crew = session.get(CrewInstance, crew_id)
            if not crew:
                raise HTTPException(404, "Crew not found")
            hosts = sorted(
                {
                    urlsplit(str(s.get("url") or "")).hostname
                    for s in steps
                    if s.get("url")
                }
                - {None}
            )
            for operation in show_steps.needed_operations(steps):
                current = engine.rules.read(session, operation, crew.id)
                if current.get("enabled") and current.get("mode") == "unrestricted":
                    continue
                domains = sorted({*(current.get("domains") or []), *hosts}) if current.get(
                    "enabled"
                ) else hosts
                rule = Rule(enabled=True, mode="restricted", domains=domains, ask=False)
                key = engine.rules.key(operation, crew.id)
                data = {**rule.model_dump(), "revision": str(uuid4()), "origin": "shown-steps"}
                row = session.get(WorkspaceSetting, key)
                if row is None:
                    session.add(WorkspaceSetting(key=key, value=data))
                else:
                    row.value = data
                if "action:" + operation not in crew.permissions:
                    crew.permissions = [*crew.permissions, "action:" + operation]
            show_steps.give_browsers(session, crew, show_steps.needed_operations(steps))
            saved = show_steps.save(session, crew, steps)
            session.commit()
        return {"saved": True, "steps": [show_steps.plain(s) for s in saved["steps"]]}

    @router.get("/crew/{crew_id}/shown-steps")
    def shown_steps(crew_id: str):
        from mavo import show_steps

        with engine.factory() as session:
            crew = session.get(CrewInstance, crew_id)
            if not crew:
                raise HTTPException(404, "Crew not found")
            steps = show_steps.recall(session, crew)
        return {"steps": [show_steps.plain(s) for s in steps]}

    @router.delete("/crew/{crew_id}/shown-steps", status_code=204)
    def forget_steps(crew_id: str):
        from mavo import show_steps

        with engine.factory() as session:
            crew = session.get(CrewInstance, crew_id)
            if not crew:
                raise HTTPException(404, "Crew not found")
            show_steps.forget(session, crew)
            session.commit()

    @router.post("/crew/{crew_id}/drive/read")
    async def drive_read(crew_id: str):
        from mavo import show_me

        if DRIVING.get("crew_id") != crew_id:
            raise HTTPException(404, "Not driving for this agent right now.")
        pages = await show_me.showing(engine.desktop)
        if not pages:
            raise HTTPException(409, "Open the page you want read in Mavo's window first.")
        page = pages[0]
        from mavo import show_steps

        recording = await show_steps.finish(crew_id, engine.desktop)
        steps = (
            show_steps.route(recording, DRIVING.get("start") or page["url"], page)
            if recording
            else []
        )
        await close_shown(crew_id)  # closing keeps the sign-in for the agent's own browser
        was = DRIVING.get("was")
        DRIVING.clear()
        resume_after_driving(crew_id, was)
        if len(steps) > 2 or any(s.get("do") == "skipped" for s in steps):
            SHOWN[crew_id] = steps  # waits for Save or Don't save
            return {
                "page": page,
                "steps": [show_steps.plain(s) for s in steps],
                "needs": show_steps.needed_operations(steps),
            }
        return {"page": page, "steps": []}

    @router.post("/crew/{crew_id}/drive/cancel")
    async def drive_cancel(crew_id: str):
        if DRIVING.get("crew_id") == crew_id:
            from mavo import show_steps

            show_steps.stop_now(crew_id)
            was = DRIVING.get("was")
            DRIVING.clear()
            await close_shown(crew_id)
            resume_after_driving(crew_id, was)
        return {"cancelled": True}

    async def close_shown(crew_id: str) -> None:
        """Close the window it was shown in: the agent's own browser (closed as an action of
        that agent), or the plain sign-in window."""
        from mavo.google_actions import ActionDraft

        desktop = engine.desktop
        if desktop.context is not None and desktop.browser_owner == crew_id:
            with engine.factory() as session:
                crew = session.get(CrewInstance, crew_id)
                generation = crew.runtime_generation if crew else None
            try:
                action = engine.propose(
                    ActionDraft(operation="browser.close", arguments={}), crew_id, generation
                )
                await engine.maybe_execute(action["id"])
            except Exception:  # noqa: BLE001 - the person can close the window themselves
                pass
        elif desktop.user_window_open():
            await desktop.close_user_window()
        desktop.interactive_owner = None

    @router.get("/crew/{crew_id}/browser/live")
    async def browser_live(crew_id: str, since: int = 0):
        """Watch this Crew work in Mavo's browser: the latest picture of its page (only when
        newer than `since`), the address, and what it is doing. Nothing while another Crew, or
        nobody, has the browser."""
        with engine.factory() as session:
            crew = session.get(CrewInstance, crew_id)
            if crew is None:
                raise HTTPException(404, "Crew not found")
            owners = {crew.id} | {a.worker_id for a in crew.agents if a.worker_id}
        desktop = engine.desktop
        if desktop.context is None or desktop.browser_owner not in owners:
            return {"open": False}
        return await desktop.live.look(max(0, since))

    @router.get("/browser")
    def browser_state():
        desktop = engine.desktop
        is_open = desktop.user_window_open()
        return {
            "engine": desktop.engine_options()["label"],
            "open": is_open,
            "busy": desktop.context is not None,
            "seconds_left": max(0, int(desktop.interactive_until - time.monotonic()))
            if is_open
            else 0,
        }

    @router.get("/browser/saved")
    async def browser_saved(host: str):
        """Does Mavo's browser hold a saved login for this site? A look at its cookie store (or,
        while a Crew has the browser open, a question to it): no page opens, so it answers at once.
        "saved" is null when it cannot be told right now."""
        import re

        host = host.strip().lower()
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?", host):
            raise HTTPException(422, "That is not a site address.")
        return {"host": host, "saved": await engine.desktop.saved_login(host)}

    @router.post("/browser/sign-in")
    async def browser_sign_in(payload: BrowserOpen):
        """Open Mavo's browser as a normal window for the person to sign in, including with
        Google. Crew reuse the session afterwards, only on the sites each one allows."""
        with engine.factory() as session:
            if engine.rules.paused(session):
                raise HTTPException(409, "Resume Actions before opening Mavo's browser.")
        try:
            engine.desktop.open_user_window(payload.url)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"opened": True, "engine": engine.desktop.engine_options()["label"]}

    @router.post("/browser/close")
    async def browser_close():
        await engine.desktop.close_user_window()
        return {"open": engine.desktop.user_window_open()}

    @router.get("/crew/{crew_id}/browser-session")
    def sign_in_status(crew_id: str):
        with engine.factory() as session:
            crew = session.get(CrewInstance, crew_id)
            if not crew:
                raise HTTPException(404, "Crew not found")
            desktop = engine.desktop
            return {
                "open": desktop.browser_owner == crew_id
                and desktop.page is not None
                and not desktop.page.is_closed(),
                "signing_in": desktop.sign_in_held(crew),
            }

    @router.get("/action-policies/{operation}/crew")
    def assignments(operation: str):
        if operation not in CATALOG:
            raise HTTPException(404, "Unknown action")
        from sqlalchemy import select

        with engine.factory() as session:
            result = []
            for crew in session.scalars(
                select(CrewInstance)
                .where(CrewInstance.hidden.is_(False))
                .order_by(CrewInstance.name)
            ).all():
                if crew.status == "draft" and crew.configuration_plan.get("questions"):
                    continue
                grant = action_grant(operation)
                result.append(
                    {
                        "id": crew.id,
                        "name": crew.name,
                        "status": crew.status,
                        "responsibilities": crew.responsibilities,
                        "authorized": grant in crew.permissions,
                        "rule": engine.rules.read(session, operation, crew.id),
                    }
                )
            return result

    def available(operation):
        if provider_for(operation) == "local":
            return True
        if getattr(engine, "connectors", None):
            return engine.connectors.capability_available(operation)
        return action_grant(operation)[7:] in engine.auth.status().get("capabilities", [])

    @router.get("/action-policies")
    def listing(crew_id: str | None = None, include_unavailable: bool = False):
        with engine.factory() as session:
            crew = session.get(CrewInstance, crew_id) if crew_id else None
            if crew_id and not crew:
                raise HTTPException(404, "Crew not found")

            def authorized(operation):
                grant = action_grant(operation)
                return not crew or grant in crew.permissions

            def confirmation(operation):
                if operation in ALWAYS_ASKS or operation in NEEDS_APPROVAL:
                    return "mandatory"
                if crew and asks_first(
                    session, SimpleNamespace(operation=operation, crew_id=crew.id)
                ):
                    return "first_runs"
                return (
                    "every_time"
                    if engine.rules.read(session, operation, crew_id).get("ask")
                    else "automatic"
                )

            return {
                "paused": engine.rules.paused(session),
                "actions": [
                    {
                        "operation": op,
                        "group": group,
                        "label": label,
                        # What it is, in one sentence, and what its group is for.
                        "description": describe(op),
                        "group_help": group_help(group),
                        "requires_review": risk,
                        "read_only": op in LOOKS_ONLY,
                        "confirmation": confirmation(op),
                        "authorized": authorized(op),
                        "available": available(op),
                        "provider": provider_for(op),
                        "rule": engine.rules.read(session, op, crew_id),
                        "arguments_schema": engine.models[op].model_json_schema(),
                    }
                    for op, (group, label, risk) in CATALOG.items()
                    # Remind you is Mavo's own, always there: not a switch in Actions.
                    if op not in BUILT_IN and (include_unavailable or available(op))
                ],
            }

    def widens(before: dict, after: dict) -> bool:
        """The new rule allows at least all the old one did (asking first never narrows: the
        action still happens, once the person says yes)."""
        if not after.get("enabled"):
            return not before.get("enabled")
        if not before.get("enabled") or after.get("mode") == "unrestricted":
            return True
        if before.get("mode") == "unrestricted":
            return False
        return all(
            set(before.get(k) or []) <= set(after.get(k) or [])
            for k in ("folders", "domains", "apps", "recipients", "repositories")
        )

    def write_rule(session, change, crew):
        key = engine.rules.key(change.operation, change.crew_id)
        data = {**change.rule.model_dump(), "revision": str(uuid4())}
        row = session.get(WorkspaceSetting, key)
        if row:
            row.value = data
        else:
            session.add(WorkspaceSetting(key=key, value=data))
        if crew and change.operation.split(".")[0] in LOCAL_SERVICES:
            grant = "action:" + change.operation
            crew.permissions = [p for p in crew.permissions if p != grant] + (
                [grant] if data["enabled"] else []
            )
        return data

    def restart_crew(crew, widened=False, label=None):
        """New access means new work: what the Crew was doing under the old settings is stopped.

        Widened (an action turned on, or allowed more): nothing it did is now wrong, so it keeps
        working, and one that a narrower rule had stopped starts again by itself. Narrowed: it
        stops, as before, and says why: it once went quiet with "Needs access" and nothing else,
        and its owner thought it was broken."""
        from sqlalchemy.orm import object_session

        from mavo.crew_workers import begin_running, stop_crew, tell

        session = object_session(crew)
        plan = crew.configuration_plan or {}
        if widened:
            runtime.planner.reconcile(session, crew)
            plan = crew.configuration_plan or {}
            paused = plan.get("paused_by_rule") or {}
            ready = plan.get("phase") in (None, "ready")
            if paused.get("was_running") and not crew.is_running and ready:
                begin_running(session, crew)
                tell(session, crew, f"{crew.name} is running again: {label or 'the action'} is "
                     "allowed again.", f"resumed:{crew.id}:{crew.runtime_generation}")
            return
        was_running = crew.is_running
        if crew.configuration_plan.get("composition"):
            from sqlalchemy import select
            from sqlalchemy.orm import object_session

            from mavo.database import CrewRun, TaskRun

            session = object_session(crew)
            blocked = session.scalar(
                select(TaskRun.id).where(
                    TaskRun.crew_id == crew.id,
                    TaskRun.status == "needs_you",
                )
            )
            workers = {crew.id, *[a.worker_id for a in crew.agents if a.worker_id]}
            active = session.scalar(
                select(CrewRun.id).where(
                    CrewRun.crew_id.in_(workers),
                    CrewRun.status == "running",
                )
            )
            if blocked and not active:
                # A missing-capability grant reuses the same task and completed checkpoints.
                # Do not change its generation or start a second scheduled cycle.
                crew.runtime_state, crew.next_run_at = "needs_input", None
                return
            # Revocation/narrowing during work fences every member immediately. A new policy
            # must not silently replay earlier successful writes; it starts again only when
            # the access is given back (above) or the person presses Start.
            stop_crew(session, crew)
            runtime.cancel(crew.id)
            if was_running and label:
                crew.configuration_plan = {**crew.configuration_plan, "paused_by_rule": {
                    "label": label, "was_running": True, "at": utcnow().isoformat()}}
                tell(session, crew, f"{crew.name} stopped: you changed '{label}' in Action "
                     "rules. It starts again by itself if you allow it again, or press Start.",
                     f"paused:{crew.id}:{crew.runtime_generation}")
            return
        crew.runtime_generation += 1
        runtime.cancel(crew.id)
        crew.runtime_state = "waiting" if crew.is_running else "stopped"
        crew.next_run_at = utcnow() if crew.is_running else None

    def owner_of(session, crew_id):
        crew = session.get(CrewInstance, crew_id) if crew_id else None
        if crew_id and not crew:
            raise HTTPException(404, "Crew not found")
        if crew and crew.status == "draft" and crew.configuration_plan.get("questions"):
            raise HTTPException(409, "Answer the setup questions before configuring access.")
        return crew

    @router.put("/action-policies")
    def save(change: RuleChange):
        with engine.factory() as session:
            crew = owner_of(session, change.crew_id)
            before = engine.rules.read(session, change.operation, change.crew_id)
            data = write_rule(session, change, crew)
            if crew:
                label = CATALOG.get(change.operation, (None, change.operation, None))[1]
                restart_crew(crew, widened=widens(before, data), label=label)
            session.commit()
            return data

    @router.put("/action-policies/bulk")
    def set_all(change: BulkRule):
        """Set every available action to one level at once: off, with limits, or without limits.
        An action that cannot be allowed with limits yet (no site, folder or app list chosen) is
        left as it was and reported, never half-set."""
        if change.mode == "unrestricted" and not change.confirm:
            raise HTTPException(409, "Confirm to allow every action without limits.")
        with engine.factory() as session:
            crew = owner_of(session, change.crew_id)
            changed, skipped = [], []
            for operation, (_, label, _risk) in CATALOG.items():
                if operation in BUILT_IN or not available(operation):
                    continue
                existing = engine.rules.read(session, operation, change.crew_id)
                fields = {k: existing[k] for k in Rule.model_fields if k in existing}
                if change.mode == "off":
                    if not existing["enabled"]:
                        continue
                    fields["enabled"] = False
                elif change.mode == "limited":
                    if existing["enabled"] and existing["mode"] == "restricted":
                        continue
                    fields.update(enabled=True, mode="restricted")
                    if operation == "project.run" and not fields["apps"]:
                        fields["apps"] = sorted(RUN_TOOLS)
                else:
                    if existing["enabled"] and existing["mode"] == "unrestricted":
                        continue
                    fields = {
                        **{
                            k: []
                            for k in ("folders", "domains", "apps", "recipients", "repositories")
                        },
                        "enabled": True,
                        "mode": "unrestricted",
                    }
                try:
                    rule_change = RuleChange(
                        operation=operation, crew_id=change.crew_id, rule=Rule(**fields)
                    )
                except ValidationError as exc:
                    reason = exc.errors()[0]["msg"].removeprefix("Value error, ")
                    skipped.append({"operation": operation, "label": label, "reason": reason})
                    continue
                write_rule(session, rule_change, crew)
                changed.append({"operation": operation, "label": label})
            if crew and changed:
                restart_crew(crew)
            session.commit()
            return {"changed": changed, "skipped": skipped}

    @router.post("/actions/pause")
    async def pause():
        with engine.factory() as session:
            row = session.get(WorkspaceSetting, "actions-paused")
            if row:
                row.value = {"paused": True}
            else:
                session.add(WorkspaceSetting(key="actions-paused", value={"paused": True}))
            from sqlalchemy import select, update

            from mavo.crew_workers import stop_crew

            for crew in session.scalars(
                select(CrewInstance).where(CrewInstance.is_running.is_(True))
            ):
                stop_crew(session, crew)
                runtime.cancel(crew.id)
            session.execute(
                update(ActionRequest)
                .where(ActionRequest.status == "pending")
                .values(status="rejected", error="Paused by the user.")
            )
            session.commit()
        await engine.desktop.close()
        return {"paused": True}

    @router.post("/actions/resume")
    def resume():
        with engine.factory() as session:
            row = session.get(WorkspaceSetting, "actions-paused")
            if row:
                row.value = {"paused": False}
                session.commit()
        return {"paused": False}

    @router.get("/desktop-status")
    def status():
        from sqlalchemy import func, select

        with engine.factory() as session:
            # Only the person's own agents. Mavo's hidden ones (the one that carries one-time
            # tasks' alerts sits in needs_input on purpose so it never runs, and short-lived
            # helpers) are not something they can see or answer, so they are never counted.
            yours = CrewInstance.hidden.is_(False)
            waiting = session.scalars(
                select(CrewInstance)
                .where(
                    yours, CrewInstance.runtime_state.in_(["needs_setup", "needs_input", "error"])
                )
                .order_by(CrewInstance.name)
            ).all()
            return {
                "paused": engine.rules.paused(session),
                "running": session.scalar(
                    select(func.count())
                    .select_from(CrewInstance)
                    .where(yours, CrewInstance.is_running.is_(True))
                ),
                "pending": len(waiting),
                # Working right now (not just switched on): the desktop icon shows it moving.
                "working": session.scalars(
                    select(CrewInstance.name)
                    .where(
                        yours,
                        CrewInstance.is_running.is_(True),
                        CrewInstance.runtime_state == "working",
                    )
                    .order_by(CrewInstance.name)
                ).all()[:5],
                # Which agents, and in a few words why, so "needs you" can say what to do.
                "needs": [
                    {"id": crew.id, "name": crew.name, "reason": needs_reason(crew)}
                    for crew in waiting[:5]
                ],
            }

    return router
