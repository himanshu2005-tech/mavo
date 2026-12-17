"""Mavo on Telegram: the person's own bot, linked to their own chat.

Out: every desktop alert can go to that chat too (on the person's choice), a question with its
answers as buttons. In: "@Agent name message" talks to that agent, as its room does (same
sorting, same history, same permissions); a reply to a question answers it.

The bot token is kept encrypted with Mavo's other secrets and never shown or logged. Only the one
chat that linked itself with a one-time code is listened to: messages from anyone else who finds
the bot are ignored. Nothing here reaches Telegram except through the person's own token."""

from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import secrets
from datetime import UTC, datetime, timedelta

import httpx
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from mavo.database import (
    ActionRequest,
    CrewInstance,
    ReminderEvent,
    TaskRun,
    WorkspaceSetting,
    utcnow,
)
from mavo.telegram_commands import COMMANDS, RESERVED, help_text, pages

logger = logging.getLogger(__name__)

TOKEN_KEY = "telegram-bot"
SETTING = "telegram"
API = "https://api.telegram.org"
TOKEN = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{30,60}$")
KEEP_SENT = 400
CODE_MINUTES = 30
MAX_TRIES = 5


def fresh_code() -> dict:
    """Six digits, easy to type on a phone, good for 30 minutes."""
    return {
        "link_code": f"{secrets.randbelow(10**6):06d}",
        "code_until": (utcnow() + timedelta(minutes=CODE_MINUTES)).isoformat(),
        "tries": {},
    }


def code_alive(value: dict) -> bool:
    until = value.get("code_until")
    if not value.get("link_code") or not until:
        return False
    moment = datetime.fromisoformat(until)
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)) > utcnow()


class TelegramError(RuntimeError):
    """A plain reason, safe to show: never the token, never Telegram's raw reply."""


def command_of(name: str) -> str:
    """An agent's name as a Telegram command: "Mail Day Desk" -> "mail_day_desk"."""
    command = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:32].strip("_")
    return command if command[:1].isalpha() else ("a_" + command)[:32] if command else ""


OK_ALERT = "Approve or decline: "  # a task's change waiting for the person (action_loop.ok_words)


def ok_buttons(changes: list[tuple[str, list[dict] | None, str]]) -> list[list[dict]]:
    """Answer buttons for each waiting change: the answers it expects, or Approve and Deny; a
    command only Deny (it is approved in the app). With several waiting, each button says
    which one ("1. Approve")."""
    rows = []
    for number, (change, given, _command) in enumerate(changes, 1):
        mark = f"{number}. " if len(changes) > 1 else ""
        if given is None:
            rows.append([{"text": mark + "Deny", "callback_data": f"p:{change}:n"}])
            continue
        rows += [
            [{"text": (mark + c["say"])[:60], "callback_data": f"p:{change}:{n}"}]
            for n, c in enumerate(given[:6])
        ] or [
            [
                {"text": mark + "Approve", "callback_data": f"p:{change}:y"},
                {"text": mark + "Deny", "callback_data": f"p:{change}:n"},
            ]
        ]
    return rows


CHAT_GAP = timedelta(minutes=30)  # quiet this long, the next message starts a new chat


def chat_title(asked: str) -> str:
    """A Telegram chat's name in the app: its first message, short."""
    first = " ".join(asked.split())
    return (first[:57] + "…") if len(first) > 60 else (first or "Telegram")


def plain(text: str) -> str:
    """A report (Mavo's LaTeX or light markdown) as Telegram HTML: bold kept, lists as bullets,
    everything else as text, escaped."""
    s = (text or "").replace("\r\n", "\n")
    from mavo.report_style import without_layout

    s = re.sub(r"\\href\{([^}]*)\}\{([^}]*)\}", r"\2 (\1)", s)
    s = re.sub(r"\\(?:sub)*section\*?\{([^}]*)\}", "\u0001\\1\u0002\n", s)
    s = re.sub(r"\\(?:textbf|textit|emph|texttt)\{([^}]*)\}", "\u0001\\1\u0002", s)
    s = re.sub(r"[ \t]*\\(?:begin|end)\{[^}]*\}(?:\{[^}]*\})?[ \t]*\n?", "", s)
    s = re.sub(r"[ \t]*\\item\s*", "\n• ", s)
    s = re.sub(r"\\\\", "\n", s)
    s = without_layout(s)  # \hfill, \quad, any other command: never shown by name
    s = re.sub(r"\\([$%&#_{}])", r"\1", s)
    s = re.sub(r"\*\*([^*\n]+)\*\*", "\u0001\\1\u0002", s)
    s = re.sub(r"^\s{0,3}#{1,4}\s*(.+)$", "\u0001\\1\u0002", s, flags=re.M)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return html.escape(s).replace("\u0001", "<b>").replace("\u0002", "</b>")


