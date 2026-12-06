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
    """Messages that arrived lately (newest first), optionally from one chat or person."""

    operation: ClassVar[str] = "whatsapp.read_messages"
    model_config = ConfigDict(extra="forbid")
    chat: str = Field(
        default="",
        max_length=120,
        description="Optional: a name, phone number or chat id to read only that chat.",
    )
    limit: int = Field(default=20, ge=1, le=50)


class SendMessage(BaseModel):
    """A text message, sent as the person."""

    operation: ClassVar[str] = "whatsapp.send_message"
    model_config = ConfigDict(extra="forbid")
    to: str = Field(
        min_length=3,
        max_length=120,
        description="Phone number with country code (919876543210), or the chat id of a message "
        "that arrived (its 'chat' field) to reply in that chat.",
    )
    text: str = Field(min_length=1, max_length=4000)

    @field_validator("to")
    @classmethod
    def a_number_or_chat(cls, value):
        value = value.strip()
        if "@" in value:
            if not re.fullmatch(r"[\w.:-]+@(s\.whatsapp\.net|g\.us|lid)", value):
                raise ValueError("Use a phone number or a chat id from a message that arrived")
            return value
        digits = re.sub(r"[\s()+.-]", "", value)
        if not digits.isdigit() or not 7 <= len(digits) <= 15:
            raise ValueError("Give a phone number with its country code, like 919876543210")
        return digits


OPERATIONS = {
    "whatsapp.read_messages": ("Read messages", True),
    "whatsapp.send_message": ("Send message", False),
}
MODELS = {"whatsapp.read_messages": ReadMessages, "whatsapp.send_message": SendMessage}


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
                return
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
        }
        with self.factory() as session:
            session.add(
                ResourceEvent(
                    account_subject=f"whatsapp:{me}",
                    resource=RESOURCE,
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
                    ResourceEvent.resource == RESOURCE,
                    ResourceEvent.account_subject == f"whatsapp:{me}",
                )
                .order_by(ResourceEvent.id.desc())
                .limit(500)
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

    async def perform(self, operation: str, arguments: dict) -> dict:
        if not self.linked():
            raise WhatsAppError("Connect WhatsApp first.")
        if operation == "whatsapp.read_messages":
            args = ReadMessages(**arguments)
            messages = self.recent(args.chat, args.limit)
            return {
                "messages": messages,
                "text": "\n".join(
                    f"{m['when']} {m['name'] or m['phone']}"
                    + (f" in {m['chat_name']}" if m["group"] else "")
                    + f" ({m['chat']}): {m['text']}"
                    for m in messages
                )
                or "No WhatsApp messages yet.",
                "untrusted": True,
            }
        if operation == "whatsapp.send_message":
            args = SendMessage(**arguments)
            if self.state != "open":
                await self.start()
            result = await self._ask({"cmd": "send", "to": args.to, "text": args.text})
            if not result.get("id"):
                raise WhatsAppError("WhatsApp returned no message id.")
            return {"id": result["id"], "to": result.get("to"), "sent": True}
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
