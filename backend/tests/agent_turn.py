"""Test helper: the text of an agent turn as the model reads it.

Agent turns travel in Mavo's envelope ({"protocol": "mavo.agent-turn", "text": ...},
agent_protocol), sometimes as a JSON string of it. Fake models in tests read the turn's text,
not the raw envelope, whose JSON escaping hides the snapshots inside it."""

import json

BACKSLASH = chr(92)
QUOTE = chr(34)


def turn_text(content: str) -> str:
    for _ in range(3):
        try:
            data = json.loads(content)
        except (TypeError, ValueError):
            return content
        if isinstance(data, str):
            content = data
            continue
        if isinstance(data, dict) and data.get("protocol") == "mavo.agent-turn":
            content = str(data.get("text") or "")
            continue
        return content
    return content


def unquote_once(text: str) -> str:
    """One level of JSON string quoting undone: backslash-quote, backslash-n, double backslash."""
    hold = "\x00"
    return (
        text.replace(BACKSLASH * 2, hold)
        .replace(BACKSLASH + QUOTE, QUOTE)
        .replace(BACKSLASH + "n", "\n")
        .replace(hold, BACKSLASH)
    )


def snapshot_after(content: str, marker: str):
    """The JSON object written after `marker` in a turn, however deep it is quoted: in a one-time
    task the snapshot arrives inside the task's own request, a JSON string within the turn."""
    rest = turn_text(content).split(marker, 1)[1]
    for _ in range(4):
        try:
            return json.JSONDecoder().raw_decode(rest)[0]
        except ValueError:
            if not rest.startswith("{" + BACKSLASH):
                raise
            rest = unquote_once(rest)
    return json.JSONDecoder().raw_decode(rest)[0]
