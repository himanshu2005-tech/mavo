"""One command registry for Telegram's menu and its human-readable help."""

import html
import re

# The menu: what a person needs day to day. Kept short; the rest below still work when typed.
COMMANDS = (
    ("new", "Start a new chat", "/new [message] — a fresh chat with Mavo"),
    ("agents", "Your agents", "/agents — your agents and their shortcuts"),
    ("pending", "Waiting for you", "/pending — questions and changes waiting for you"),
    ("run", "Run an agent now", "/run <agent> — run it now"),
    ("stop", "Stop an agent", "/stop <agent> — stop it and its schedule"),
    ("remember", "Tell Mavo about you", "/remember <fact> — save something about you"),
    ("help", "How this works", "/help — this guide"),
)
# Not in the menu, still understood when typed (older habits, rarer needs).
MORE = (
    ("start", "/start — this guide"),
    ("ask", "/ask <message> — same as typing"),
    ("fact", "/fact — same as /remember"),
    ("facts", "/facts — what Mavo knows about you"),
    ("forget", "/forget <id> — remove one fact"),
    ("use", "/use <agent> — talk to one agent until /core"),
    ("core", "/core — back to Mavo"),
    ("status", "/status [agent] — how an agent is doing"),
    ("setup", "/setup — agents waiting to be turned on"),
    ("delete", "/delete <agent> — delete an agent"),
    ("alerts", "/alerts on|off — alerts here on or off"),
    ("cancel", "/cancel — cancel a prompt"),
)
RESERVED = {name for name, _, _ in COMMANDS} | {name for name, _ in MORE}


def pages(text: str, limit=3800) -> list[str]:
    """Keep short HTML; long replies become complete escaped pages, not broken tags."""
    if len(text) <= limit:
        return [text]
    raw = html.unescape(re.sub(r"<[^>]+>", "", text))
    out, chunk, length = [], [], 0
    for char in raw:
        escaped = html.escape(char)
        if length + len(escaped) > limit:
            out.append("".join(chunk))
            chunk, length = [], 0
        chunk.append(escaped)
        length += len(escaped)
    if chunk:
        out.append("".join(chunk))
    return out


def help_text() -> str:
    return (
        "<b>Mavo on Telegram</b>\nJust type. Each /new starts a fresh chat; after 30 minutes "
        "quiet, the next message does too. Reply to a Mavo message to carry on that chat.\n\n"
        + "\n".join(html.escape(usage) for _, _, usage in COMMANDS)
        + "\n\n@Agent name or its /shortcut talks to one agent. Files and photos go to "
        "Knowledge. Approve or deny with the buttons on each alert.\n\n<i>Also: "
        + html.escape(", ".join("/" + name for name, _ in MORE if name != "start"))
        + "</i>"
    )
