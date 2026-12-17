from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import re
import secrets
from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Literal
from urllib.parse import quote

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    model_validator,
)
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from mavo.action_inputs import MAIL_LABELS
from mavo.action_inputs import Arguments as Arguments
from mavo.action_inputs import EventCreate as EventCreate
from mavo.action_inputs import EventUpdate as EventUpdate
from mavo.action_inputs import ExistingItem as ExistingItem
from mavo.action_inputs import MailId as MailId
from mavo.action_inputs import RemindUser as RemindUser
from mavo.action_inputs import SendMail as SendMail
from mavo.action_inputs import TaskCreate as TaskCreate
from mavo.action_inputs import TaskUpdate as TaskUpdate
from mavo.action_registry import ACTION_SPECS, argument_models, get_action, validate_arguments
from mavo.action_results import receipt_for, validate_result
from mavo.action_rules import LOCAL_SERVICES, TRUST_PREFIX, project_trusted
from mavo.automation_spec import AutomationSave
from mavo.connectors.catalog import action_grant, provider_for
from mavo.connectors.hub import ConnectorRejected
from mavo.database import ActionRequest, CrewInstance, GoogleAccount, WorkspaceSetting, utcnow
from mavo.google_auth import GoogleConnectionError
from mavo.projects import MARKER, NEEDS_APPROVAL, slug_of

Operation = Literal[tuple(ACTION_SPECS)]
MODELS = argument_models()  # Compatibility view; the registry owns the supported names.


def gone(response) -> bool:
    """Whether Google still answers for an item it has deleted: Calendar keeps a deleted event
    readable as "cancelled", Tasks keeps a deleted task as "deleted": true. Only a 404 counted,
    so every delete that worked was reported "Outcome uncertain"."""
    if response.status_code != 200:
        return False
    try:
        item = response.json()
    except ValueError:
        return False
    return isinstance(item, dict) and (item.get("status") == "cancelled" or item.get("deleted") is True)


def required_capability(operation):
    spec = get_action(operation)
    return spec.grant if spec.provider == "local" else spec.grant.split(":", 1)[1]


class ActionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Operation
    arguments: dict = Field(default_factory=dict)
    # What the person sees while it runs, in plain words ("Opening the credits page").
    run_text: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def validate_arguments(self, info: ValidationInfo):
        allowed = (info.context or {}).get("allowed")
        if allowed is not None and self.operation not in allowed:
            # Refused by permission, never run: its details are not worth failing the reply over.
            return self
        # The context carries files a reply gave beside its JSON (see ProjectWrite).
        self.arguments = validate_arguments(self.operation, self.arguments, context=info.context)
        return self


class ActionPolicyError(RuntimeError):
    def __init__(self, message, *, missing=None):
        super().__init__(message)
        self.missing = missing


class ActionRejected(ActionPolicyError):
    pass


MAIL_LIMIT = 25 * 1024 * 1024  # Gmail's limit for one message's attachments
ASSISTANT_NOTE = "This conversation is managed by {}'s personal assistant."


def person_name(session) -> str | None:
    """The name the person gave in setup ("My name is …"), if any."""
    from mavo.shared_memory import facts

    for fact in reversed(facts(session)):
        text = str(fact.get("text") or "")
        if text.lower().startswith("my name is "):
            return text[11:].strip().rstrip(".") or None
    return None


def with_assistant_note(body: str, name: str | None) -> str:
    """An agent's email says it was written by the person's assistant, so whoever reads it
    knows they are not talking to the person directly (safety). Once, at the end."""
    note = ASSISTANT_NOTE.format(name or "the sender")
    if note in body:
        return body
    return body.rstrip() + "\n\n—\n" + note


def in_workplace(workplace, name: str):
    """A file or folder inside the person's workplace, by its path there (or a full path that
    is inside it); None for anything outside it, however it is written (.., links)."""
    from pathlib import Path

    if workplace is None:
        return None
    root = Path(workplace).resolve()
    given = Path(name.replace("\\", "/"))
    try:
        path = (given if given.is_absolute() else root / given).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    return path if path != root and path.is_relative_to(root) else None


def zipped(folder) -> bytes:
    """A folder as a zip, its own files only: links that lead elsewhere are left out, and it
    stops at Gmail's limit rather than reading a huge folder whole."""
    import io
    import zipfile

    out, read = io.BytesIO(), 0
    root = folder.resolve()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
                continue
            read += path.stat().st_size
            if read > 8 * MAIL_LIMIT:
                raise ActionRejected(
                    f'The folder "{folder.name}" is too big to send by email. Nothing was sent.'
                )
            archive.write(path, path.relative_to(folder).as_posix())
    return out.getvalue()


def attach_saved_files(message, names: list[str], workplace=None) -> None:
    """The files named, added to the email: the person's saved files (Knowledge) by name, or a
    file or folder in their workplace by its path there; a folder goes as one zip. Anything
    else, or more than Gmail allows, refuses the send: nothing is sent with a file missing."""
    if not names:
        return
    import mimetypes

    import mavo.knowledge_files as knowledge_files

    folder = knowledge_files.ACTIVE
    total = 0
    for name in names:
        found = knowledge_files.find(folder, name) if folder else None
        if found is not None:
            item, path = found
            filename, data = item["name"], path.read_bytes()
        elif (place := in_workplace(workplace, name)) is not None:
            # A file in the workplace goes as it is; a folder goes as one zip.
            if place.is_dir():
                filename, data = place.name + ".zip", zipped(place)
            else:
                filename, data = place.name, place.read_bytes()
        else:
            raise ActionRejected(
                f'"{name}" is not one of your saved files. Add it in Knowledge, Files, then '
                "ask again."
            )
        total += len(data)
        if total > MAIL_LIMIT:
            raise ActionRejected("The attachments are over Gmail's 25 MB limit. Nothing was sent.")
        kind, _ = mimetypes.guess_type(filename)
        main, sub = (kind or "application/octet-stream").split("/", 1)
        message.add_attachment(data, maintype=main, subtype=sub, filename=filename)


class ActionSlip(ActionPolicyError):
    """The agent asked for something that cannot work as written (a script that is not in the
    project, say). Not the person's to fix: it is told plainly and tries again."""


def slip_words(exc: Exception) -> str:
    """What was wrong with an action's details, short: each field and why (never its value)."""
    errors = getattr(exc, "errors", None)
    if callable(errors):
        try:
            said = [
                f"{'.'.join(str(p) for p in e.get('loc', ())) or 'details'}: {e.get('msg', '')}"
                for e in errors(include_input=False, include_url=False)[:4]
            ]
            return "; ".join(said)[:300]
        except Exception:  # noqa: BLE001 - said plainly below
            pass
    return str(exc).splitlines()[0][:300]


def view(action):
    result = {
        key: getattr(action, key)
        for key in (
            "id",
            "crew_id",
            "crew_name",
            "source",
            "operation",
            "arguments",
            "status",
            "result",
            "error",
            "created_at",
            "finished_at",
            "target_summary",
            "approved_by",
        )
    }
    result["receipt"] = receipt_for(action)
    return result


# Things that are made once: a second "make it" by the same agent is the same thing, not another.
# A small model made the same Notion database five times in one step, each try a little
# different, so the exact-repeat check never matched.
MADE_ONCE = {"notion.create_database": "title"}


def made_before(session, crew_id, draft):
    """The finished request by this agent that already made what this draft would make (the
    same Notion database title), or None."""
    field = MADE_ONCE.get(draft.operation)
    name = str(draft.arguments.get(field) or "").strip().casefold() if field else ""
    if not crew_id or not name:
        return None
    rows = session.scalars(
        select(ActionRequest).where(
            ActionRequest.crew_id == crew_id,
            ActionRequest.operation == draft.operation,
            ActionRequest.status == "completed",
        )
    )
    return next(
        (
            row
            for row in rows
            if str((row.arguments or {}).get(field) or "").strip().casefold() == name
        ),
        None,
    )