class Telegram:
    def __init__(self, factory, credentials, runtime, transport=None):
        self.factory = factory
        self.credentials = credentials
        self.runtime = runtime
        self.transport = transport
        self.jobs = set()
        self.core_lock = asyncio.Lock()

    # -- saved state ----------------------------------------------------------------------------

    def state(self, session) -> dict:
        saved = session.get(WorkspaceSetting, SETTING)
        return dict(saved.value or {}) if saved else {}

    def save(self, session, value: dict) -> None:
        saved = session.get(WorkspaceSetting, SETTING)
        if saved:
            saved.value = value
        else:
            session.add(WorkspaceSetting(key=SETTING, value=value))
        session.commit()

    def status(self) -> dict:
        with self.factory() as session:
            value = self.state(session)
        bot = value.get("bot") or {}
        connected = bool(self.credentials.get(TOKEN_KEY)) and bool(bot)
        return {
            "connected": connected,
            "bot_name": bot.get("name"),
            "bot_username": bot.get("username"),
            "linked": connected and bool(value.get("chat_id")),
            "chat_name": value.get("chat_name"),
            "alerts": bool(value.get("alerts", True)),
            # The link that opens the bot with the one-time code (press Start in Telegram).
            "link_url": (
                f"https://t.me/{bot['username']}?start={value['link_code']}"
                if connected and not value.get("chat_id") and code_alive(value)
                else None
            ),
            # The same code to type on a phone, and until when it works.
            "link_code": (
                value["link_code"]
                if connected and not value.get("chat_id") and code_alive(value)
                else None
            ),
            "code_expired": connected and not value.get("chat_id") and not code_alive(value),
        }

    def new_code(self) -> dict:
        """A fresh one-time code (the last one expired, or was never seen)."""
        with self.factory() as session:
            value = self.state(session)
            if value.get("bot") and not value.get("chat_id"):
                value |= fresh_code()
                self.save(session, value)
        return self.status()

    # -- Telegram's API -------------------------------------------------------------------------

    async def call(self, method: str, timeout: float = 20, **params) -> dict:
        token = self.credentials.get(TOKEN_KEY)
        if not token:
            raise TelegramError("Connect your Telegram bot first.")
        return await self.call_with(token, method, timeout, **params)

    async def call_with(self, token: str, method: str, timeout: float = 20, **params) -> dict:
        try:
            async with httpx.AsyncClient(transport=self.transport, timeout=timeout + 10) as client:
                reply = await client.post(f"{API}/bot{token}/{method}", json=params)
            data = reply.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise TelegramError("Mavo could not reach Telegram. Check your connection.") from exc
        if not data.get("ok"):
            code = data.get("error_code")
            if code == 401:
                raise TelegramError("Telegram did not accept that bot token. Copy it again.")
            if code == 409:
                raise TelegramError("Another app is reading this bot's messages. Stop it first.")
            raise TelegramError("Telegram refused the request. Try again in a minute.")
        return data.get("result")

    async def upload(self, method: str, fields: dict, files: dict) -> dict:
        """A call with a file in it (multipart), with the same errors as call()."""
        token = self.credentials.get(TOKEN_KEY)
        if not token:
            raise TelegramError("Connect your Telegram bot first.")
        try:
            async with httpx.AsyncClient(transport=self.transport, timeout=60) as client:
                reply = await client.post(f"{API}/bot{token}/{method}", data=fields, files=files)
            data = reply.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise TelegramError("Mavo could not reach Telegram. Check your connection.") from exc
        if not data.get("ok"):
            raise TelegramError("Telegram refused the picture.")
        return data.get("result")

    async def send_photo(self, path, caption: str, **extra) -> dict | None:
        """A picture with its alert as the caption (a payment QR code, to scan from this phone).
        A caption past Telegram's 1024 characters follows as its own message."""
        chat = self.chat()
        if not chat:
            return None
        short = caption if len(caption) <= 1000 else ""
        markup = (
            {"reply_markup": json.dumps(extra["reply_markup"])} if "reply_markup" in extra else {}
        )
        try:
            sent = await self.upload(
                "sendPhoto",
                {"chat_id": str(chat), "caption": short, "parse_mode": "HTML", **markup},
                {"photo": (path.name, path.read_bytes())},
            )
        except Exception:  # noqa: BLE001 - the words still arrive
            logger.warning("Telegram could not send a picture", exc_info=True)
            return await self.send(caption, **extra)
        if not short:
            await self.send(caption, **extra)
        return sent

    async def send(self, text: str, **extra) -> dict | None:
        with self.factory() as session:
            chat = self.state(session).get("chat_id")
        if not chat:
            return None
        chunks, sent = pages(text), None
        for index, chunk in enumerate(chunks):
            sent = await self.call(
                "sendMessage",
                chat_id=chat,
                text=chunk,
                parse_mode="HTML",
                disable_web_page_preview=True,
                **(extra if index == len(chunks) - 1 else {}),
            )
        return sent

    # -- connecting -----------------------------------------------------------------------------

    async def connect(self, token: str) -> dict:
        token = (token or "").strip()
        if not TOKEN.match(token):
            raise TelegramError(
                "That does not look like a bot token. It looks like 123456789:AAE... (from "
                "BotFather)."
            )
        me = await self.call_with(token, "getMe", 10)
        for job in list(self.jobs):
            job.cancel()
        if self.jobs:
            await asyncio.gather(*list(self.jobs), return_exceptions=True)
        self.credentials.set(TOKEN_KEY, token)
        with self.factory() as session:
            self.save(
                session,
                {
                    "bot": {
                        "id": me.get("id"),
                        "name": me.get("first_name"),
                        "username": me.get("username"),
                    },
                    **fresh_code(),
                    "alerts": True,
                    "offset": 0,
                    "sent": [],
                    "waiting": [],
                    "questions": {},
                },
            )
        return self.status()

    def disconnect(self) -> None:
        for job in list(self.jobs):
            if not job.get_loop().is_closed():
                job.get_loop().call_soon_threadsafe(job.cancel)
        self.credentials.delete(TOKEN_KEY)
        with self.factory() as session:
            saved = session.get(WorkspaceSetting, SETTING)
            if saved:
                session.delete(saved)
                session.commit()

    def set_alerts(self, on: bool) -> dict:
        with self.factory() as session:
            value = self.state(session)
            value["alerts"] = bool(on)
            self.save(session, value)
        return self.status()

    # -- one round: read what came in, send what is due --------------------------------------

    async def tick(self, wait: int = 20) -> None:
        with self.factory() as session:
            offset = self.state(session).get("offset", 0)
        updates = await self.call(
            "getUpdates", timeout=wait, offset=offset, allowed_updates=["message", "callback_query"]
        )
        for update in updates or []:
            with self.factory() as session:
                value = self.state(session)
                value["offset"] = max(value.get("offset", 0), update["update_id"] + 1)
                self.save(session, value)
            try:
                await self.handle(update)
            except TelegramError:
                raise
            except Exception:  # noqa: BLE001 - one bad message never stops the bridge
                logger.warning("Telegram message not handled", exc_info=True)
        await self.deliver()
        await self.answers()
        await self.follow_tests()
        try:
            await self.sync_commands()
        except TelegramError:
            pass  # tried again next round

    async def handle(self, update: dict) -> None:
        if query := update.get("callback_query"):
            await self.choice(query)
            return
        message = update.get("message") or {}
        chat = (message.get("chat") or {}).get("id")
        text = (message.get("text") or "").strip()
        if chat and (message.get("document") or message.get("photo")):
            with self.factory() as session:
                linked = self.state(session).get("chat_id")
            if chat == linked:
                await self.save_file(message)
            return
        if not chat or not text:
            return
        with self.factory() as session:
            value = self.state(session)
        if not value.get("chat_id"):
            # Only the person holding the one-time code links their chat: sent with Start (the
            # link on the computer) or typed on the phone. A chat that keeps guessing is ignored.
            tries = dict(value.get("tries") or {})
            if tries.get(str(chat), 0) >= MAX_TRIES:
                return
            typed = re.sub(r"\D", "", text.removeprefix("/start"))
            given = text.removeprefix("/start").strip()
            alive = code_alive(value)
            if not alive or (given != value.get("link_code") and typed != value.get("link_code")):
                if given or typed:
                    tries[str(chat)] = tries.get(str(chat), 0) + 1
                    with self.factory() as session:
                        latest = self.state(session)
                        latest["tries"] = tries
                        self.save(session, latest)
                await self.call(
                    "sendMessage",
                    10,
                    chat_id=chat,
                    text=(
                        "That code has expired. In Mavo, press New code and send the new one."
                        if (given or typed) and not alive
                        else "That code is not right. Check the 6 digits in Mavo and send them."
                        if given or typed
                        else "To link this chat, send the 6-digit code shown in Mavo on your "
                        "computer (Resources, Telegram)."
                    ),
                )
                return
            # The right code, in time: this chat is the person's.
            who = message.get("from") or {}
            with self.factory() as session:
                value = self.state(session)
                value |= {
                    "chat_id": chat,
                    "chat_name": who.get("first_name") or who.get("username") or "you",
                    "linked_at": utcnow().isoformat(),
                    "link_code": None,
                    "tries": {},
                }
                self.save(session, value)
            await self.send(
                "Linked. Your Mavo alerts come here now.\n\nJust type to ask Mavo. /new starts "
                "a fresh chat, and <b>@" + html.escape(self.example_name()) + "</b> talks to "
                "one agent. /help shows the rest."
            )
            return
        if chat != value["chat_id"]:
            return  # anyone else who finds the bot is ignored
        reply_to = (message.get("reply_to_message") or {}).get("message_id")
        if reply_to and str(reply_to) in (value.get("questions") or {}):
            await self.answer_question(value["questions"][str(reply_to)], text)
            return
        if reply_to and str(reply_to) in (value.get("threads") or {}) and not text.startswith("/"):
            # A reply to one of Mavo's answers carries on that chat, however old.
            self.set_input(None, selected=None)
            self.queue_core(text, update.get("update_id"), thread=value["threads"][str(reply_to)])
            return
        word = text.split()[0].lower().split("@")[0]
        rest = text[len(text.split()[0]) :].strip()
        if word in {"/start", "/help"}:
            await self.send(help_text())
            return
        if word == "/agents":
            await self.send(self.agents_text(rest))
            return
        if word == "/cancel":
            self.set_input(None)
            await self.send("Cancelled the input prompt. Running agents are unchanged.")
            return
        if word == "/setup":
            self.set_input(None)
            await self.waiting_setups()
            return
        if word == "/delete":
            self.set_input(None)
            if not rest:
                self.set_input("delete")
                await self.send("Which agent? Send its name. /cancel to stop.\n\n" + self.agents_text())
            else:
                await self.confirm_delete(rest)
            return
        if word == "/remember":
            word = "/fact"
        if word in {"/fact", "/new", "/ask"}:
            kind = word[1:]
            self.set_input(None, selected=None)
            if not rest:
                self.set_input(kind)
                await self.send(
                    {
                        "fact": "What should I remember? Send the fact in your next message.",
                        "new": "New chat. What should Mavo do?",
                        "ask": "What would you like to ask? Send your next message.",
                    }[kind]
                    + " /cancel to stop.",
                    reply_markup={"force_reply": True, "input_field_placeholder": "Type here…"},
                )
            elif kind == "fact":
                await self.add_fact(rest)
            else:
                self.queue_core(rest, update.get("update_id"), fresh=kind == "new")
            return
        if word in {"/facts", "/forget", "/pending", "/alerts", "/status"}:
            await self.inspect_command(word, rest)
            return
        if word == "/core":
            self.set_input(None, selected=None)
            await self.send("Talking to Mavo Core. Just send your message.")
            return
        if word in {"/use", "/run", "/stop"}:
            self.set_input(None)
            if not rest:
                self.set_input(word[1:])
                await self.send(
                    "Send the agent's name next. /cancel to stop.\n\n" + self.agents_text()
                )
            else:
                await self.agent_command(word[1:], rest)
            return
        if not text.startswith(("/", "@")):
            pending = self.take_input()
            if pending:
                kind = pending["kind"]
                if kind == "fact":
                    await self.add_fact(text)
                elif kind in {"use", "run", "stop"}:
                    await self.agent_command(kind, text)
                elif kind == "delete":
                    await self.confirm_delete(text)
                else:
                    self.queue_core(text, update.get("update_id"), fresh=kind == "new")
                return
            with self.factory() as session:
                selected = self.state(session).get("selected_crew")
            crew = next((c for c in self.crews() if c.id == selected), None)
            if crew:
                await self.ask(crew, text)
                return
            from mavo.shared_memory import learn

            learned = learn(text)
            if learned:
                for fact in learned:
                    await self.add_fact(fact)
            else:
                self.queue_core(text, update.get("update_id"))
            return
        crew, rest = self.addressed(text)
        if crew is None:
            await self.send(
                "I couldn't find that command or agent. Use /help or /agents. "
                "You can also just type to talk to Mavo Core."
            )
            return
        self.set_input(None)
        if not rest:
            self.set_input(None, selected=crew.id)
            await self.send(
                f"Talking to <b>{html.escape(crew.name)}</b>. Send your message. /core to leave."
            )
            return
        await self.ask(crew, rest)

    def set_input(self, kind, *, selected=...):
        with self.factory() as session:
            value = self.state(session)
            value.pop("input", None)
            if kind:
                value["input"] = {
                    "kind": kind,
                    "until": (utcnow() + timedelta(minutes=30)).isoformat(),
                }
            if selected is not ...:
                value["selected_crew"] = selected
            self.save(session, value)

    def take_input(self):
        with self.factory() as session:
            value = self.state(session)
            pending = value.pop("input", None)
            if not pending:
                return None
            self.save(session, value)
        try:
            until = datetime.fromisoformat(pending["until"])
            if until.replace(tzinfo=until.tzinfo or UTC) > utcnow():
                return pending
        except (ValueError, TypeError, KeyError):
            pass
        return None

    def agent_aliases(self):
        """Stable disambiguation; a Crew called Help must never shadow /help."""
        from collections import Counter

        crews = self.crews()
        counts = Counter(command_of(c.name) for c in crews)
        return {
            c.id: command_of(c.name)
            if command_of(c.name)
            and command_of(c.name) not in RESERVED
            and counts[command_of(c.name)] == 1
            else (command_of(c.name) or "agent")[:19] + "_" + c.id.replace("-", "")[:12]
            for c in crews
        }

    def queue_core(self, asked, update_id=None, *, setup=False, fresh=False, thread=None):
        from uuid import NAMESPACE_URL, uuid4, uuid5

        with self.factory() as session:
            value = self.state(session)
            binding = (
                value.get("chat_id"),
                value.get("linked_at"),
                (value.get("bot") or {}).get("id"),
            )
        request_id = (
            str(uuid5(NAMESPACE_URL, f"mavo:telegram:{binding}:{update_id}"))
            if update_id is not None
            else str(uuid4())
        )

        async def work():
            async with self.core_lock:
                with self.factory() as session:
                    current = self.state(session)
                if binding != (
                    current.get("chat_id"),
                    current.get("linked_at"),
                    (current.get("bot") or {}).get("id"),
                ):
                    return
                await self.new_agent(
                    asked, request_id=request_id, setup=setup, fresh=fresh, thread=thread
                )

        job = asyncio.get_running_loop().create_task(
            work()
            if len(self.jobs) < 3
            else self.send("Core is busy with your earlier messages. Try again shortly.")
        )
        self.jobs.add(job)

        def finished(task):
            self.jobs.discard(task)
            if not task.cancelled() and task.exception():
                logger.warning("Telegram Core reply could not be delivered")

        job.add_done_callback(finished)

    def resolve_agent(self, name):
        wanted = name.strip().lstrip("@/").casefold()
        aliases = self.agent_aliases()
        matches = [
            c for c in self.crews() if wanted in {c.id.casefold(), c.name.casefold(), aliases[c.id]}
        ]
        return matches[0] if len(matches) == 1 else None

    async def agent_command(self, kind, name):
        crew = self.resolve_agent(name)
        if crew is None:
            await self.send(
                "That agent is missing or the name is ambiguous. "
                "Use its unique shortcut from /agents."
            )
            return
        if kind == "use":
            self.set_input(None, selected=crew.id)
            await self.send(f"Talking to <b>{html.escape(crew.name)}</b>. /core to leave.")
            return
        control = getattr(self.runtime, "control_crew", None)
        if control is None:
            await self.send("Mavo is starting. Try again shortly.")
            return
        try:
            await control(crew.id, kind)
        except Exception as exc:  # noqa: BLE001 - existing API policy failures are human-readable
            await self.send(
                html.escape(
                    str(
                        getattr(exc, "detail", None)
                        or "Could not change this agent. Check it in Mavo."
                    )
                )
            )
            return
        await self.send(
            f"<b>{html.escape(crew.name)}</b> — "
            + (
                "stopped."
                if kind == "stop"
                else "queued to run now, under its saved access and limits."
            )
        )

    async def inspect_command(self, command, argument):
        from mavo.shared_memory import _save, facts

        with self.factory() as session:
            if command == "/facts":
                items = [f for f in reversed(facts(session)) if not f.get("private_crew_id")]
                page = max(1, int(argument)) if argument.isdigit() else 1
                start = (page - 1) * 15
                text = (
                    "<b>Knowledge</b>\n"
                    + "\n".join(
                        f"<code>{f['id'][:8]}</code> {html.escape(f['text'])}"
                        for f in items[start : start + 15]
                    )
                    if items
                    else "No facts saved yet. Use /fact."
                )
                if len(items) > start + 15:
                    text += f"\n/facts {page + 1} for more"
            elif command == "/forget":
                items = facts(session)
                matches = [
                    f
                    for f in items
                    if argument
                    and len(argument) >= 8
                    and f["id"].startswith(argument)
                    and not f.get("private_crew_id")
                ]
                if len(matches) == 1:
                    _save(session, [f for f in items if f["id"] != matches[0]["id"]])
                    session.commit()
                    text = "Removed that fact from Knowledge."
                else:
                    text = "Use /forget followed by one fact ID from /facts. Nothing was removed."
            elif command == "/alerts":
                if argument.lower() not in {"on", "off"}:
                    text = "Use /alerts on or /alerts off. This changes Telegram delivery only."
                else:
                    self.set_alerts(argument.lower() == "on")
                    text = (
                        "Telegram alerts " + argument.lower() + ". Desktop settings are unchanged."
                    )
            elif command == "/pending":
                events = session.scalars(
                    select(ReminderEvent)
                    .where(
                        ReminderEvent.status == "pending",
                        ReminderEvent.kind.in_(["question", "approval", "permission"]),
                    )
                    .order_by(ReminderEvent.created_at.desc())
                    .limit(20)
                ).all()
                from mavo.reminders import from_removed_agent

                text = (
                    "\n\n".join(
                        f"<b>{html.escape(e.crew_name)}</b>\n{plain(e.message[:700])}"
                        for e in events
                        if not from_removed_agent(session, e)
                    )
                    or "Nothing is waiting for you."
                )
                if events:
                    text += "\n\nAnswer the original alert's buttons, or open Mavo to review it."
            else:
                crews = [self.resolve_agent(argument)] if argument else self.crews()[:20]
                text = (
                    "\n".join(
                        f"<b>{html.escape(c.name)}</b>: "
                        + (str(c.runtime_state or "waiting") if c.is_running else "stopped")
                        + (
                            " · " + html.escape(c.last_runtime_error[:180])
                            if c.last_runtime_error
                            else ""
                        )
                        for c in crews
                        if c
                    )
                    or "No matching agent. Use /agents."
                )
        await self.send(text)

    # -- talking to an agent ----------------------------------------------------------------------

    def crews(self) -> list[CrewInstance]:
        with self.factory() as session:
            return list(
                session.scalars(
                    select(CrewInstance).where(
                        CrewInstance.hidden.is_(False),
                        CrewInstance.status.not_in(["draft", "deleted"]),
                    )
                )
            )

    def example_name(self) -> str:
        crews = self.crews()
        return crews[0].name if crews else "Agent name"

    def agents_text(self, page="") -> str:
        crews = self.crews()
        if not crews:
            return "You have no agents yet. Use /new and describe what you need."
        number = max(1, int(page)) if str(page).isdigit() else 1
        start = (number - 1) * 20
        aliases = self.agent_aliases()
        return (
            "Your agents (type / to pick one):\n"
            + "\n".join(
                f"• /{aliases[c.id]}  {html.escape(c.name)}" for c in crews[start : start + 20]
            )
            + (f"\n/agents {number + 1} for more" if len(crews) > start + 20 else "")
            + "\n\n/help for all commands · /core to talk to Mavo"
        )

    def addressed(self, text: str) -> tuple[CrewInstance | None, str]:
        """ "@Momentum Spark give me a quote", "@MomentumSpark …", "@momentum_spark …", or its
        command "/momentum_spark …": the agent whose name the message starts with (the longest
        that fits), and the rest."""
        if text.startswith("/"):
            head, _, rest = text[1:].partition(" ")
            wanted = head.split("@")[0].lower()
            aliases = self.agent_aliases()
            for crew in self.crews():
                if aliases[crew.id] == wanted:
                    return crew, rest.strip()
            return None, text
        if not text.startswith("@"):
            return None, text
        body = text[1:]
        squash = lambda s: re.sub(r"[\s_-]+", "", s).casefold()  # noqa: E731
        best, rest, best_length, ambiguous = None, "", 0, False
        for crew in self.crews():
            name = crew.name.strip()
            for form in {name, name.replace(" ", ""), name.replace(" ", "_"), squash(name)}:
                if body.casefold().startswith(form.casefold()) and (
                    len(body) == len(form) or body[len(form)] in " ,:-\n\t"
                ):
                    if len(form) > best_length:
                        best, rest, best_length = crew, body[len(form) :], len(form)
                        ambiguous = False
                    elif len(form) == best_length and best and best.id != crew.id:
                        ambiguous = True
        if ambiguous:
            return None, text
        if best is None:
            head = body.split()[0] if body.split() else ""
            matches = [c for c in self.crews() if squash(c.name).startswith(squash(head))]
            if head and len(matches) == 1:
                best, rest = matches[0], body[len(head) :]
        return best, rest.strip(" ,:-\n")

    async def sync_commands(self) -> None:
        """The "/" menu: Mavo's everyday commands (telegram_commands.COMMANDS)."""
        chat = self.chat()
        if not chat:
            return
        # The menu stays the few everyday commands: with one entry per agent it ran long.
        # Agents' shortcuts still work typed, and /agents lists them.
        commands = [
            {"command": name, "description": description} for name, description, _ in COMMANDS
        ]
        with self.factory() as session:
            value = self.state(session)
            if value.get("commands") == commands and value.get("commands_scope") == chat:
                return
        if value.get("commands_scope") is None:
            # Older versions published Crew names in the bot's global command list.
            await self.call("setMyCommands", 10, commands=[], scope={"type": "default"})
        await self.call(
            "setMyCommands", 10, commands=commands, scope={"type": "chat", "chat_id": chat}
        )
        with self.factory() as session:
            value = self.state(session)
            value["commands"] = commands
            value["commands_scope"] = chat
            self.save(session, value)

    async def add_fact(self, text: str) -> None:
        """ "/fact My LinkedIn is linkedin.com/in/..." kept in Knowledge, as typing it there."""
        from mavo.shared_memory import add_fact, secret

        if len(text) < 2 or len(text) > 400:
            self.set_input("fact")
            await self.send("Send a fact between 2 and 400 characters. /cancel to stop.")
            return
        if secret(text):
            await self.send(
                "That looks like a password, code or card number. Mavo never keeps those as facts."
            )
            return
        with self.factory() as session:
            kept = add_fact(session, text, source="Telegram")
            session.commit()
        await self.send(
            "Kept in Knowledge. All your agents know it now." if kept else "Mavo already knew that."
        )

    async def save_file(self, message: dict) -> None:
        """A file or photo sent to the chat, saved in Knowledge; its caption says what it is
        ("my resume"), as the note beside a file on the Knowledge page."""
        import mavo.knowledge_files as knowledge_files

        document = message.get("document") or {}
        photos = message.get("photo") or []
        found = document or (photos[-1] if photos else {})
        name = document.get("file_name") or f"photo-{utcnow():%Y%m%d-%H%M%S}.jpg"
        if not found.get("file_id") or knowledge_files.ACTIVE is None:
            return
        if int(found.get("file_size") or 0) > knowledge_files.MAX_BYTES:
            await self.send("That file is over 15 MB, so it was not saved.")
            return
        try:
            info = await self.call("getFile", 20, file_id=found["file_id"])
            token = self.credentials.get(TOKEN_KEY)
            async with httpx.AsyncClient(transport=self.transport, timeout=60) as client:
                got = await client.get(f"{API}/file/bot{token}/{info['file_path']}")
            got.raise_for_status()
            item = knowledge_files.add(knowledge_files.ACTIVE, name, got.content)
            caption = (message.get("caption") or "").strip()
            if caption:
                knowledge_files.describe(knowledge_files.ACTIVE, item["id"], caption)
        except ValueError as exc:  # a kind Mavo does not keep, or too many files
            await self.send(html.escape(str(exc)))
            return
        except (httpx.HTTPError, KeyError, TypeError):
            await self.send("The file could not be fetched from Telegram. Send it again.")
            return
        said = f" as <i>{html.escape(caption)}</i>" if caption else ""
        await self.send(
            f"Saved <b>{html.escape(item['name'])}</b> in Knowledge{said}. Your agents can use "
            "it now." + ("" if caption else " Add a caption next time to say what it is.")
        )

    async def new_agent(
        self, asked: str, *, request_id=None, setup=True, fresh=False, thread=None
    ) -> None:
        """ "/new watch my inbox and ...": Mavo Core designs the agent, as in the app's chat; its
        setup waits in the app, where its switches are checked and it is turned on."""
        from uuid import uuid4

        from mavo.schemas import CoordinatorRequest

        planner = getattr(self.runtime, "planner", None)
        if planner is None:
            await self.send("Mavo is starting. Try again in a moment.")
            return
        await self.call("sendChatAction", 10, chat_id=self.chat(), action="typing")
        started = utcnow()
        try:
            from mavo.database import Conversation, CoordinatorSession

            with self.factory() as session:
                value = self.state(session)
                # Which chat: the one replied to, else the current one while the person keeps
                # talking; /new or a quiet half hour starts another. Every request went into
                # one endless "Telegram" chat, mixing unrelated tasks.
                last = value.get("core_at")
                quiet = not last or utcnow() - datetime.fromisoformat(last) > CHAT_GAP
                chosen = thread or (
                    None if fresh or quiet else value.get("core_session")
                )
                current = session.get(CoordinatorSession, chosen) if chosen else None
                if current is None or not session.get(Conversation, current.conversation_id):
                    conversation = Conversation(title=chat_title(asked))
                    session.add(conversation)
                    session.flush()
                    current = CoordinatorSession(
                        id=str(uuid4()), conversation_id=conversation.id, messages=[]
                    )
                    session.add(current)
                value["core_session"] = current.id
                value["core_at"] = utcnow().isoformat()
                self.save(session, value)
                session_id, conversation_id = current.id, current.conversation_id
            result = await planner.turn(
                CoordinatorRequest(
                    message=asked[:8000],
                    request_id=request_id or str(uuid4()),
                    session_id=session_id,
                    conversation_id=conversation_id,
                )
            )
        except Exception as exc:  # noqa: BLE001 - said plainly, in the chat
            from mavo.model_router import ModelProviderError

            detail = getattr(exc, "detail", None) or (
                str(exc)
                if isinstance(exc, ModelProviderError)
                else "Mavo Core could not answer. Check its connection in Mavo, then try again."
            )
            await self.send("<b>Mavo</b>\n" + html.escape(str(detail)[:300]))
            return
        reply = str((result or {}).get("reply") or "").strip()
        said = await self.send("<b>Mavo</b>\n" + plain(reply or "I've started setting that up."))
        if said and said.get("message_id"):
            with self.factory() as session:
                value = self.state(session)
                threads = dict(value.get("threads") or {})
                threads[str(said["message_id"])] = session_id
                value["threads"] = dict(list(threads.items())[-200:])
                self.save(session, value)
        draft = (result or {}).get("draft_id") or ((result or {}).get("draft") or {}).get("id")
        if draft:
            await self.setup_card(draft)
        await self.offer_changes(conversation_id, started)

    async def ask(self, crew: CrewInstance, text: str) -> None:
        from mavo.crew_ask import AskCrew

        ask = getattr(self.runtime, "ask_crew", None)
        if ask is None:
            await self.send("Mavo is starting. Try again in a moment.")
            return
        await self.call("sendChatAction", 10, chat_id=self.chat(), action="typing")
        try:
            item = await ask(crew.id, AskCrew(question=text[:1000]))
        except Exception as exc:  # noqa: BLE001 - said plainly, in the chat
            detail = getattr(exc, "detail", None) or "It could not answer that. Ask again."
            await self.send(f"<b>{html.escape(crew.name)}</b>\n{html.escape(str(detail))}")
            return
        head = f"<b>{html.escape(crew.name)}</b>\n"
        if item.get("answer"):
            await self.send(head + plain(item["answer"]))
        if item.get("kind") == "update" and item.get("update_id"):
            await self.update_card(crew, item["update_id"])
        if item.get("kind") == "beyond" and item.get("prompt"):
            await self.send(
                "To get this done, ask Mavo in the app:\n" + html.escape(item["prompt"])
            )
        if item.get("pending"):
            if not item.get("answer"):
                await self.send(head + "Working on it…")
            with self.factory() as session:
                value = self.state(session)
                value["waiting"] = [*value.get("waiting", []), {"crew": crew.id, "id": item["id"]}]
                self.save(session, value)

    async def answers(self) -> None:
        """Answers that took a while (a fresh look at the inbox) follow when they are ready."""
        listing = getattr(self.runtime, "ask_items", None)
        with self.factory() as session:
            waiting = list(self.state(session).get("waiting") or [])
        if not waiting or listing is None:
            return
        still = []
        for wait in waiting:
            try:
                items = listing(wait["crew"])
            except Exception:  # noqa: BLE001 - its agent was removed
                continue
            item = next((i for i in items if i["id"] == wait["id"]), None)
            if item is None:
                continue
            if item.get("pending"):
                still.append(wait)
                continue
            crew = next((c for c in self.crews() if c.id == wait["crew"]), None)
            await self.send(
                f"<b>{html.escape(crew.name if crew else 'Agent')}</b>\n"
                + plain(item.get("answer") or "")
            )
        with self.factory() as session:
            value = self.state(session)
            value["waiting"] = still
            self.save(session, value)

    def chat(self):
        with self.factory() as session:
            return self.state(session).get("chat_id")

    # -- alerts ---------------------------------------------------------------------------------

    async def deliver(self) -> None:
        """Desktop alerts since the chat was linked, once each: every one when the person turned
        that on, else those of the agents they asked to send to Telegram."""
        with self.factory() as session:
            value = self.state(session)
            if not value.get("chat_id"):
                return
            everything = bool(value.get("alerts", True))
            chosen = {
                c.id
                for c in session.scalars(select(CrewInstance))
                if ((c.configuration_plan or {}).get("draft") or {}).get("requested_telegram")
            }
            if not everything and not chosen:
                return
            from mavo.reminders import create_due_reminders

            create_due_reminders(session)  # daily reminders fall due here as on the desktop
            since = datetime.fromisoformat(value["linked_at"])
            sent = set(value.get("sent") or [])
            due = [
                e
                for e in session.scalars(
                    select(ReminderEvent)
                    .where(ReminderEvent.scheduled_for <= utcnow())
                    .order_by(ReminderEvent.scheduled_for)
                )
                if e.id not in sent
                and (e.created_at.replace(tzinfo=e.created_at.tzinfo or UTC) >= since)
                and e.status != "cancelled"
                and (everything or e.crew_id in chosen)
            ][:10]
            choices = {}
            permissions = {}
            asking: dict[str, list[tuple[str, list[dict]]]] = {}
            for event in due:
                if event.kind == "crew_update" and event.message.startswith(OK_ALERT):
                    # A task's change waiting for the person's OK. Its alert names no change, so
                    # the run says which still wait, as on the desktop card; one already
                    # answered is not sent at all.
                    from mavo.google_actions import NEEDS_APPROVAL, choices_for
                    from mavo.tasks import waiting_of

                    run = session.get(TaskRun, event.task_run_id or "")
                    asking[event.id] = []
                    for change in waiting_of(session, run):
                        row = session.get(ActionRequest, change)
                        if row.operation == "terminal.run" or row.operation in NEEDS_APPROVAL:
                            # Approved in the app, where its exact text is read: here it shows,
                            # and can be denied.
                            said = str((row.arguments or {}).get("shell") or "")[:600]
                            asking[event.id].append((change, None, said))
                        else:
                            asking[event.id].append((change, choices_for(session, row), ""))
                if event.kind == "permission":
                    from mavo.database import ConversationEvent

                    request = session.scalar(
                        select(ConversationEvent).where(
                            ConversationEvent.id == (event.task_step_id or "")[11:]
                        )
                    )
                    if (
                        request
                        and request.kind == "permission_request"
                        and request.status == "pending"
                        and event.status == "pending"
                    ):
                        permissions[event.id] = (
                            request.id,
                            request.revision,
                            request.payload["capability"],
                        )
                if event.kind == "question":
                    crew = session.get(CrewInstance, event.crew_id)
                    asks = ((crew.observation or {}).get("desk_asks") or {}) if crew else {}
                    choices[event.id] = list((asks.get(event.id) or {}).get("choices") or [])
        for event in due:
            if event.kind == "permission" and event.id not in permissions:
                continue
            if event.id in asking and not asking[event.id]:
                await self.skip(event.id)  # answered already, here or on the desktop
                continue
            from mavo.reminders import log_in_words

            said = log_in_words(event.message)  # an agent's step log, in words
            text = f"<b>{html.escape(event.crew_name)}</b>\n" + (
                html.escape(said) if said is not None else plain(event.message)
            )
            extra = {}
            if event.kind == "permission":
                request_id, revision, cap = permissions[event.id]
                text += "\n\n" + html.escape(cap["capability"])
                for name, values in cap.get("scope", {}).items():
                    text += "\n" + html.escape(name + ": " + ", ".join(values))
                text += (
                    "\nUntil revoked for this Crew. "
                    "Specific dangerous actions still need their own approval."
                )
                if cap.get("setup") == "grant" and not cap.get("operation"):
                    extra["reply_markup"] = {
                        "inline_keyboard": [
                            [
                                {
                                    "text": "Allow this access",
                                    "callback_data": f"g:{request_id}:{revision}:y",
                                },
                                {
                                    "text": "Decline",
                                    "callback_data": f"g:{request_id}:{revision}:n",
                                },
                            ]
                        ]
                    }
                else:
                    text += "\nReview this exact access in Mavo's Crew chat or desktop alert."
            if event.kind == "question":
                buttons = [
                    [{"text": c[:60], "callback_data": f"a:{event.id}:{n}"}]
                    for n, c in enumerate(choices.get(event.id, [])[:6])
                ]
                text += "\n\n<i>Reply to this message to answer in your own words.</i>"
                if buttons:
                    extra["reply_markup"] = {"inline_keyboard": buttons}
            step = event.task_step_id or ""
            change = step[7:] if step.startswith("action:") else ""
            if event.kind == "approval" and change:
                # Answered right here, as on the desktop alert: the answers the agent expects,
                # or Approve and Deny when it gave none.
                from mavo.google_actions import choices_for

                with self.factory() as session:
                    given = choices_for(session, session.get(ActionRequest, change))
                rows = [
                    [{"text": c["say"][:60], "callback_data": f"p:{change}:{n}"}]
                    for n, c in enumerate(given)
                ] or [
                    [
                        {"text": "Approve", "callback_data": f"p:{change}:y"},
                        {"text": "Deny", "callback_data": f"p:{change}:n"},
                    ]
                ]
                extra["reply_markup"] = {"inline_keyboard": rows}
            for _change, _given, command in asking.get(event.id, []):
                if command:
                    text += f"\n\n<code>{html.escape(command)}</code>"
                text += (
                    "\n<i>Approve commands in the Mavo app, where the whole command shows.</i>"
                    if _given is None
                    else ""
                )
            if asking.get(event.id):
                extra["reply_markup"] = {"inline_keyboard": ok_buttons(asking[event.id])}
            with self.factory() as session:
                from mavo.reminders import picture_of

                picture = picture_of(session, event.message)
            sent_message = (
                await self.send_photo(
                    picture, re.sub(r"\n*Picture: [^\n]*\s*$", "", text), **extra
                )
                if picture
                else await self.send(text, **extra)
            )
            with self.factory() as session:
                value = self.state(session)
                value["sent"] = [*value.get("sent", []), event.id][-KEEP_SENT:]
                if event.kind == "question" and sent_message:
                    questions = dict(value.get("questions") or {})
                    questions[str(sent_message.get("message_id"))] = event.id
                    value["questions"] = dict(list(questions.items())[-50:])
                self.save(session, value)

    async def skip(self, event_id: str) -> None:
        with self.factory() as session:
            value = self.state(session)
            value["sent"] = [*value.get("sent", []), event_id][-KEEP_SENT:]
            self.save(session, value)

    async def choice(self, query: dict) -> None:
        data = str(query.get("data") or "")
        with self.factory() as session:
            chat = self.state(session).get("chat_id")
        if ((query.get("message") or {}).get("chat") or {}).get("id") != chat:
            return
        await self.call("answerCallbackQuery", 10, callback_query_id=query["id"])
        grant = re.fullmatch(r"g:([0-9a-f-]{36}):(\d{1,8}):([yn])", data)
        if grant:
            from fastapi import HTTPException

            from mavo.database import ConversationEvent
            from mavo.orchestration import EventAnswer

            handler = getattr(self.runtime, "answer_event", None)
            with self.factory() as session:
                request = session.scalar(
                    select(ConversationEvent).where(ConversationEvent.id == grant[1])
                )
                cap = (request.payload or {}).get("capability", {}) if request else {}
                valid = (
                    request
                    and request.kind == "permission_request"
                    and cap.get("setup") == "grant"
                    and not cap.get("operation")
                )
            if not handler or not valid:
                await self.send("Review this access request in Mavo.")
                return
            try:
                await handler(
                    grant[1],
                    EventAnswer(
                        revision=int(grant[2]), decision="grant" if grant[3] == "y" else "decline"
                    ),
                )
                await self.send(
                    "Access saved. The Crew will recheck before continuing."
                    if grant[3] == "y"
                    else "Access declined. Nothing was granted."
                )
            except HTTPException as exc:
                await self.send(html.escape(str(exc.detail)))
            return
        if await self.phone_choice(data):
            return
        held = re.fullmatch(r"p:([0-9a-f-]{36}):([yn]|\d)", data)
        if held:
            # An answer to a change waiting for the person's OK: the app's own checks.
            from mavo.google_actions import answer_waiting, approve_waiting, deny_waiting

            actions = getattr(self.runtime, "actions", None)
            if actions is not None:
                if held[2].isdigit():
                    said = answer_waiting(actions, held[1], int(held[2]))
                else:
                    said = (approve_waiting if held[2] == "y" else deny_waiting)(actions, held[1])
                await self.send(html.escape(said))
            return
        found = re.fullmatch(r"a:([0-9a-f-]{36}):(\d+)", data)
        if not found:
            return
        with self.factory() as session:
            event = session.get(ReminderEvent, found[1])
            crew = session.get(CrewInstance, event.crew_id) if event else None
            asks = ((crew.observation or {}).get("desk_asks") or {}) if crew else {}
            options = list((asks.get(found[1]) or {}).get("choices") or [])
        index = int(found[2])
        if index < len(options):
            await self.answer_question(found[1], options[index])

    # -- doing it all from the phone: setup, changes, delete -----------------------------------

    def token_for(self, payload: str) -> str:
        """Telegram's buttons carry at most 64 bytes: a longer choice is kept here, by a short
        token, for the button to name."""
        token = secrets.token_hex(4)
        with self.factory() as session:
            value = self.state(session)
            kept = dict(value.get("choices") or {})
            kept[token] = payload
            value["choices"] = dict(list(kept.items())[-50:])
            self.save(session, value)
        return token

    def setup_text(self, crew_id: str) -> str | None:
        """What a draft will read and do, in full, for the person to allow on the phone. None
        while it still has questions (Core asked them in its reply) or is not a draft. The same
        summary the desktop overlay shows (crew_planner.setup_summary)."""
        from mavo.crew_planner import setup_summary

        planner = getattr(self.runtime, "planner", None)
        if planner is None:
            return None
        with self.factory() as session:
            crew = session.get(CrewInstance, crew_id)
            if not crew or crew.hidden:
                return None
            info = setup_summary(planner, crew)
        if info["status"] != "draft" or not info["ready"]:
            return None
        lines = [f"<b>New agent: {html.escape(info['name'])}</b>", plain(info["job"][:700])]
        if info["reads"]:
            lines += ["", "<b>It will read</b>", *("• " + html.escape(x) for x in info["reads"])]
        if info["does"]:
            lines += ["", "<b>It may do</b>", *("• " + html.escape(x) for x in info["does"])]
        lines += [
            "",
            "Allow all turns it on with exactly this. Test it first runs it once and tells you "
            "how it went.",
        ]
        return "\n".join(lines)

    async def setup_card(self, crew_id: str) -> bool:
        text = self.setup_text(crew_id)
        if text is None:
            return False
        await self.send(
            text,
            reply_markup={
                "inline_keyboard": [
                    [
                        {"text": "Allow all and turn on", "callback_data": f"s:{crew_id}:on"},
                        {"text": "Test it first", "callback_data": f"s:{crew_id}:test"},
                    ],
                    [{"text": "Not now", "callback_data": f"s:{crew_id}:no"}],
                ]
            },
        )
        return True

    async def waiting_setups(self) -> None:
        with self.factory() as session:
            drafts = [
                c.id
                for c in session.scalars(
                    select(CrewInstance).where(
                        CrewInstance.status == "draft", CrewInstance.hidden.is_(False)
                    )
                )
            ]
        shown = 0
        for crew_id in drafts[:5]:
            shown += await self.setup_card(crew_id)
        if not shown:
            await self.send(
                "No agent is waiting to be turned on."
                + (" Some still have questions: answer them in your chat with Mavo." if drafts else "")
                + " /new makes one."
            )

    async def offer_changes(self, conversation_id: str, since) -> None:
        """Changes Mavo Core proposed to an existing agent in this turn, with Apply."""
        from mavo.configuration import view
        from mavo.database import ConfigurationEdit, ConversationEvent

        with self.factory() as session:
            ids = [
                e.source_key.split(":", 1)[1]
                for e in session.scalars(
                    select(ConversationEvent).where(
                        ConversationEvent.conversation_id == conversation_id,
                        ConversationEvent.source_key.like("config-proposal:%"),
                    )
                )
            ]
            edits = []
            for edit_id in ids:
                edit = session.get(ConfigurationEdit, edit_id)
                made = edit.created_at.replace(tzinfo=edit.created_at.tzinfo or UTC) if edit else None
                if edit and edit.status == "proposed" and made and made >= since:
                    crew = session.get(CrewInstance, edit.crew_id) if edit.crew_id else None
                    edits.append((edit.id, crew.name if crew else "All agents", view(edit)["diff"]))
        for edit_id, name, diff in edits:
            lines = [f"<b>Change {html.escape(name)}</b>"]
            for d in diff:
                after = d["after"] if not isinstance(d["after"], (dict, list)) else "updated"
                lines.append(f"• {html.escape(str(d['label']))}: {plain(str(after))[:300]}")
            await self.send(
                "\n".join(lines),
                reply_markup={
                    "inline_keyboard": [
                        [
                            {"text": "Apply", "callback_data": f"c:{edit_id}:y"},
                            {"text": "Not now", "callback_data": f"c:{edit_id}:n"},
                        ]
                    ]
                },
            )

    async def update_card(self, crew: CrewInstance, identifier: str) -> None:
        """An agent asked to change itself (you told it to work differently): what the change
        needs, with Apply, as its room's review."""
        describe = getattr(self.runtime, "describe_update", None)
        if describe is None:
            return
        try:
            info = describe(crew.id, identifier)
        except Exception:  # noqa: BLE001 - gone or replaced: nothing to offer
            return
        needs = [r["label"] for r in info.get("required", []) if not r.get("granted")]
        does = [a["label"] for a in info.get("actions", []) if not (a.get("rule") or {}).get("enabled")]
        lines = [f"<b>Update {html.escape(crew.name)}?</b>"]
        if needs:
            lines += ["It will also read:", *("• " + html.escape(x) for x in needs)]
        if does:
            lines += ["It may also:", *("• " + html.escape(x) for x in does)]
        token = self.token_for(f"{crew.id}|{identifier}")
        await self.send(
            "\n".join(lines),
            reply_markup={
                "inline_keyboard": [
                    [
                        {"text": "Apply", "callback_data": f"u:{token}:y"},
                        {"text": "Not now", "callback_data": f"u:{token}:n"},
                    ]
                ]
            },
        )

    async def confirm_delete(self, name: str) -> None:
        crew = self.resolve_agent(name)
        if crew is None:
            await self.send("That agent is missing or the name is ambiguous. Use /agents.")
            return
        await self.send(
            f"Delete <b>{html.escape(crew.name)}</b>? It stops for good and its settings go. "
            "Its chats stay until you delete them in Mavo.",
            reply_markup={
                "inline_keyboard": [
                    [
                        {"text": "Delete it", "callback_data": f"d:{crew.id}:y"},
                        {"text": "Keep it", "callback_data": f"d:{crew.id}:n"},
                    ]
                ]
            },
        )

    async def phone_choice(self, data: str) -> bool:
        """Setup, change, update and delete buttons. True when the button was one of these."""
        setup = re.fullmatch(r"s:([0-9a-f-]{36}):(on|test|no)", data)
        if setup:
            crew_id, how = setup[1], setup[2]
            if how == "no":
                await self.send("It waits in Mavo. /setup shows it again.")
                return True
            turn_on = getattr(self.runtime, "setup_crew", None)
            if turn_on is None:
                await self.send("Mavo is starting. Try again shortly.")
                return True
            try:
                done = await turn_on(crew_id, test=how == "test")
            except Exception as exc:  # noqa: BLE001 - the app's own checks, said plainly
                await self.send(html.escape(str(getattr(exc, "detail", None) or "Could not turn it on. Check it in Mavo.")))
                return True
            name = html.escape(done["name"])
            if how == "test" and (done["first_run"] or {}).get("status") == "running":
                with self.factory() as session:
                    value = self.state(session)
                    value["testing"] = [*value.get("testing", []), crew_id][-10:]
                    self.save(session, value)
                await self.send(f"Testing <b>{name}</b> now. I'll tell you how it went.")
            elif done["running"]:
                await self.send(f"<b>{name}</b> is on.")
            else:
                await self.send(self.test_words(done["name"], done["first_run"]))
            await self.sync_commands()
            return True
        change = re.fullmatch(r"c:([0-9a-f-]{36}):([yn])", data)
        if change:
            if change[2] == "n":
                await self.send("Left as it is. You can still apply it in Mavo.")
                return True
            from mavo.configuration import apply_edit
            from mavo.database import ConfigurationEdit

            with self.factory() as session:
                edit = session.get(ConfigurationEdit, change[1])
                try:
                    if edit is None:
                        raise ValueError("That change is gone.")
                    apply_edit(session, edit)
                    session.commit()
                    said = "Changed. It takes effect from its next run."
                except ValueError as exc:
                    said = str(exc)
            await self.send(html.escape(said))
            return True
        update = re.fullmatch(r"u:([0-9a-f]{8}):([yn])", data)
        if update:
            with self.factory() as session:
                kept = (self.state(session).get("choices") or {}).get(update[1])
            if not kept or update[2] == "n":
                await self.send("Left as it is." if kept else "That update is no longer current.")
                return True
            crew_id, identifier = kept.split("|", 1)
            approve = getattr(self.runtime, "approve_update", None)
            try:
                approve(crew_id, identifier)
                await self.send("Updated. It works the new way from its next run.")
            except Exception as exc:  # noqa: BLE001
                await self.send(html.escape(str(getattr(exc, "detail", None) or "Could not update it. Check it in Mavo.")))
            return True
        delete = re.fullmatch(r"d:([0-9a-f-]{36}):([yn])", data)
        if delete:
            if delete[2] == "n":
                await self.send("Kept.")
                return True
            remove = getattr(self.runtime, "delete_crew", None)
            with self.factory() as session:
                crew = session.get(CrewInstance, delete[1])
                name = crew.name if crew else None
            if remove is None or name is None:
                await self.send("That agent is already gone.")
                return True
            try:
                remove(delete[1])
            except Exception as exc:  # noqa: BLE001
                await self.send(html.escape(str(getattr(exc, "detail", None) or "Could not delete it.")))
                return True
            await self.send(f"Deleted <b>{html.escape(name)}</b>.")
            await self.sync_commands()
            return True
        return False

    @staticmethod
    def test_words(name: str, first_run: dict) -> str:
        status = (first_run or {}).get("status")
        why = first_run.get("summary") or first_run.get("error") or first_run.get("reason") or ""
        if status == "passed":
            return f"<b>{html.escape(name)}</b> passed its test and is on."
        if status in {"failed", "error"}:
            return (
                f"<b>{html.escape(name)}</b>'s test didn't pass"
                + (f": {plain(str(why))[:400]}" if why else ".")
                + " Tell Mavo what to change, or open it in Mavo."
            )
        return f"<b>{html.escape(name)}</b>: test {html.escape(str(status or 'finished'))}." + (
            f" {plain(str(why))[:300]}" if why else ""
        )

    async def follow_tests(self) -> None:
        """Agents tested from the phone: how each test went, once it has."""
        with self.factory() as session:
            testing = list(self.state(session).get("testing") or [])
        if not testing:
            return
        still = []
        for crew_id in testing:
            with self.factory() as session:
                crew = session.get(CrewInstance, crew_id)
                if crew is None:
                    continue
                first_run = dict((crew.configuration_plan or {}).get("first_run") or {})
                name, running = crew.name, bool(crew.is_running)
            if first_run.get("status") == "running":
                still.append(crew_id)
                continue
            await self.send(
                f"<b>{html.escape(name)}</b> passed its test and is on."
                if running
                else self.test_words(name, first_run)
            )
        with self.factory() as session:
            value = self.state(session)
            value["testing"] = still
            self.save(session, value)

    async def answer_question(self, reminder_id: str, answer: str) -> None:
        from mavo.reminders import answer_question

        with self.factory() as session:
            problem = answer_question(session, reminder_id, answer)
        await self.send(
            html.escape(problem[1])
            if problem
            else "Answer saved. The Crew will use it when it continues."
        )


