"""One command registry for Telegram's menu and its human-readable help."""

import html
import re

COMMANDS = (
    ("start", "Welcome and help", "/start — welcome and help"),
    ("help", "All commands and examples", "/help — show this guide"),
    ("agents", "List your agents", "/agents [page] — list agents and their shortcuts"),
    ("ask", "Talk to Mavo Core", "/ask <message> — ask Core; ordinary messages work too"),
    (
        "new",
        "Describe a new agent or task",
        "/new [description] — describe it now or in your next message",
    ),
    ("remember", "Tell Mavo something to remember", "/remember [text] — save a fact about you"),
    ("fact", "Save something about you", "/fact [text] — same as /remember"),
    ("facts", "See saved facts", "/facts [page] — see Knowledge, with IDs for /forget"),
    ("forget", "Remove one saved fact", "/forget <fact ID> — remove exactly one fact"),
    ("use", "Choose an agent to talk to", "/use <agent> — send following messages to that agent"),
    ("core", "Return to Mavo Core", "/core — leave agent chat and talk to Core"),
    ("status", "Check agent status", "/status [agent] — current state, without a model call"),
    ("run", "Run an existing agent now", "/run <agent> — run under its saved access and limits"),
    ("stop", "Stop an agent", "/stop <agent> — stop it and its scheduled work"),
    ("setup", "Turn on agents waiting for you", "/setup — agents made but not on yet, with Allow"),
    ("delete", "Delete an agent", "/delete <agent> — delete it, after you confirm"),
    ("pending", "Questions and changes waiting for you", "/pending — show outstanding requests"),
    ("alerts", "Telegram alerts on or off", "/alerts on|off — change Telegram delivery only"),
    (
        "cancel",
        "Cancel the current input prompt",
        "/cancel — cancel a pending command, not running work",
    ),
)
RESERVED = {name for name, _, _ in COMMANDS} | {"start"}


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
        "<b>Mavo on Telegram</b>\nJust type to talk to Mavo Core.\n\n"
        + "\n".join(html.escape(usage) for _, _, usage in COMMANDS)
        + "\n\n<b>Examples</b>\n/fact\nMy hobbies are cricket and building software.\n\n"
        "/new\nWatch my inbox every morning.\n\n"
        "To change an agent, just say it: \"make Credit Watch check every 3 hours\". Mavo "
        "shows the change with Apply. A new agent comes with its full list of what it will read "
        "and do, and Allow all or Test it first: nothing is allowed until you press it.\n\n"
        "Use @Agent name or its /shortcut for one message. Reply to an agent's question "
        "to answer it. Files and photos go to Knowledge. Mavo must be running on your computer."
    )