class GoogleActions:
    first_run_preview_protocol = 2

    def __init__(self, pool):
        self.pool, self.auth, self.factory = pool, pool.auth, pool.factory
        self.models = MODELS
        self.rules = self.desktop = None
        self.helper = None  # set by the worker runtime: asks a one-time helper agent
        self.automations = None  # saved script runs (see automations.py)
        self.background = set()

    def available(self, session, crew_id=None):
        crew = session.get(CrewInstance, crew_id) if crew_id else None
        from mavo.crew_composition import execution_agent

        agent = execution_agent(session, crew_id) if crew_id else None
        result = {}
        if self.rules.paused(session):
            return result
        for operation, model in MODELS.items():
            if agent and agent.definition and not listed(operation, agent.definition):
                continue
            local = operation.split(".")[0] in LOCAL_SERVICES
            grant = action_grant(operation)
            if not local:
                if getattr(self, "connectors", None):
                    if not self.connectors.capability_available(operation):
                        continue
                elif grant[7:] not in self.auth.status().get("capabilities", []):
                    continue
            rule = self.rules.read(session, operation, crew_id)
            if rule["enabled"] and (not crew or grant in crew.permissions):
                result[operation] = {"arguments": model.model_json_schema(), "scope": rule}
        return result

    def check_actor(self, session, action):
        if action.crew_id:
            from mavo.crew_composition import validate_worker

            worker = session.get(CrewInstance, action.crew_id)
            if worker:
                try:
                    validate_worker(session, worker)
                    from mavo.crew_composition import execution_agent

                    agent = execution_agent(session, worker.id)
                    if (
                        agent
                        and agent.definition
                        and not listed(action.operation, agent.definition)
                    ):
                        raise ValueError("This action is outside the agent's restricted operations")
                    if agent and action.operation == "helper.ask":
                        parent = session.get(CrewInstance, agent.crew_id)
                        limits = (
                            (parent.configuration_plan or {})
                            .get("composition", {})
                            .get("limits", {})
                        )
                        if limits.get("delegation_depth", 0) < 1:
                            raise ValueError(
                                "This Crew's delegation limit does not allow temporary helpers"
                            )
                except ValueError as exc:
                    raise ActionPolicyError(str(exc)) from exc
        if action.operation not in MODELS:
            raise ActionPolicyError("This action is no longer supported.")
        local = action.operation.split(".")[0] in LOCAL_SERVICES
        if not local:
            provider = provider_for(action.operation)
            subject = (
                self.connectors.subject(provider)
                if getattr(self, "connectors", None)
                else (
                    session.get(GoogleAccount, "google").subject
                    if session.get(GoogleAccount, "google")
                    else None
                )
            )
            if not subject or subject != action.account_subject:
                raise ActionPolicyError("The connected account changed. Create a new action.")
            if (
                provider != "google"
                and action.status in {None, "pending", "executing"}
                and not self.connectors.capability_available(action.operation)
            ):
                raise ActionPolicyError("The connected account no longer grants this action.")
            if provider == "github" and action.arguments.get(
                "repository"
            ) not in self.connectors.account("github").get("repositories", []):
                raise ActionPolicyError(
                    "Repository is outside the connection's selected repositories"
                )
        if self.rules:
            rule = self.rules.read(session, action.operation, action.crew_id)
            crew = session.get(CrewInstance, action.crew_id) if action.crew_id else None
            if crew and (
                not rule["enabled"] or action_grant(action.operation) not in crew.permissions
            ):
                from mavo.orchestration import MissingCapability

                # In plain words: the person sees this line ("browser.open is disabled" was shown).
                raise ActionPolicyError(
                    f'"{get_action(action.operation).label}" is disabled for '
                    + ("this task" if crew.hidden else "this Crew"),
                    missing=MissingCapability(
                        capability=action_grant(action.operation),
                        operation=action.operation,
                        setup="actions",
                        risk="sensitive",
                        explanation="Review this Crew's exact action scope for " + action.operation,
                    ),
                )
            try:
                self.rules.check(session, action)
            except (ValueError, OSError) as exc:
                raise ActionPolicyError(str(exc)) from exc
        if action.source == "crew":
            crew = session.get(CrewInstance, action.crew_id) if action.crew_id else None
            cap = action_grant(action.operation)
            if (
                not crew
                or crew.runtime_generation != action.generation
                or cap not in crew.permissions
            ):
                raise ActionPolicyError(
                    "This Crew changed or its permission was revoked. Review it again."
                )

    def propose(self, draft: ActionDraft, crew_id=None, generation=None, event_key=""):
        try:
            validate_arguments(draft.operation, draft.arguments)
        except ValueError as wrong:
            # The agent's slip, not the person's to fix: it is told what was wrong and tries
            # again. A researcher's malformed page read stopped a whole GATE task as "needs you".
            raise ActionSlip(
                f"The details of {draft.operation} do not fit it: {slip_words(wrong)}"
            ) from None
        with self.factory() as session:
            account = session.get(GoogleAccount, "google")
            local = draft.operation.split(".")[0] in LOCAL_SERVICES
            provider = provider_for(draft.operation)
            subject = (
                (
                    self.connectors.subject(provider)
                    if getattr(self, "connectors", None)
                    else account.subject
                    if account
                    else None
                )
                if not local
                else "local"
            )
            if not subject:
                raise ActionPolicyError(f"Connect {provider.title()} first")
            crew = session.get(CrewInstance, crew_id) if crew_id else None
            if crew_id and (not crew or crew.runtime_generation != generation):
                raise ActionPolicyError("Crew configuration changed")
            fingerprint = hashlib.sha256(
                json.dumps(
                    [
                        crew_id or secrets.token_hex(16),
                        generation,
                        event_key,
                        draft.operation,
                        draft.arguments,
                    ],
                    sort_keys=True,
                ).encode()
            ).hexdigest()
            existing = session.scalar(
                select(ActionRequest).where(ActionRequest.fingerprint == fingerprint)
            )
            if existing:
                return view(existing)
            made = made_before(session, crew_id, draft)
            if made is not None:
                return view(made)
            binding = None
            if draft.operation in NEEDS_APPROVAL and self.desktop and self.rules:
                from mavo.verification_preview import verification_parent

                testing = verification_parent(session, crew_id)
                # What a person approves is exactly these scripts: remember their hash now.
                if not testing:
                    try:
                        binding = self.desktop.projects.binding(
                            draft.arguments, self.rule_for(session, draft.operation, crew_id)
                        )
                    except ValueError as exc:
                        raise ActionSlip(str(exc)) from None
            row = ActionRequest(
                crew_id=crew_id,
                source="crew" if crew_id else "user",
                crew_name=crew.name if crew else None,
                generation=generation,
                account_subject=subject,
                operation=draft.operation,
                arguments=draft.arguments,
                fingerprint=fingerprint,
                policy_revision=self.rules.read(session, draft.operation, crew_id)["revision"]
                if self.rules
                else None,
            )
            target_id = draft.arguments.get("item_id") or draft.arguments.get("message_id")
            service = draft.operation.split(".")[0]
            target = next(
                (
                    item
                    for item in (
                        account.cursors.get(service, {}).get("snapshot", []) if account else []
                    )
                    if item.get("id") == target_id
                ),
                {},
            )
            row.target_summary = str(
                draft.arguments.get("summary")
                or draft.arguments.get("title")
                or draft.arguments.get("subject")
                or draft.arguments.get("url")
                or draft.arguments.get("command")
                or (
                    f"{draft.arguments['tool'].title()}: "
                    f"{draft.arguments.get('script') or draft.arguments.get('file')} "
                    f"in {draft.arguments['project']}"
                    if draft.operation == "project.run"
                    else None
                )
                or draft.arguments.get("path")
                or draft.arguments.get("name")
                or target.get("summary")
                or target.get("title")
                or target.get("subject")
                or target_id
                or ""
            )[:500]
            if draft.arguments.get("attachments"):
                files = ", ".join(draft.arguments["attachments"])
                row.target_summary = f"{row.target_summary} · attached: {files}"[:500]
            self.check_actor(session, row)
            session.add(row)
            try:
                if draft.operation.startswith("browser.") and draft.arguments.get("ref"):
                    name = getattr(self.desktop, "snapshot_targets", {}).get(draft.arguments["ref"])
                    if name:
                        # What it does, where: a bare "2" (a page number) told the person nothing.
                        from urllib.parse import urlsplit

                        from mavo.action_rules import CATALOG

                        verb = CATALOG.get(draft.operation, ("", ""))[1].split(" ")[0] or "Use"
                        site = urlsplit(getattr(self.desktop, "snapshot_url", "") or "").hostname
                        row.target_summary = (
                            f'{verb} "{str(name)[:300]}"' + (f" ({site})" if site else "")
                        )[:500]
                from mavo.action_registry import READ_ACTIONS

                if (
                    draft.operation.startswith("browser.")
                    and draft.operation not in READ_ACTIONS
                    and getattr(self.desktop, "snapshot_token", None)
                ):
                    session.flush()
                    session.add(
                        WorkspaceSetting(
                            key=f"browser-context:{row.id}",
                            value={
                                "token": self.desktop.snapshot_token,
                                "url": self.desktop.snapshot_url,
                                "owner": self.desktop.browser_owner,
                            },
                        )
                    )
                session.commit()
            except IntegrityError:
                # Two deliveries of one assignment may race between lookup and insert.
                # The database's unique fingerprint is authoritative, not the lookup.
                session.rollback()
                existing = session.scalar(
                    select(ActionRequest).where(ActionRequest.fingerprint == fingerprint)
                )
                if existing is None:
                    raise
                return view(existing)
            if binding:
                session.add(WorkspaceSetting(key=f"run:{row.id}", value={"sha256": binding}))
                session.commit()
            return view(row)

    def rule_for(self, session, operation, crew_id=None):
        """The saved access for an action. Where projects are kept is one setting, saved on
        "Create a project folder": the other project actions follow it, so a project made
        in one place is never looked for in another."""
        rule = self.rules.read(session, operation, crew_id)
        if operation.startswith("project."):
            home = self.rules.read(session, "project.create", crew_id)
            rule = {**rule, "folders": home.get("folders", [])}
        return rule

    def start(self, coroutine):
        """Run something after the request that started it has been answered."""
        task = asyncio.ensure_future(coroutine)
        self.background.add(task)
        task.add_done_callback(self.background.discard)

    async def run_approved(self, action_id):
        """Carry out a script run the person has approved, then let its Crew see what happened."""
        try:
            await self.execute(action_id)
        except (ActionPolicyError, GoogleConnectionError) as exc:
            with self.factory() as session:
                session.execute(
                    update(ActionRequest)
                    .where(ActionRequest.id == action_id, ActionRequest.status == "pending")
                    .values(status="blocked", error=str(exc), finished_at=utcnow())
                )
                session.commit()
        finally:
            with self.factory() as session:
                row = session.get(ActionRequest, action_id)
                if row:
                    self.wake_crew(session, row.crew_id)
                    session.commit()

    def wake_crew(self, session, crew_id):
        """The person answered (or the run finished): the Crew carries on with what happened."""
        crew = session.get(CrewInstance, crew_id) if crew_id else None
        if crew and crew.is_running:
            crew.runtime_state = "waiting"
            crew.next_run_at = utcnow()
            crew.observation = {**(crew.observation or {}), "question": None}

    async def request(
        self, service, capability, method, path, payload=None, headers=None, action=None
    ):
        if action and method.upper() not in {"GET", "HEAD"}:
            from mavo.verification_preview import verification_parent

            with self.factory() as session:
                try:
                    testing = verification_parent(session, action.crew_id)
                except ValueError as exc:
                    raise ActionPolicyError(str(exc)) from None
                if testing:
                    raise ActionPolicyError("Setup previews cannot write to external services")
        if getattr(self, "session_guard", None) and not self.session_guard():
            raise ActionPolicyError("Sign in to Mavo before applying changes")
        token = await self.auth.access_token(service, capability)
        if getattr(self, "session_guard", None) and not self.session_guard():
            raise ActionPolicyError("Mavo was signed out before the action started")
        if action:
            with self.factory() as session:
                self.check_actor(session, action)
        base = {
            "gmail": "https://gmail.googleapis.com/gmail/v1",
            "calendar": "https://www.googleapis.com/calendar/v3",
            "tasks": "https://tasks.googleapis.com/tasks/v1",
        }[service]
        async with httpx.AsyncClient(transport=self.auth.transport, timeout=20) as client:
            response = await client.request(
                method,
                base + path,
                json=payload,
                headers={"Authorization": "Bearer " + token, **(headers or {})},
            )
        return response

    async def find_thread(self, args, action, header: str | None) -> str | None:
        """The conversation a reply answers when the agent gave no usable id: the email with
        that Message-ID header, or else the latest from that address with that subject (a
        reply to an interview invitation went out as a separate new email for want of this)."""
        queries = [f"rfc822msgid:{header[1:-1]}"] if header else []
        address = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", str(args.get("to") or ""))
        found = re.match(
            r"\s*(?:(?:re|aw|sv|fwd?)\s*:\s*)+(.+)", str(args.get("subject") or ""), re.I
        )
        if address and found:
            original = found.group(1).strip().replace('"', "")
            queries.append(f'from:{address.group(0)} subject:"{original}"')
            # A subject the agent reworded or misspelt: that person's latest email to them.
            queries.append(f"from:{address.group(0)} -in:sent newer_than:30d")
        for query in queries:
            try:
                response = await self.request(
                    "gmail",
                    "read",
                    "GET",
                    "/users/me/messages?maxResults=1&q=" + quote(query, safe=""),
                    action=action,
                )
            except GoogleConnectionError:
                return None
            if response.is_error:
                continue
            messages = response.json().get("messages") or []
            if messages and messages[0].get("threadId"):
                return messages[0]["threadId"]
        return None

    async def thread_answered(self, args, action) -> str | None:
        """Kept for callers of the older name: the thread a "Re: ..." email answers."""
        return await self.find_thread(args, action, None)

    def own_address(self) -> str:
        with self.factory() as session:
            account = session.get(GoogleAccount, "google")
            return str(account.email or "").casefold() if account else ""

    async def reply_headers(self, args, action):
        """Resolve a reply before constructing MIME, so it lands in the conversation it answers.
        Never degrade it to a new email: when the email answered cannot be found, nothing is sent.

        The agent may name that email in any of the ways it sees one: Gmail's message id, the
        "<...@mail.gmail.com>" Message-ID header (with or without its brackets), the thread id,
        or only the "Re:" subject and the address. Each is resolved against Gmail itself; the
        reply then carries the thread, the In-Reply-To and References headers and the original's
        subject, which is what keeps it in one conversation for the person and the recipient.
        """
        rfc = re.compile(r"<[^<>\s@]+@[^<>\s@]+>")

        def as_header(value) -> str | None:
            value = str(value or "").strip()
            if not value:
                return None
            boxed = value if value.startswith("<") else f"<{value}>"
            return boxed if rfc.fullmatch(boxed) else None

        given = as_header(args.get("in_reply_to"))
        message_id = str(args.get("reply_to_message_id") or "").strip() or None
        thread = str(args.get("thread_id") or "").strip() or None
        if thread and "@" in thread:  # a header given as the thread
            given, thread = given or as_header(thread), None
        if message_id and "@" in message_id:
            # A Message-ID header is never Gmail's id (those are letters and digits): looked up
            # as one it was not found and a reply was refused. It names the email answered.
            header = as_header(message_id)
            if given and header and given != header:
                raise ActionRejected(
                    "The reply header does not match the original email. Nothing was sent."
                )
            given, message_id = given or header, None
        replying = (
            message_id
            or thread
            or given
            or re.match(r"\s*(?:re|aw|sv)\s*:", str(args.get("subject") or ""), re.I)
        )
        if not replying:
            return None, None, None, None
        fields = (
            "?format=metadata&metadataHeaders=Message-ID&metadataHeaders=References"
            "&metadataHeaders=Subject&metadataHeaders=From"
        )

        async def read(path):
            return await self.request(
                "gmail", "read", "GET", "/users/me/" + path + fields, action=action
            )

        def headers_of(message) -> dict:
            return {
                str(h.get("name", "")).casefold(): str(h.get("value", "")).strip()
                for h in (message.get("payload") or {}).get("headers") or []
            }

        try:
            last = None
            if message_id:
                found = await read("messages/" + quote(message_id, safe=""))
                if not found.is_error:
                    data = found.json()
                    if not data.get("threadId") or (thread and data["threadId"] != thread):
                        raise ActionRejected(
                            "The original message and reply thread do not agree. Nothing was sent."
                        )
                    thread, last = data["threadId"], data
                elif found.status_code in {400, 404}:
                    # Not a message id: often the thread's id, which the agent also saw.
                    thread = thread or message_id
                else:
                    raise ActionRejected(
                        "The original email could not be verified. "
                        "Nothing was sent; retry the lookup."
                    )
            if last is None:
                if not thread:
                    thread = await self.find_thread(args, action, given)
                if not thread:
                    raise ActionRejected(
                        "The email being answered could not be identified. Nothing was sent."
                    )
                found = await read("threads/" + quote(thread, safe=""))
                if found.is_error and given:
                    # A wrong thread id with a right header: the header finds its conversation.
                    again = await self.find_thread(args, action, given)
                    if again and again != thread:
                        thread, found = again, await read("threads/" + quote(again, safe=""))
                if found.is_error:
                    raise ActionRejected(
                        "The original email could not be verified. "
                        "Nothing was sent; retry the lookup."
                    )
                messages = [
                    m
                    for m in found.json().get("messages") or []
                    if rfc.fullmatch(headers_of(m).get("message-id", ""))
                ]
                if given:
                    # The email it names, and only that one: a header from elsewhere is refused.
                    last = next(
                        (m for m in reversed(messages) if headers_of(m)["message-id"] == given),
                        None,
                    )
                    if last is None:
                        raise ActionRejected(
                            "The reply header does not match the original email. Nothing was sent."
                        )
                else:
                    # The latest email someone else wrote: never an answer to the person's own
                    # last message in that conversation.
                    me = getattr(self, "own_address", lambda: "")()
                    others = [
                        m
                        for m in messages
                        if not me or me not in headers_of(m).get("from", "").casefold()
                    ]
                    last = (others or messages or [None])[-1]
                    if last is None:
                        raise ActionRejected(
                            "The original email has no valid reply Message-ID. Nothing was sent."
                        )
        except GoogleConnectionError as exc:
            raise ActionRejected(
                "Read access to the original email is needed to send a verified reply. "
                "Nothing was sent."
            ) from exc
        names = headers_of(last)
        reference = names.get("message-id")
        if not reference or not rfc.fullmatch(reference):
            raise ActionRejected(
                "The original email has no valid reply Message-ID. Nothing was sent."
            )
        if given and given != reference:
            raise ActionRejected(
                "The reply header does not match the original email. Nothing was sent."
            )
        subject = names.get("subject", "")
        if any(c in subject for c in "\r\n\x00"):
            raise ActionRejected(
                "The original email subject could not be verified. Nothing was sent."
            )
        if not subject:
            # An email with no subject: the reply keeps the one the agent wrote (or none).
            written = re.sub(r"[\r\n\x00]", " ", str(args.get("subject") or "")).strip()
            subject = re.sub(r"^\s*(?:(?:re|aw|sv)\s*:\s*)+", "", written, flags=re.I)
        references = list(dict.fromkeys(rfc.findall(names.get("references", "")) + [reference]))[
            -20:
        ]
        while len(" ".join(references)) > 2000 and len(references) > 1:
            references.pop(0)
        if subject:
            subject = subject if re.match(r"\s*re\s*:", subject, re.I) else "Re: " + subject
        # No subject on the original or from the agent: none, not a bare "Re:" (the email went
        # out titled just "Re:").
        return thread, reference, " ".join(references), subject or None

    async def perform(self, action):
        from mavo.verification_preview import READ_ACTIONS, verification_parent

        with self.factory() as session:
            if (
                verification_parent(session, action.crew_id)
                and action.operation not in READ_ACTIONS
            ):
                raise ActionPolicyError("Setup previews cannot execute changes")
        service, verb = action.operation.split(".")
        if action.operation == "helper.ask":
            with self.factory() as session:
                self.check_actor(session, action)
            if not self.helper:
                raise ActionRejected("Helper agents are unavailable")
            return {**(await self.helper(action)), "verification": "local_tool_result"}
        if provider_for(action.operation) not in {"local", "google"}:
            from mavo.connectors.actions import perform

            def guard():
                if getattr(self, "session_guard", None) and not self.session_guard():
                    raise ActionPolicyError("Sign in to Mavo first")
                with self.factory() as session:
                    self.check_actor(session, action)

            return await perform(self.connectors, action, guard)
        if service in LOCAL_SERVICES:
            if not self.desktop:
                raise ActionPolicyError("Desktop actions are unavailable")
            with self.factory() as session:
                self.check_actor(session, action)
                rule = self.rule_for(session, action.operation, action.crew_id)

            def guard():
                with self.factory() as session:
                    self.check_actor(session, action)
                    if (
                        action.approved_by == "user"
                        and action.operation.startswith("browser.")
                        and action.operation not in READ_ACTIONS
                    ):
                        bound = session.get(WorkspaceSetting, f"browser-context:{action.id}")
                        if not bound:
                            raise ActionRejected(
                                "This browser approval has no verified page context. Read the page and confirm a fresh action; nothing was clicked."
                            )
                        if bound and (
                            getattr(self.desktop, "snapshot_token", None) != bound.value["token"]
                            or getattr(self.desktop, "snapshot_url", None) != bound.value["url"]
                            or getattr(self.desktop, "browser_owner", None) != bound.value["owner"]
                            or not getattr(self.desktop, "page", None)
                            or self.desktop.page.is_closed()
                            or self.desktop.page.url != bound.value["url"]
                        ):
                            raise ActionRejected(
                                "The browser page changed or closed while waiting for your OK. Nothing was clicked. Read the page again and confirm a fresh action."
                            )

            if action.operation in NEEDS_APPROVAL:
                with self.factory() as session:
                    bound = session.get(WorkspaceSetting, f"run:{action.id}")
                try:
                    current = self.desktop.projects.binding(action.arguments, rule)
                except ValueError as exc:
                    raise ActionRejected(str(exc)) from None
                if not bound or bound.value.get("sha256") != current:
                    raise ActionRejected(
                        "The project's scripts changed after this was requested. "
                        "Ask for the run again."
                    )
            try:
                outcome = await self.desktop.perform(action, rule, guard)
            except ValueError as exc:
                # These check every path and limit before they change anything: a refusal
                # means nothing happened.
                if service in {"browser", "project", "notes", "files"}:
                    raise ActionRejected(str(exc)) from None
                raise
            return {**outcome, "verification": "local_tool_result"}
        capability = required_capability(action.operation).split(":")[1]
        args = action.arguments
        headers = {"If-Match": args["etag"]} if args.get("etag") else {}
        if service == "gmail":
            if verb in {"send", "draft"}:
                with self.factory() as session:
                    from mavo.workplace import current as workplace_folder

                    account = session.get(GoogleAccount, "google")
                    sender = account.email
                    owner = person_name(session) or (account.name or "").strip()
                    workplace = workplace_folder(session)
                thread_id, replying_to, references, reply_subject = await self.reply_headers(
                    args, action
                )
                message = EmailMessage()
                message["From"], message["To"], message["Subject"] = (
                    sender,
                    args["to"],
                    reply_subject or args["subject"],
                )
                message["Message-ID"] = f"<mavo-{action.id}@local.mavo>"
                if replying_to:
                    message["In-Reply-To"] = replying_to
                    message["References"] = references or replying_to
                message.set_content(
                    with_assistant_note(args["body"], owner)
                    if action.source != "user"
                    else args["body"]
                )
                attach_saved_files(message, args.get("attachments") or [], workplace)
                data = {"raw": base64.urlsafe_b64encode(message.as_bytes()).decode()}
                if thread_id:
                    data["threadId"] = thread_id
                path = "/users/me/messages/send" if verb == "send" else "/users/me/drafts"
                if verb == "draft":
                    data = {"message": data}
            else:
                suffix = "trash" if verb == "trash" else "modify"
                path = "/users/me/messages/" + quote(args["message_id"], safe="") + "/" + suffix
                add, remove = MAIL_LABELS.get(verb, ([], []))
                data = {} if verb == "trash" else {"addLabelIds": add, "removeLabelIds": remove}
            response = await self.request(service, capability, "POST", path, data, action=action)
        else:
            base = "/calendars/primary/events" if service == "calendar" else "/lists/@default/tasks"
            path = base + ("/" + quote(args["item_id"], safe="") if args.get("item_id") else "")
            method = {"delete": "DELETE", "create": "POST", "invite": "POST"}.get(verb, "PATCH")
            if verb == "invite":
                # Google emails each guest; a Meet link only when asked for.
                meet = "&conferenceDataVersion=1" if args.get("meet") else ""
                path += "?sendUpdates=all" + meet
            if service == "calendar":
                data = {
                    "summary": args.get("summary"),
                    "start": {"dateTime": args.get("start")},
                    "end": {"dateTime": args.get("end")},
                }
                if verb in {"create", "invite"}:
                    data["id"] = action.id.replace("-", "")
                if verb == "invite":
                    data["attendees"] = [{"email": a} for a in args["attendees"]]
                    if args.get("meet"):
                        data["conferenceData"] = {
                            "createRequest": {
                                "requestId": action.id,
                                "conferenceSolutionKey": {"type": "hangoutsMeet"},
                            }
                        }
                if "description" in args:
                    data["description"] = args["description"]
            else:
                data = {"title": args.get("title")}
                if "notes" in args:
                    data["notes"] = args["notes"]
                if "due" in args:
                    data["due"] = args["due"] + "T00:00:00Z" if args["due"] else None
                if verb == "complete":
                    data = {"status": "completed"}
            response = await self.request(
                service,
                capability,
                method,
                path,
                None if verb == "delete" else data,
                headers,
                action=action,
            )
        if response.status_code == 412:
            raise ActionRejected(
                "The item changed since review. Refresh it and create a new action."
            )
        if response.is_error:
            if response.status_code >= 500 or response.status_code == 408:
                raise RuntimeError("Uncertain provider outcome")
            raise ActionRejected(
                f"Google rejected the action ({response.status_code}). Nothing was retried."
            )
        if verb == "delete":
            verified = await self.request(service, capability, "GET", path, action=action)
            if verified.status_code not in {404, 410} and not gone(verified):
                raise RuntimeError("Deletion could not be verified")
            return {"verification": "deletion_verified", "id": args["item_id"]}
        item = response.json()
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
            raise RuntimeError("Google returned no outcome identifier")
        if service == "gmail" and verb == "draft":
            message = item.get("message")
            if (
                not isinstance(message, dict)
                or not isinstance(message.get("id"), str)
                or not message["id"]
            ):
                raise RuntimeError("Google returned no draft message")
            return {
                "id": item["id"],
                "message_id": item["message"]["id"],
                "verification": "draft_created_not_sent",
            }
        if service == "gmail" and verb != "send":
            labels = item.get("labelIds")
            add, remove = MAIL_LABELS.get(verb, (["TRASH"], []))
            if not isinstance(labels, list) or (
                any(x not in labels for x in add) or any(x in labels for x in remove)
            ):
                raise RuntimeError("The mailbox state could not be verified")
            return {"id": item["id"], "verification": "provider_state_verified"}
        if service != "gmail":
            # Read back, a few times: three study blocks added at once were all made, but two
            # read-backs failed at that moment and were reported "Outcome uncertain".
            for wait in (0.0, 0.7, 2.0):
                await asyncio.sleep(wait)
                try:
                    verified = await self.request(
                        service,
                        capability,
                        "GET",
                        base + "/" + quote(item["id"], safe=""),
                        action=action,
                    )
                except httpx.HTTPError:
                    if wait == 2.0:
                        raise
                    continue
                if verified.status_code < 400 or wait == 2.0:
                    break
            verified.raise_for_status()
            observed = verified.json()
            if not isinstance(observed, dict) or observed.get("id") != item["id"]:
                raise RuntimeError("The read-back result identifies a different item")
            expected = (
                {"summary": args.get("summary")}
                if service == "calendar"
                else (
                    {"status": "completed"} if verb == "complete" else {"title": args.get("title")}
                )
            )
            if any(observed.get(k) != v for k, v in expected.items()):
                raise RuntimeError("The observed result did not match the approved action")
            if verb == "invite":
                guests = {
                    str(a.get("email", "")).casefold()
                    for a in observed.get("attendees") or []
                    if isinstance(a, dict)
                }
                if not {a.casefold() for a in args["attendees"]} <= guests:
                    raise RuntimeError("The event's guests did not match the approved action")
            optional = {"calendar": ("description",), "tasks": ("notes",)}[service]
            if any(k in args and observed.get(k, "") != args[k] for k in optional):
                raise RuntimeError("The observed details did not match the approved action")
            if service == "tasks" and "due" in args:
                actual_due = observed.get("due")
                if actual_due is not None and not isinstance(actual_due, str):
                    raise RuntimeError("The task returned a malformed due date")
                due = (
                    datetime.fromisoformat(actual_due.replace("Z", "+00:00")).date()
                    if actual_due
                    else None
                )
                if (due.isoformat() if due else None) != args["due"]:
                    raise RuntimeError("The task due date differs from the approved action")
            if service == "calendar":
                for key in ("start", "end"):
                    boundary = observed.get(key)
                    if not isinstance(boundary, dict) or not isinstance(
                        boundary.get("dateTime"), str
                    ):
                        raise RuntimeError("The event returned a malformed time")
                    actual = datetime.fromisoformat(boundary["dateTime"].replace("Z", "+00:00"))
                    if actual != datetime.fromisoformat(args[key].replace("Z", "+00:00")):
                        raise RuntimeError("Event time differs from the approved action")
        return {
            "id": item["id"],
            "verification": "provider_acknowledged" if service == "gmail" else "read_back_verified",
        }

    async def review_terminal(self, action_id):
        """The second agent's look at a command line, kept with the action. With no model
        connection to review it, it waits for the person."""
        from mavo.database import CrewInstance, ModelRoute, TaskRun
        from mavo.terminal_safety import review, save

        with self.factory() as session:
            row = session.get(ActionRequest, action_id)
            crew = session.get(CrewInstance, row.crew_id) if row.crew_id else None
            from mavo.crew_notes import owner

            visible = owner(session, crew) if crew else None
            job = (visible.responsibilities if visible else "") + (
                "\nThis agent's part: " + crew.responsibilities
                if crew and visible is not crew
                else ""
            )
            run_id = ((crew.configuration_plan or {}) if crew else {}).get("task_run_id")
            if run_id and (run := session.get(TaskRun, run_id)):
                # A one-time task's holder Crew says only that it holds access: the reviewer
                # is told what the person asked for, so it can judge whether the command fits.
                job = f"The person asked: {run.request}\nThe task: {run.title}"
            route = session.get(ModelRoute, crew.route_id) if crew and crew.route_id else None
            if route is None:
                # A one-time task's access is held by a hidden Crew with no model of its own:
                # its commands are checked with the person's own model, not all sent to them.
                from mavo.mail_learning import route_for

                route = route_for(session)
            args = dict(row.arguments)
        chat = getattr(self, "chat", None)
        if chat is None or route is None:
            verdict = {
                "verdict": "ask",
                "reason": "No model connection to check this command.",
                "by": "rules",
            }
            from mavo.terminal_safety import hard_stop

            if stop := hard_stop(args["shell"]):
                verdict["reason"] = f"This command {stop}."
        else:
            verdict = await review(chat, route, job, args["folder"], args["shell"])
        with self.factory() as session:
            save(session, action_id, verdict)
            row = session.get(ActionRequest, action_id)
            shown = args["shell"] if len(args["shell"]) <= 160 else args["shell"][:157] + "…"
            row.target_summary = (
                f"Run `{shown}` in {args['folder']}"
                + ("" if verdict["verdict"] == "allow" else f". Safety check: {verdict['reason']}")
            )[:500]
            session.commit()
        return verdict

    async def busy(self, row) -> str | None:
        """Why a new or moved event's time is not free, from the calendar itself (in a setup
        test with a sample, the sample's calendar); None when it is free or cannot be read."""
        if row.operation not in {"calendar.create", "calendar.update"}:
            return None
        from mavo.calendar_conflicts import busy_reason, clash
        from mavo.database import CrewInstance, GoogleAccount
        from mavo.first_run import sample_for
        from mavo.verification_preview import verification_parent

        with self.factory() as session:
            crew = session.get(CrewInstance, row.crew_id) if row.crew_id else None
            sample = sample_for(session, crew) if crew else {}
            try:
                testing = bool(verification_parent(session, row.crew_id))
            except ValueError:
                testing = True
            account = session.get(GoogleAccount, "google")
            seen = (
                ((account.cursors or {}).get("calendar") or {}).get("snapshot") if account else None
            )
        items = sample.get("calendar") if "calendar" in sample else None
        if items is None and testing:
            # A setup test asks Google for nothing: it checks against the calendar its agent
            # last read, kept by Mavo. Skipped, a test passed with a hold on a busy hour.
            items = seen
            if items is None:
                return None
        if items is None:
            try:
                items = (await self.pool.read("calendar")).get("items") or []
            except Exception:  # noqa: BLE001 — unreadable: the person's own rules still decide
                return None
        args = row.arguments or {}
        hit = clash(items, args.get("start"), args.get("end"), args.get("item_id"))
        return busy_reason(hit) if hit else None

    async def maybe_execute(self, action_id):
        with self.factory() as session:
            row = session.get(ActionRequest, action_id)
            if not row:
                raise ActionPolicyError("Action not found")
            self.check_actor(session, row)
            if row.status != "pending":
                return view(row)
        # Never a busy time, whichever agent chose it: refused with the reason, so it picks
        # another (a booker took the 11:00 the sender offered first though it was busy).
        if reason := await self.busy(row):
            with self.factory() as session:
                session.execute(
                    update(ActionRequest)
                    .where(ActionRequest.id == action_id, ActionRequest.status == "pending")
                    .values(status="blocked", error=reason, finished_at=utcnow())
                )
                session.commit()
                return view(session.get(ActionRequest, action_id))
        with self.factory() as session:
            row = session.get(ActionRequest, action_id)
            if row.status != "pending":
                return view(row)
            from mavo.verification_preview import preview_action

            preview = preview_action(self, session, row)
            if preview is not None:
                return preview
            unreviewed = (
                row.operation == "terminal.run"
                and row.arguments.get("shell")
                and row.approved_by != "user"
                and self.rules is not None
                and self.rules.terminal_verdict(session, row.id) is None
            )
        if unreviewed:
            await self.review_terminal(action_id)
        with self.factory() as session:
            row = session.get(ActionRequest, action_id)
            if not self.rules or not self.rules.automatic(session, row):
                return view(row)
        try:
            return await self.execute(action_id)
        except (ActionPolicyError, GoogleConnectionError) as exc:
            with self.factory() as session:
                session.execute(
                    update(ActionRequest)
                    .where(ActionRequest.id == action_id, ActionRequest.status == "pending")
                    .values(status="blocked", error=str(exc), finished_at=utcnow())
                )
                session.commit()
            raise

    async def execute(self, action_id):
        with self.factory() as session:
            row = session.get(ActionRequest, action_id)
            if not row:
                raise ActionPolicyError("Action not found")
            if row.status in {"completed", "previewed"}:
                return view(row)
            if row.status != "pending":
                raise ActionPolicyError("This action cannot be retried. Check its outcome first.")
            self.check_actor(session, row)
            if row.created_at.replace(tzinfo=utcnow().tzinfo) < utcnow() - timedelta(days=1):
                raise ActionPolicyError("This approval expired. Create a new action.")
            from mavo.verification_preview import preview_action

            preview = preview_action(self, session, row)
            if preview is not None:
                return preview
            if not self.rules or not self.rules.automatic(session, row):
                raise ActionPolicyError("This action is not allowed by its access settings")
            try:
                validate_arguments(row.operation, row.arguments)
            except ValueError:
                raise ActionPolicyError(
                    "Action arguments do not match the registered schema"
                ) from None
            local = row.operation.split(".")[0] in LOCAL_SERVICES
            if not local and provider_for(row.operation) == "google":
                service, capability = required_capability(row.operation).split(":")
        if not local:
            if provider_for(row.operation) == "google":
                await self.auth.access_token(service, capability)
            else:
                await self.connectors.access_token(
                    provider_for(row.operation), action_grant(row.operation)
                )
        with self.factory() as session:
            row = session.get(ActionRequest, action_id)
            self.check_actor(session, row)
            claimed = session.execute(
                update(ActionRequest)
                .where(ActionRequest.id == action_id, ActionRequest.status == "pending")
                .values(
                    status="executing",
                    lease_until=utcnow()
                    + timedelta(seconds=120 if row.operation != "project.run" else 900),
                    # A person's approval of a script stays recorded as theirs.
                    approved_by=func.coalesce(ActionRequest.approved_by, "access"),
                )
            )
            if claimed.rowcount != 1:
                raise ActionPolicyError("This action is already being processed")
            session.commit()
            # SQL expressions (notably approved_by=coalesce(...)) expire selected
            # attributes even with expire_on_commit=False. Load the execution snapshot
            # before leaving the session; guards must never inspect detached lazy state.
            session.refresh(row)
        try:
            result = await self.perform(row)
            try:
                validate_result(row.operation, row.arguments, result)
            except ValueError:
                # Invalid evidence is not permission to replay a possibly completed write.
                raise RuntimeError("The adapter result could not be verified") from None
            status, error = "completed", None
            self.pool.clear()
        except asyncio.CancelledError:
            with self.factory() as session:
                current = session.get(ActionRequest, action_id)
                current.status, current.error, current.finished_at = (
                    "unknown",
                    "Execution was interrupted. Check the target before retrying.",
                    utcnow(),
                )
                session.commit()
            raise
        except ActionRejected as exc:
            result, status, error = None, "failed", str(exc)
        except ConnectorRejected as exc:
            result, status, error = None, "failed", str(exc)
        except (httpx.HTTPError, ValueError, RuntimeError, OSError, GoogleConnectionError) as exc:
            # Kept in the log: an uncertain outcome said nothing about why it was uncertain.
            logging.getLogger(__name__).warning(
                "Outcome uncertain for %s %s: %r", row.operation, action_id, exc
            )
            from mavo.action_registry import READ_ACTIONS

            if row.operation in READ_ACTIONS:
                # Opening or reading a page changes nothing: it failed, plainly, and may be
                # tried again. "gate.cse.ac.in" (no such site) was "Outcome uncertain", and the
                # agent stopped to ask the person for the address.
                with self.factory() as session:
                    row = session.get(ActionRequest, action_id)
                    row.status, row.result, row.finished_at = "failed", None, utcnow()
                    row.error = unreachable_words(exc)
                    session.commit()
                    return view(row)
            result, status, error = (
                None,
                "unknown",
                "Outcome uncertain. Check the target before trying again. No automatic retry.",
            )
        with self.factory() as session:
            row = session.get(ActionRequest, action_id)
            row.status, row.result, row.error, row.finished_at = status, result, error, utcnow()
            session.commit()
            return view(row)