async def keep_telegram(bridge: Telegram) -> None:
    """Runs while Mavo runs: reads the linked chat and sends what is due. Quiet when no bot is
    connected; backs off when Telegram cannot be reached."""
    pause = 2
    while True:
        try:
            if bridge.credentials.get("telegram-bot"):
                await bridge.tick()
                pause = 2
            else:
                await asyncio.sleep(5)
        except asyncio.CancelledError:
            raise
        except TelegramError as exc:
            logger.info("Telegram: %s", exc)
            await asyncio.sleep(pause)
            pause = min(pause * 2, 120)
        except Exception:  # noqa: BLE001 - the bridge keeps going
            logger.warning("Telegram round failed", exc_info=True)
            await asyncio.sleep(pause)
            pause = min(pause * 2, 120)


class TokenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=200)


class AlertsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on: bool


def build_telegram_api(bridge: Telegram):
    from fastapi import APIRouter, HTTPException

    router = APIRouter()

    @router.get("/telegram")
    def telegram_status():
        return bridge.status()

    @router.put("/telegram/token")
    async def telegram_connect(payload: TokenIn):
        try:
            return await bridge.connect(payload.token)
        except TelegramError as exc:
            raise HTTPException(400, str(exc)) from None

    @router.put("/telegram/alerts")
    def telegram_alerts(payload: AlertsIn):
        return bridge.set_alerts(payload.on)

    @router.post("/telegram/code")
    def telegram_code():
        return bridge.new_code()

    @router.post("/telegram/test")
    async def telegram_test():
        try:
            sent = await bridge.send("Hello from Mavo. Alerts will look like this.")
        except TelegramError as exc:
            raise HTTPException(400, str(exc)) from None
        if not sent:
            raise HTTPException(409, "Open your bot in Telegram and press Start first.")
        return {"sent": True}

    @router.delete("/telegram", status_code=204)
    def telegram_disconnect():
        bridge.disconnect()

    return router
