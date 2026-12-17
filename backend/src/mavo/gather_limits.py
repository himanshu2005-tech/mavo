"""What an agent's run gathers, and within what limits: chosen by its setup, checked here.

Its setup (the planner) picks a few sources and, for each, the limits a careful person would use:
the calendar from yesterday to a week ahead, mail from one sender in the last two days, WhatsApp
from the last day, one Slack channel, a Notion search. Gather (three_stage.py) reads only that,
by code, before the model thinks. A source with no limits is read as before.
"""

from __future__ import annotations

from datetime import date, timedelta

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mavo.google_lookups import Events, MailSearch, Tasks


class _Limits(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class WhatsAppLimits(_Limits):
    last_hours: float = Field(default=24, gt=0, le=168)
    # Names, phone numbers or chat ids, as a person says them ("Mom", "919876543210").
    chats: list[str] = Field(default_factory=list, max_length=10)
    groups: bool = True
    limit: int = Field(default=30, ge=1, le=50)


class SlackLimits(_Limits):
    query: str = Field(default="", max_length=200)
    channel: str = Field(default="", max_length=80, pattern=r"^#?[\w.-]*$")
    past_days: int = Field(default=1, ge=0, le=30)

    @model_validator(mode="after")
    def something(self):
        if not self.query and not self.channel:
            raise ValueError("Slack needs a channel or search words to gather")
        return self

    def search_text(self, today: date | None = None) -> str:
        """Slack's own search syntax: words, in:#channel, after:<day> (Slack's after is strict)."""
        today = today or date.today()
        after = today - timedelta(days=self.past_days + 1)
        parts = [self.query] if self.query else []
        if self.channel:
            parts.append("in:#" + self.channel.lstrip("#"))
        parts.append(f"after:{after:%Y-%m-%d}")
        return " ".join(parts)


class NotionLimits(_Limits):
    query: str = Field(min_length=1, max_length=200)


GOOGLE = {"gmail": MailSearch, "calendar": Events, "tasks": Tasks}
APPS = {"whatsapp": WhatsAppLimits, "slack": SlackLimits, "notion": NotionLimits}
GATHER_LIMIT = 20  # items a Google source gathers at most, when its setup gave no limit


def check(gather: dict | None) -> dict:
    """Each source's limits, checked and kept as given (defaults left out). Unknown sources and
    fields are refused, so a run never reads more than its setup said."""
    out: dict[str, dict] = {}
    for source, limits in (gather or {}).items():
        if not isinstance(limits, dict):
            raise ValueError(f"Limits for {source} must be an object")
        if source in GOOGLE:
            if limits.get("page_token"):
                raise ValueError("Gather limits cannot carry a page token")
            parsed = GOOGLE[source].model_validate(limits)
        elif source in APPS:
            parsed = APPS[source].model_validate(limits)
        else:
            known = sorted([*GOOGLE, *APPS])
            raise ValueError(f"Mavo cannot gather {source!r}; use one of {known}")
        out[source] = parsed.model_dump(mode="json", exclude_defaults=True)
    return out


# For the setup planner: what it may set, in its own words.
HELP = """"gather": what each run reads, and within what limits, keyed by source. Set limits for
each source this agent reads, as tight as the job allows (fewer, newer items think better):
- "calendar": {"past_days": 0, "next_days": 7} (a window that moves with each run, in local
  days; or "day": "today"/"tomorrow"), optional "query" words.
- "gmail": {"past_days": 2} or {"last_hours": 6}, optional "from_address", "subject", "query"
  (Gmail search words), "unread": true, "limit" (1-20).
- "tasks": {"next_days": 7} or {"day": "today"}, "status": "needsAction"/"completed"/"all".
- "whatsapp": {"last_hours": 24}, optional "chats" (names or numbers), "groups": false.
- "slack": {"channel": "general"} and/or {"query": "words"}, "past_days" (0-30). Required to
  read Slack: without it nothing is gathered from Slack.
- "notion": {"query": "words"}. Required to read Notion.
Leave out a source it does not read. Example: {"calendar": {"past_days": 0, "next_days": 1},
"whatsapp": {"last_hours": 12}}."""