def listed(operation: str, definition: dict) -> bool:
    """Is this one of the agent's actions? An agent that may open pages may also read them
    without the browser (browser.fetch): it reaches nothing more than opening them would."""
    actions = definition.get("actions", [])
    return operation in actions or (operation == "browser.fetch" and "browser.open" in actions)


def unreachable_words(exc: Exception) -> str:
    """Why a page could not be opened or read, in plain words, with what to do instead."""
    import socket

    if isinstance(exc, socket.gaierror) or "getaddrinfo" in str(exc):
        return (
            "That site could not be reached: no site has that address. Check the address, or "
            "search for the page instead."
        )
    if isinstance(exc, TimeoutError | httpx.TimeoutException) or "timeout" in str(exc).lower():
        return "That page took too long to answer. Try it again, or another page."
    said = " ".join(str(exc).split())[:200]
    return "That page could not be opened or read" + (f": {said}" if said else ".")


def settle_alerts(session, action_id: str) -> None:
    """Once the person answered a change, its "Waiting for your OK" alert goes: it kept coming
    back after they had dealt with it."""
    from mavo.database import ReminderEvent

    run_id = session.scalar(
        select(ReminderEvent.task_run_id).where(
            ReminderEvent.deduplication_key == f"approval:{action_id}"
        )
    )
    session.execute(
        update(ReminderEvent)
        .where(
            ReminderEvent.deduplication_key == f"approval:{action_id}",
            ReminderEvent.status == "pending",
        )
        .values(status="dismissed", dismissed_at=utcnow())
    )
    still_waiting = run_id and session.scalar(
        select(ReminderEvent.id).where(
            ReminderEvent.task_run_id == run_id,
            ReminderEvent.kind == "approval",
            ReminderEvent.status == "pending",
        )
    )
    if run_id and not still_waiting:
        # The task's own "Needs your OK" line goes with it, wherever the person answered (the
        # app, the alert, Telegram): it stayed on the desktop after an OK given on the phone.
        session.execute(
            update(ReminderEvent)
            .where(
                ReminderEvent.task_run_id == run_id,
                ReminderEvent.kind == "crew_update",
                ReminderEvent.status == "pending",
                ReminderEvent.message.startswith("Needs your OK"),
            )
            .values(status="dismissed", dismissed_at=utcnow())
        )


