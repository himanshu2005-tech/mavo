"""WhatsApp, linked like WhatsApp Web: the person scans a QR code once with their phone.

Baileys (an unofficial WhatsApp Web library, Node.js) runs in a small sidecar,
whatsapp-bridge/bridge.mjs, that Mavo starts and talks to over stdin/stdout, one JSON object per
line. It works as Gmail does:

- Messages that arrive are kept as resource events (resource "whatsapp"), and an agent set to run
  "when a WhatsApp message arrives" (trigger whatsapp_message) is woken with them.
- whatsapp.read_messages reads what arrived lately; whatsapp.send_message sends a text as the
  person, a change that asks first unless they allowed it for that agent.

The link's keys live in Mavo's data folder (whatsapp/), on this computer only. Disconnect unlinks
the device on WhatsApp's side and deletes them.

WhatsApp does not offer this to personal accounts officially: accounts that send in bulk or look
automated can be banned. Mavo sends only what an agent was allowed to, one message at a time."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from mavo.action_help import describe
from mavo.database import ResourceEvent, WorkspaceSetting

logger = logging.getLogger("mavo.whatsapp")

SETTING = "connector-whatsapp"
RESOURCE = "whatsapp"
TRIGGER = "whatsapp_message"
CAPABILITIES = {
    "whatsapp:read": ("WhatsApp", "Read WhatsApp messages that arrive", ""),
    "whatsapp:write": ("WhatsApp", "Send WhatsApp messages as you", ""),
}
DESCRIPTION = "Read the messages you get and send replies, as you. Links like WhatsApp Web."
RISK = (
    "WhatsApp doesn't officially support this for personal accounts. Accounts that send a lot "
    "or look automated can be banned, so keep it to your own replies and reminders."
)
SEND_TIMEOUT = 30


class WhatsAppError(Exception):
    """WhatsApp refused, or it could not be tried: nothing was sent."""


class WhatsAppUncertain(WhatsAppError):
    """Asked, but no answer came: it may have been sent. Never retried by itself."""


# ---- the actions an agent can ask for -------------------------------------------------------


class ReadMessages(BaseModel):
    """Messages lately, newest first, with each one's id: what arrived and what the person sent
    (marked "You"), optionally in one chat."""

    operation: ClassVar[str] = "whatsapp.read_messages"
    model_config = ConfigDict(extra="forbid")
    chat: str = Field(
        default="",
        max_length=120,
        description="Optional: a name, phone number or chat id to read only that chat.",
    )
    limit: int = Field(default=20, ge=1, le=50)


class ListChats(BaseModel):
    """The chats with messages lately, newest first: who, the chat id and the last message."""

    operation: ClassVar[str] = "whatsapp.list_chats"
    model_config = ConfigDict(extra="forbid")
    limit: int = Field(default=20, ge=1, le=50)


class FindContact(BaseModel):
    """Find a person or group by name or number in the person's WhatsApp: the names they saved
    on their phone, the names people gave themselves, and group names. Gives each one's number
    and chat id, to send to."""

    operation: ClassVar[str] = "whatsapp.find_contact"
    model_config = ConfigDict(extra="forbid")
    words: str = Field(min_length=1, max_length=120, description="A name, part of one, or a number")


class CheckNumber(BaseModel):
    """Whether a phone number is on WhatsApp, and its chat id."""

    operation: ClassVar[str] = "whatsapp.check_number"
    model_config = ConfigDict(extra="forbid")
    phone: str = Field(min_length=7, max_length=40, description="With its country code")


TO = Field(
    min_length=1,
    max_length=120,
    description="A phone number with country code (919876543210), a chat id (from a message "
    "or whatsapp.find_contact), or a contact's name as saved (used when exactly one matches).",
)


def _to(value: str) -> str:
    value = value.strip()
    if "@" in value:
        if not re.fullmatch(r"[\w.:-]+@(s\.whatsapp\.net|g\.us|lid)", value):
            raise ValueError("Use a phone number, a contact's name or a chat id")
        return value
    digits = re.sub(r"[\s()+.-]", "", value)
    if digits.isdigit():
        if not 7 <= len(digits) <= 15:
            raise ValueError("Give a phone number with its country code, like 919876543210")
        return digits
    return value  # a name: found among their contacts when it is sent


class SendMessage(BaseModel):
    """A text message, sent as the person; optionally as a reply to one message."""

    operation: ClassVar[str] = "whatsapp.send_message"
    model_config = ConfigDict(extra="forbid")
    to: str = TO
    text: str = Field(min_length=1, max_length=4000)
    reply_to: str = Field(
        default="",
        max_length=120,
        description="Optional: the id of a message (from whatsapp.read_messages) to answer, "
        "quoted above this one.",
    )

    @field_validator("to")
    @classmethod
    def a_number_name_or_chat(cls, value):
        return _to(value)


class SendFile(BaseModel):
    """Send a file as the person: a photo goes as a photo, anything else as a document."""

    operation: ClassVar[str] = "whatsapp.send_file"
    model_config = ConfigDict(extra="forbid")
    to: str = TO
    file: str = Field(
        min_length=1,
        max_length=300,
        description="One of the person's saved files by its name, or a file in the workplace "
        "folder by its path there (such as a chart a script saved).",
    )
    caption: str = Field(default="", max_length=1000)

    @field_validator("to")
    @classmethod
    def a_number_name_or_chat(cls, value):
        return _to(value)


class React(BaseModel):
    """React to a message with an emoji (an empty emoji takes the reaction back)."""

    operation: ClassVar[str] = "whatsapp.react"
    model_config = ConfigDict(extra="forbid")
    message_id: str = Field(min_length=1, max_length=120, description="From read_messages")
    emoji: str = Field(default="👍", max_length=16)


OPERATIONS = {
    "whatsapp.read_messages": ("Read messages", True),
    "whatsapp.list_chats": ("List chats", True),
    "whatsapp.find_contact": ("Find a contact", True),
    "whatsapp.check_number": ("Check a number", True),
    "whatsapp.send_message": ("Send message", False),
    "whatsapp.send_file": ("Send a file", False),
    "whatsapp.react": ("React to a message", False),
}
MODELS = {
    "whatsapp.read_messages": ReadMessages,
    "whatsapp.list_chats": ListChats,
    "whatsapp.find_contact": FindContact,
    "whatsapp.check_number": CheckNumber,
    "whatsapp.send_message": SendMessage,
    "whatsapp.send_file": SendFile,
    "whatsapp.react": React,
}
SENT = "whatsapp-sent"  # what the person sent: read with the rest, never wakes an agent
FILE_LIMIT = 64 * 1024 * 1024


def bridge_script() -> Path:
    found = os.environ.get("MAVO_WHATSAPP_BRIDGE")
    if found:
        return Path(found)
    return Path(__file__).resolve().parents[3] / "whatsapp-bridge" / "bridge.mjs"


def node_path() -> str | None:
    return os.environ.get("MAVO_NODE") or shutil.which("node")


class WhatsApp:
    def __init__(self, factory, data_dir: Path):
        self.factory = factory
        self.folder = Path(data_dir) / "whatsapp"
        self.process: asyncio.subprocess.Process | None = None
        self.reader: asyncio.Task | None = None
        self.state = "off"  # off, starting, qr, open, closed
        self.qr: str | None = None
        self.error: str | None = None
        self.waiting: dict[int, asyncio.Future] = {}
        self.next_req = 0
        self.lock = asyncio.Lock()

    # ---- the link ------------------------------------------------------------------------

    def linked(self) -> bool:
        """Paired once (its keys are kept): it reconnects by itself, no QR again."""
        return (self.folder / "creds.json").exists() and bool(self.account().get("me"))

    def account(self) -> dict:
        with self.factory() as session:
            row = session.get(WorkspaceSetting, SETTING)
            return dict(row.value) if row else {}

    def _save(self, **value) -> None:
        with self.factory() as session:
            row = session.get(WorkspaceSetting, SETTING)
            if value.get("forget"):
                if row:
                    session.delete(row)
            elif row:
                row.value = {**dict(row.value), **value}
            else:
                session.add(WorkspaceSetting(key=SETTING, value=value))
            session.commit()

    def me(self) -> str | None:
        return self.account().get("me")

    def subject(self) -> str | None:
        me = self.me()
        return f"whatsapp:{me}" if me and self.linked() else None

    def ready(self) -> str | None:
        """Why it can't run on this computer, or None."""
        if not node_path():
            return "WhatsApp needs Node.js 20 or later on this computer (nodejs.org)."
        script = bridge_script()
        if not script.exists():
            return "Mavo's WhatsApp link isn't installed."
        if not (script.parent / "node_modules").exists():
            return "Mavo's WhatsApp link isn't set up: run npm install in whatsapp-bridge."
        return None

    def status(self) -> dict:
        linked = self.linked()
        account = self.account()
        problem = self.ready()
        return {
            "provider": "whatsapp",
            "name": "WhatsApp",
            "kind": "whatsapp",
            "description": DESCRIPTION,
            "configured": problem is None,
            "setup_needed": problem,
            "connected": linked,
            "online": self.state == "open",
            "state": self.state if self.state != "off" or not linked else "closed",
            "qr": self.qr if self.state == "qr" else None,
            "email": account.get("name") or _phone(account.get("me")),
            "error": self.error,
            "risk": RISK,
            "capabilities": list(CAPABILITIES) if linked else [],
            "available_capabilities": list(CAPABILITIES),
            "actions": [
                {
                    "operation": op,
                    "label": label,
                    "read_only": read,
                    "available": linked,
                    "description": describe(op),
                }
                for op, (label, read) in OPERATIONS.items()
            ],
            "signing_in": self.state in {"starting", "qr"} and not linked,
        }

    async def start(self) -> None:
        """Starts the bridge: a QR code to scan if not linked yet, else it reconnects."""
        async with self.lock:
            if self.process and self.process.returncode is None:
                if self.linked() or self.state in {"starting", "qr"}:
                    return
                # Running, but Mavo no longer knows whose WhatsApp it is (its record was deleted,
                # by Start over): an open link never says so again, so it starts afresh below.
                await self._stop_locked()
            problem = self.ready()
            if problem:
                self.error = problem
                raise WhatsAppError(problem)
            self.folder.mkdir(parents=True, exist_ok=True)
            self.state, self.qr, self.error = "starting", None, None
            self.process = await asyncio.create_subprocess_exec(
                node_path(),
                str(bridge_script()),
                str(self.folder),
                cwd=str(bridge_script().parent),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=4 * 1024 * 1024,
                creationflags=getattr(__import__("subprocess"), "CREATE_NO_WINDOW", 0),
            )
            self.reader = asyncio.create_task(self._read(self.process), name="mavo-whatsapp")
            asyncio.create_task(self._log(self.process), name="mavo-whatsapp-log")

    async def stop(self) -> None:
        await self._stop_locked()

    async def _stop_locked(self) -> None:
        process = self.process
        self.process = None
        if process and process.returncode is None:
            try:
                await self._write(process, {"cmd": "stop"})
                await asyncio.wait_for(process.wait(), 5)
            except Exception:
                process.kill()
        if self.reader:
            self.reader.cancel()
            await asyncio.gather(self.reader, return_exceptions=True)
            self.reader = None
        self.state, self.qr = "off", None

    async def disconnect(self) -> None:
        """Unlinks this computer on WhatsApp's side and forgets the keys."""
        if self.process and self.process.returncode is None and self.state == "open":
            try:
                await self._ask({"cmd": "logout"}, timeout=10)
            except Exception:
                logger.info("WhatsApp logout did not answer; forgetting the link anyway")
        await self.stop()
        self._forget()
        self.error = None

    def _forget(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)
        self._save(forget=True)

    async def _log(self, process) -> None:
        while process.stderr and (line := await process.stderr.readline()):
            logger.debug("bridge: %s", line.decode(errors="replace").rstrip()[:500])

    async def _read(self, process) -> None:
        try:
            while process.stdout and (line := await process.stdout.readline()):
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                try:
                    self._handle(event)
                except Exception:
                    logger.exception("WhatsApp event could not be handled")
        finally:
            for future in self.waiting.values():
                if not future.done():
                    future.set_exception(WhatsAppError("WhatsApp stopped."))
            self.waiting.clear()
            if self.process is process:
                self.process = None
                if self.state not in {"off"}:
                    self.state = "closed"
                    self.error = self.error or "WhatsApp's link stopped. Mavo tries again shortly."

    def _handle(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "state":
            state = event.get("state")
            if state == "qr":
                self.state, self.qr = "qr", event.get("qr")
            elif state == "open":
                me = (event.get("me") or {}).get("id")
                self.state, self.qr, self.error = "open", None, None
                self._save(me=me, name=(event.get("me") or {}).get("name") or "", connected=True)
                logger.info("WhatsApp linked as %s", _phone(me))
            elif state == "logged_out":
                self.state, self.qr = "off", None
                self.error = "WhatsApp unlinked this computer. Connect again to scan a new code."
                self._save(forget=True)
                # Its keys go once the bridge has let go of them (it exits by itself).
                asyncio.get_running_loop().call_later(1.5, self._forget)
            elif state in {"starting", "closed"}:
                self.state = state
                if state == "closed":
                    self.error = event.get("error")
        elif kind == "message":
            self._store(event)
        elif kind == "reply":
            future = self.waiting.pop(event.get("req"), None)
            if future and not future.done():
                if event.get("ok"):
                    future.set_result(event.get("result") or {})
                else:
                    future.set_exception(WhatsAppError(event.get("error") or "WhatsApp refused."))

    def _store(self, event: dict) -> None:
        me = self.me()
        if not me or not event.get("id"):
            return
        payload = {
            "id": str(event["id"]),
            "chat": str(event.get("chat") or ""),
            "phone": _phone(event.get("chat_alt") or event.get("sender") or event.get("chat")),
            "sender": str(event.get("sender") or ""),
            "name": str(event.get("name") or "")[:120],
            "group": bool(event.get("group")),
            "chat_name": str(event.get("chat_name") or "")[:120],
            "text": str(event.get("text") or "")[:8000],
            "at": int(event.get("at") or 0),
            "from_me": bool(event.get("from_me")),
        }
        with self.factory() as session:
            session.add(
                ResourceEvent(
                    account_subject=f"whatsapp:{me}",
                    # What the person sent is read with the rest, but never wakes an agent
                    # set to run when a message arrives.
                    resource=SENT if payload["from_me"] else RESOURCE,
                    deduplication_key=f"whatsapp:{me}:{payload['chat']}:{payload['id']}"[:300],
                    payload=payload,
                )
            )
            try:
                session.commit()
            except IntegrityError:
                session.rollback()  # seen already (WhatsApp resends after a reconnect)

    async def _write(self, process, command: dict) -> None:
        if not process or not process.stdin:
            raise WhatsAppError("WhatsApp isn't running.")
        process.stdin.write((json.dumps(command) + "\n").encode())
        await process.stdin.drain()

    async def _ask(self, command: dict, timeout=SEND_TIMEOUT) -> dict:
        if not self.process or self.process.returncode is not None:
            raise WhatsAppError("WhatsApp isn't connected. Connect it in Connect.")
        self.next_req += 1
        req = self.next_req
        future = asyncio.get_running_loop().create_future()
        self.waiting[req] = future
        await self._write(self.process, {**command, "req": req})
        try:
            return await asyncio.wait_for(future, timeout)
        except TimeoutError as exc:
            raise WhatsAppUncertain(
                "WhatsApp didn't answer in time. Check the chat before trying again."
            ) from exc
        finally:
            self.waiting.pop(req, None)

    # ---- what agents do ------------------------------------------------------------------

    def recent(self, chat: str = "", limit: int = 20) -> list[dict]:
        me = self.me()
        if not me:
            return []
        with self.factory() as session:
            rows = session.scalars(
                select(ResourceEvent)
                .where(
                    ResourceEvent.resource.in_((RESOURCE, SENT)),
                    ResourceEvent.account_subject == f"whatsapp:{me}",
                )
                .order_by(ResourceEvent.id.desc())
                .limit(2000)
            ).all()
        wanted = chat.strip().casefold()
        digits = re.sub(r"\D", "", chat)
        out = []
        for row in rows:
            p = row.payload
            if wanted and not (
                wanted in {p.get("chat", "").casefold(), p.get("sender", "").casefold()}
                or wanted in p.get("name", "").casefold()
                or wanted in p.get("chat_name", "").casefold()
                or (len(digits) >= 7 and digits in (p.get("phone") or ""))
            ):
                continue
            out.append({**p, "when": _when(p.get("at"))})
            if len(out) >= limit:
                break
        return out

    # ---- contacts ------------------------------------------------------------------------

    def contacts(self) -> list[dict]:
        """Everyone the person's WhatsApp knows by name: names saved on their phone, the names
        people gave themselves, groups, and anyone who wrote lately."""
        try:
            book = json.loads((self.folder / "mavo-contacts.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            book = {}
        people = {}
        for jid, c in (book if isinstance(book, dict) else {}).items():
            phone_jid = c.get("phone") or (jid if jid.endswith("@s.whatsapp.net") else "")
            chat = phone_jid or jid
            people[chat] = {
                "name": c.get("name") or "",
                "whatsapp_name": c.get("notify") or "",
                "phone": _phone(phone_jid) if phone_jid else "",
                "chat": chat,
                "group": jid.endswith("@g.us"),
            }
        for m in self.recent(limit=2000):
            chat = m.get("chat") or ""
            if not chat or m.get("from_me"):
                continue
            known = people.setdefault(
                chat,
                {"name": "", "whatsapp_name": "", "phone": m.get("phone") or "", "chat": chat,
                 "group": bool(m.get("group"))},
            )
            if m.get("group"):
                known["name"] = known["name"] or m.get("chat_name") or ""
            else:
                known["whatsapp_name"] = known["whatsapp_name"] or m.get("name") or ""
        return [p for p in people.values() if p["name"] or p["whatsapp_name"] or p["phone"]]

    def find(self, words: str) -> list[dict]:
        wanted = [w for w in words.casefold().split() if w]
        digits = re.sub(r"\D", "", words)
        found = []
        for p in self.contacts():
            names = f"{p['name']} {p['whatsapp_name']}".casefold()
            if (len(digits) >= 7 and digits in re.sub(r"\D", "", p["phone"])) or (
                wanted and all(w in names for w in wanted)
            ):
                found.append(p)
        # A name as saved first, and exact names before partial ones.
        exact = words.strip().casefold()
        found.sort(key=lambda p: (p["name"].casefold() != exact, not p["name"], p["group"]))
        return found

    def chat_for(self, to: str) -> str:
        """A number or chat id as it is; a name, the one contact it matches."""
        if "@" in to or to.isdigit():
            return to
        found = self.find(to)
        exact = [p for p in found if to.strip().casefold() in
                 {p["name"].casefold(), p["whatsapp_name"].casefold()}]
        pick = exact if len(exact) == 1 else found
        if len(pick) == 1:
            return pick[0]["chat"]
        if not pick:
            raise WhatsAppError(
                f'No WhatsApp contact matches "{to}". Find them with whatsapp.find_contact '
                "(other words, or part of the name) or by phone number in Google contacts.list, "
                "or ask the person for the number. Nothing was sent."
            )
        raise WhatsAppError(
            f'"{to}" matches more than one contact: '
            + "; ".join(f"{p['name'] or p['whatsapp_name']} {p['phone']} ({p['chat']})"
                        for p in pick[:6])
            + ". Send to the right one's chat id. Nothing was sent."
        )

    def message(self, message_id: str) -> dict | None:
        for m in self.recent(limit=2000):
            if m.get("id") == message_id:
                return m
        return None

    def file_for(self, name: str):
        import mavo.knowledge_files as knowledge_files
        from mavo.google_actions import in_workplace
        from mavo.workplace import current

        folder = knowledge_files.ACTIVE
        found = knowledge_files.find(folder, name) if folder else None
        if found is not None:
            item, path = found
            return path, item["name"]
        with self.factory() as session:
            place = in_workplace(current(session), name)
        if place is None or not place.is_file():
            raise WhatsAppError(
                f'"{name}" is not one of the saved files or a file in the workplace folder. '
                "Nothing was sent."
            )
        return place, place.name

    def _sent(self, chat: str, sent_id: str, text: str) -> None:
        """What Mavo sent, kept like what the person sends, so a later read shows it."""
        self._store({"id": sent_id, "chat": chat, "sender": "me", "name": "You", "text": text,
                     "at": int(datetime.now().timestamp() * 1000), "from_me": True,
                     "group": chat.endswith("@g.us")})

    # ---- what agents do ------------------------------------------------------------------

    async def perform(self, operation: str, arguments: dict) -> dict:
        if not self.linked():
            raise WhatsAppError("Connect WhatsApp first.")
        if operation == "whatsapp.read_messages":
            args = ReadMessages(**arguments)
            chat = args.chat
            if chat and "@" not in chat and not re.sub(r"\D", "", chat):
                try:
                    chat = self.chat_for(chat)  # "Mummy": her chat, sent and received
                except WhatsAppError:
                    pass
            messages = self.recent(chat, args.limit)
            return {
                "messages": messages,
                "text": "\n".join(
                    f"{m['when']} {m['name'] or m['phone']}"
                    + (f" in {m['chat_name']}" if m["group"] else "")
                    + f" (chat {m['chat']}, id {m['id']}): {m['text']}"
                    for m in messages
                )
                or "No WhatsApp messages yet (Mavo sees what arrived or was sent since it was "
                "linked).",
                "untrusted": True,
            }
        if operation == "whatsapp.list_chats":
            args = ListChats(**arguments)
            chats: dict[str, dict] = {}
            for m in self.recent(limit=2000):
                chats.setdefault(m["chat"], m)
                if len(chats) >= args.limit:
                    break
            names = {p["chat"]: p for p in self.contacts()}
            lines = []
            for chat, m in chats.items():
                who = names.get(chat, {})
                title = (m.get("chat_name") if m.get("group") else "") or who.get("name") or (
                    who.get("whatsapp_name") or m.get("phone") or chat)
                lines.append(f"{m['when']} {title} (chat {chat}): {m['name']}: {m['text'][:200]}")
            return {"chats": list(chats), "text": "\n".join(lines) or "No chats yet.",
                    "untrusted": True}
        if operation == "whatsapp.find_contact":
            args = FindContact(**arguments)
            found = self.find(args.words)[:15]
            return {
                "contacts": found,
                "text": "\n".join(
                    f"{p['name'] or p['whatsapp_name']}"
                    + (f" (on WhatsApp: {p['whatsapp_name']})"
                       if p["name"] and p["whatsapp_name"] and p["name"] != p["whatsapp_name"]
                       else "")
                    + (" [group]" if p["group"] else "")
                    + f" {p['phone']} chat {p['chat']}"
                    for p in found
                )
                or f'No WhatsApp contact matches "{args.words}". Try part of the name, or the '
                "Google contacts (contacts.list) for their number.",
            }
        if operation == "whatsapp.check_number":
            args = CheckNumber(**arguments)
            if self.state != "open":
                await self.start()
            try:
                result = await self._ask({"cmd": "check", "phone": args.phone})
            except WhatsAppError as exc:
                return {"on_whatsapp": False, "text": str(exc)}
            return {"on_whatsapp": True, "chat": result.get("jid"),
                    "text": f"{args.phone} is on WhatsApp: chat {result.get('jid')}"}
        if operation in {"whatsapp.send_message", "whatsapp.send_file", "whatsapp.react"}:
            if self.state != "open":
                await self.start()
        if operation == "whatsapp.send_message":
            args = SendMessage(**arguments)
            command = {"cmd": "send", "to": self.chat_for(args.to), "text": args.text}
            if args.reply_to:
                quoted = self.message(args.reply_to)
                if quoted is None:
                    raise WhatsAppError(
                        "That message id isn't one Mavo has seen: read the chat for its id. "
                        "Nothing was sent."
                    )
                command["quote"] = {
                    "id": quoted["id"], "from_me": bool(quoted.get("from_me")),
                    "participant": quoted.get("sender") if quoted.get("group") else None,
                    "text": quoted.get("text") or "",
                }
            result = await self._ask(command)
            if not result.get("id"):
                raise WhatsAppError("WhatsApp returned no message id.")
            self._sent(result.get("to") or command["to"], result["id"], args.text)
            return {"id": result["id"], "to": result.get("to"), "sent": True}
        if operation == "whatsapp.send_file":
            import mimetypes

            args = SendFile(**arguments)
            path, name = self.file_for(args.file)
            if path.stat().st_size > FILE_LIMIT:
                raise WhatsAppError("That file is over 64 MB. Nothing was sent.")
            mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
            to = self.chat_for(args.to)
            result = await self._ask(
                {"cmd": "send_file", "to": to, "path": str(path), "name": name, "mime": mime,
                 "caption": args.caption},
                timeout=120,
            )
            if not result.get("id"):
                raise WhatsAppError("WhatsApp returned no message id.")
            self._sent(result.get("to") or to, result["id"], f"[file: {name}] {args.caption}")
            return {"id": result["id"], "to": result.get("to"), "file": name, "sent": True}
        if operation == "whatsapp.react":
            args = React(**arguments)
            target = self.message(args.message_id)
            if target is None:
                raise WhatsAppError("That message id isn't one Mavo has seen: read the chat "
                                    "for its id.")
            result = await self._ask({
                "cmd": "react", "chat": target["chat"], "id": target["id"],
                "from_me": bool(target.get("from_me")),
                "participant": target.get("sender") if target.get("group") else None,
                "emoji": args.emoji,
            })
            return {"id": result.get("id") or args.message_id, "reacted": args.emoji}
        raise WhatsAppError("Unsupported WhatsApp action")


def _phone(jid) -> str:
    if not jid:
        return ""
    user = str(jid).split("@")[0].split(":")[0]
    return ("+" + user) if user.isdigit() and str(jid).endswith("@s.whatsapp.net") else user


def _when(ms) -> str:
    try:
        return datetime.fromtimestamp(int(ms) / 1000).astimezone().strftime("%d %b %H:%M")
    except (TypeError, ValueError, OSError):
        return ""


async def keep_whatsapp(whatsapp: WhatsApp) -> None:
    """While Mavo runs: a linked WhatsApp stays connected (restarted if its bridge stops)."""
    try:
        while True:
            stopped = not whatsapp.process or whatsapp.process.returncode is not None
            if whatsapp.linked() and stopped:
                try:
                    await whatsapp.start()
                except WhatsAppError as exc:
                    logger.info("WhatsApp can't start: %s", exc)
                except Exception:
                    logger.exception("WhatsApp could not start")
            await asyncio.sleep(30)
    finally:
        await whatsapp.stop()