def approve_waiting(actions, action_id: str) -> str:
    """The person's OK, from Telegram, to a change an agent held for it (its ask-first period):
    the same checks as the app's Approve. A command or a script is approved in the app, where
    its exact text is shown. Returns what to tell the person."""

    with actions.factory() as session:
        row = session.get(ActionRequest, action_id)
        if row is None or row.status != "pending":
            return "This change is no longer waiting."
        if row.operation == "terminal.run" or row.operation in NEEDS_APPROVAL:
            return "Commands and scripts are approved in the Mavo app, where you can read them."
        if row.approved_by == "user":
            return "This change was already approved."
        try:
            actions.check_actor(session, row)
        except ActionPolicyError as exc:
            return f"It can't go ahead: {exc}"
        row.approved_by = "user"
        settle_alerts(session, action_id)
        session.commit()
    actions.start(actions.run_approved(action_id))
    return "Approved. Mavo is doing it now."


def keep_choices(crew, action_id: str, choices: list[dict]) -> None:
    """The answers the agent's planner expects for a change waiting on the person (the last 40)."""
    held = dict((crew.observation or {}).get("choices") or {})
    held[action_id] = choices
    crew.observation = {**(crew.observation or {}), "choices": dict(list(held.items())[-40:])}


def choices_for(session, row) -> list[dict]:
    crew = session.get(CrewInstance, row.crew_id) if row is not None and row.crew_id else None
    return list(((crew.observation or {}).get("choices") or {}).get(row.id) or []) if crew else []


def answer_waiting(actions, action_id: str, number: int) -> str:
    """One of the planner's answers, picked: a yes approves the change as written; any other
    answer declines it and is told to the agent, which plans again with it."""
    with actions.factory() as session:
        options = choices_for(session, session.get(ActionRequest, action_id))
    if not 0 <= number < len(options):
        return "This change is no longer waiting."
    picked = options[number]
    if picked["go"]:
        return approve_waiting(actions, action_id)
    said = deny_waiting(actions, action_id, picked["say"])
    return f"Told it: {picked['say']}" if said == DENIED else said


DENIED = "Denied. Nothing was done."


def deny_waiting(actions, action_id: str, note: str | None = None) -> str:
    """The person's no to a held change: it is not done, the agent learns not to propose it
    again, and it is woken to find another way."""
    from mavo.agent_life import turned_down

    with actions.factory() as session:
        row = session.get(ActionRequest, action_id)
        changed = session.execute(
            update(ActionRequest)
            .where(ActionRequest.id == action_id, ActionRequest.status == "pending")
            .values(status="rejected", finished_at=utcnow())
        )
        if changed.rowcount != 1 or row is None:
            session.rollback()
            return "This change is no longer waiting."
        settle_alerts(session, action_id)
        turned_down(session, row, note)
        actions.wake_crew(session, row.crew_id)
        session.commit()
    return DENIED


def build_actions_api(actions, get_session):
    router = APIRouter()

    @router.get("/actions")
    def listing():
        from mavo.verification_preview import private_verification_owner

        with actions.factory() as session:
            session.execute(
                update(ActionRequest)
                .where(ActionRequest.status == "executing", ActionRequest.lease_until < utcnow())
                .values(
                    status="unknown",
                    error="The runtime stopped during an action. Check Google before trying again.",
                )
            )
            # A change whose agent is gone (deleted, or a one-time helper that finished) has
            # nobody to carry it on: it is closed, never left waiting. A folder-size command
            # waited three days for a Run that could only have run for nobody.
            for orphan in session.scalars(
                select(ActionRequest).where(ActionRequest.status == "pending")
            ).all():
                gone = (
                    session.get(CrewInstance, orphan.crew_id) is None
                    if orphan.crew_id
                    else orphan.source != "user"  # an agent's, its agent deleted
                )
                if gone:
                    orphan.status = "rejected"
                    orphan.error = "Its agent is gone, so it was not run."
            session.commit()
            shown = []
            for a in session.scalars(
                select(ActionRequest).order_by(ActionRequest.created_at.desc()).limit(100)
            ):
                if private_verification_owner(session, a.crew_id):
                    continue
                item = view(a)
                if a.status == "pending":
                    item["choices"] = choices_for(session, a)
                shown.append(item)
            return shown

    @router.post("/actions", status_code=201)
    async def propose(draft: ActionDraft):
        try:
            item = actions.propose(draft)
            return await actions.maybe_execute(item["id"])
        except (ActionPolicyError, GoogleConnectionError) as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post("/actions/{action_id}/approve")
    async def approve(action_id: str, payload: RunApproval | None = None):
        """Per-action approval is retired, with one exception: running a script. The person
        approves these exact scripts (by their hash), once, and may mark the project trusted."""
        with actions.factory() as session:
            row = session.get(ActionRequest, action_id)
            if row and row.operation == "terminal.run" and row.arguments.get("shell"):
                # A command the safety check held for the person: they approve this exact
                # command in this exact folder.
                from mavo.terminal_safety import binding

                if row.status != "pending" or row.approved_by == "user":
                    raise HTTPException(409, "This request is no longer waiting for approval")
                if payload is None or payload.sha256 != binding(row.arguments):
                    raise HTTPException(409, "The command changed. Review it again.")
                try:
                    actions.check_actor(session, row)
                except ActionPolicyError as exc:
                    raise HTTPException(409, str(exc)) from None
                row.approved_by = "user"
                settle_alerts(session, action_id)  # answered: its alert goes
                session.commit()
                actions.start(actions.run_approved(action_id))
                return {"status": "approved"}
            if row and row.operation not in NEEDS_APPROVAL and row.status == "pending":
                # A change held while a new crew asks before its first few (asks_first): the
                # person's OK is all it needs; their rules and checks still apply as it runs.
                # Without this, nothing could approve it and the crew waited for good.

                # Held for the person and still pending: their OK is what it waits for, whether
                # or not the period that held it has since ended (asking that again refused a
                # real waiting change: "This request is not waiting for your OK").
                if row.approved_by == "user":
                    raise HTTPException(409, "This change was already approved")
                try:
                    actions.check_actor(session, row)
                except ActionPolicyError as exc:
                    raise HTTPException(409, str(exc)) from None
                row.approved_by = "user"
                settle_alerts(session, action_id)
                session.commit()
                actions.start(actions.run_approved(action_id))
                return {"status": "approved"}
            if not row or row.operation not in NEEDS_APPROVAL:
                raise HTTPException(
                    410, "Per-action approval is retired. Configure access in Actions."
                )
            if payload is None:
                raise HTTPException(422, "Send the sha256 of the scripts you reviewed.")
            if row.status != "pending" or row.approved_by == "user":
                raise HTTPException(409, "This request is no longer waiting for approval")
            rule = actions.rule_for(session, row.operation, row.crew_id)
            bound = session.get(WorkspaceSetting, f"run:{row.id}")
            try:
                current = actions.desktop.projects.binding(row.arguments, rule)
                actions.check_actor(session, row)
            except (ValueError, ActionPolicyError) as exc:
                raise HTTPException(409, str(exc)) from None
            if not bound or not (bound.value.get("sha256") == current == payload.sha256):
                raise HTTPException(
                    409, "The scripts changed since this was requested. Review them again."
                )
            if payload.trust:
                set_trusted(session, row.arguments["project"], True)
            if payload.automation and actions.automations:
                actions.automations.save(session, row, payload.automation, payload.sha256)
            row.approved_by = "user"
            settle_alerts(session, action_id)  # answered: its alert goes
            session.commit()
        actions.start(actions.run_approved(action_id))
        return {"status": "approved"}

    @router.post("/actions/{action_id}/reject")
    def reject(action_id: str, payload: Decline | None = None):
        """No, with what to do instead when the person said it: the agent learns it and its
        next run hears it. The same as Deny on Telegram."""
        if deny_waiting(actions, action_id, payload.note if payload else None) != DENIED:
            raise HTTPException(409, "Only pending actions can be rejected")
        return {"status": "rejected"}

    @router.get("/projects/approvals")
    def waiting_runs():
        """Script runs and held commands waiting for the person, each shown in full."""
        from mavo.terminal_safety import binding, saved

        with actions.factory() as session:
            commands = []
            for row in session.scalars(
                select(ActionRequest)
                .where(ActionRequest.operation == "terminal.run", ActionRequest.status == "pending")
                .order_by(ActionRequest.created_at)
            ):
                verdict = saved(session, row.id)
                if row.approved_by == "user" or not row.arguments.get("shell") or not verdict:
                    continue  # not yet reviewed, or already approved and running
                commands.append(
                    {
                        "id": row.id,
                        "kind": "command",
                        "crew_id": row.crew_id,
                        "crew_name": row.crew_name,
                        "created_at": row.created_at,
                        "sha256": binding(row.arguments),
                        "changed": False,
                        "trusted": False,
                        "project": "",
                        "command": row.arguments["shell"],
                        "folder": row.arguments["folder"],
                        "reason": verdict.get("reason"),
                    }
                )
            rows = session.scalars(
                select(ActionRequest)
                .where(
                    ActionRequest.operation.in_(NEEDS_APPROVAL), ActionRequest.status == "pending"
                )
                .order_by(ActionRequest.created_at)
            ).all()
            result = []
            for row in rows:
                if row.approved_by == "user":
                    continue
                rule = actions.rule_for(session, row.operation, row.crew_id)
                bound = session.get(WorkspaceSetting, f"run:{row.id}")
                try:
                    shown = actions.desktop.projects.preview(row.arguments, rule)
                    current = actions.desktop.projects.binding(row.arguments, rule)
                except ValueError as exc:
                    shown, current = (
                        {"project": row.arguments.get("project"), "error": str(exc)},
                        None,
                    )
                recorded = bound.value.get("sha256") if bound else None
                result.append(
                    {
                        "id": row.id,
                        "crew_id": row.crew_id,
                        "crew_name": row.crew_name,
                        "created_at": row.created_at,
                        "sha256": recorded,
                        "changed": current is None or current != recorded,
                        "trusted": project_trusted(session, row.arguments.get("project")),
                        **shown,
                    }
                )
            return commands + result

    @router.get("/projects")
    def project_list():
        with actions.factory() as session:
            rule = actions.rules.read(session, "project.create")
            try:
                root = actions.desktop.projects.root(rule)
            except (ValueError, OSError) as exc:
                return {"folder": None, "error": str(exc), "projects": []}
            found = []
            for folder in sorted(root.iterdir()) if root.is_dir() else []:
                if (folder / MARKER).is_file():
                    found.append(
                        {
                            "project": folder.name,
                            "folder": str(folder),
                            "files": len(actions.desktop.projects.files(folder)),
                            "trusted": project_trusted(session, folder.name),
                        }
                    )
            return {"folder": str(root), "projects": found}

    @router.put("/projects/{name}/trust")
    def trust(name: str, payload: ProjectTrust):
        with actions.factory() as session:
            try:
                set_trusted(session, name, payload.trusted)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            session.commit()
        return {"project": slug_of(name), "trusted": payload.trusted}

    return router


class Decline(BaseModel):
    """No to a waiting change, and optionally what to do instead."""

    model_config = ConfigDict(extra="forbid")
    note: str | None = Field(default=None, max_length=1000)


class RunApproval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    trust: bool = False
    # Also keep this exact run as an automation: the person chose it while reading the scripts.
    automation: AutomationSave | None = None


class ProjectTrust(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trusted: bool


def set_trusted(session, name, trusted):
    key = TRUST_PREFIX + slug_of(str(name))
    row = session.get(WorkspaceSetting, key)
    if row:
        row.value = {"trusted": trusted}
    else:
        session.add(WorkspaceSetting(key=key, value={"trusted": trusted}))
