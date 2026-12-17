"""Typed inputs for built-in service actions; no execution, policy or credentials."""

from datetime import date, datetime
from email.utils import parseaddr

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RemindUser(Arguments):
    message: str = Field(min_length=1, max_length=4000)


class SendMail(Arguments):
    to: str = Field(min_length=3, max_length=254)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=16000)
    thread_id: str | None = Field(default=None, max_length=255)
    in_reply_to: str | None = Field(default=None, max_length=512)
    reply_to_message_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
        validation_alias=AliasChoices("reply_to_message_id", "reply_to"),
        description="Gmail message ID being answered. Preserves its verified subject and thread, "
        "including attachments.",
    )
    # The person's saved files (Knowledge) by name, or a file or folder in their workplace by
    # its path there (a folder is sent zipped): nothing outside those can be attached.
    attachments: list[str] = Field(
        default_factory=list,
        max_length=5,
        description="Files to attach: a saved file by its name, or a file in the workplace "
        "folder by its path there (for example a chart a script you ran saved).",
    )

    @field_validator("attachments")
    @classmethod
    def file_names(cls, value):
        names = [str(v).strip().strip('"') for v in value if str(v).strip()]
        for name in names:
            parts = name.replace("\\", "/").split("/")
            if len(name) > 300 or any(c in name for c in "\r\n\x00") or ".." in parts:
                raise ValueError("Attach a saved file by name, or a path inside your workplace")
        return names

    @field_validator("to", "subject", "in_reply_to", "thread_id", "reply_to_message_id")
    @classmethod
    def no_header_injection(cls, value):
        if value is not None and any(c in value for c in ("\r", "\n", "\x00")):
            raise ValueError("Email headers must be a single line")
        return value

    @field_validator("to")
    @classmethod
    def one_mailbox(cls, value):
        _, address = parseaddr(value)
        if address != value or "@" not in address or any(c in value for c in " ,;<>"):
            raise ValueError("Enter one email address")
        return value


class MailId(Arguments):
    message_id: str = Field(min_length=1, max_length=255)


class EventCreate(Arguments):
    """An event on the user's calendar, not an invitation or a sent message."""

    summary: str = Field(min_length=1, max_length=500)
    start: datetime
    end: datetime
    description: str = Field(default="", max_length=8000)

    @model_validator(mode="after")
    def bounded_time(self):
        if not self.start.tzinfo or not self.end.tzinfo or self.end <= self.start:
            raise ValueError("Use timezone-aware start/end times with end after start")
        return self


class EventInvite(EventCreate):
    """An event with guests: Google emails each an invitation (and a Meet link when asked)."""

    attendees: list[str] = Field(min_length=1, max_length=20)
    meet: bool = False

    @field_validator("attendees")
    @classmethod
    def mailboxes(cls, value):
        for one in value:
            _, address = parseaddr(one)
            if address != one or "@" not in one or any(c in one for c in " ,;<>\r\n"):
                raise ValueError("Each guest is one email address")
        if len({v.casefold() for v in value}) != len(value):
            raise ValueError("Each guest once")
        return value


class ExistingItem(Arguments):
    item_id: str = Field(min_length=1, max_length=1024)
    etag: str = Field(min_length=1, max_length=255)

    @field_validator("etag")
    @classmethod
    def safe_etag(cls, value):
        if any(c in value for c in "\r\n"):
            raise ValueError("Invalid version")
        return value


class EventUpdate(EventCreate, ExistingItem):
    pass


class TaskCreate(Arguments):
    title: str = Field(min_length=1, max_length=500)
    notes: str = Field(default="", max_length=8000)
    due: date | None = None


class TaskUpdate(TaskCreate, ExistingItem):
    pass


# Changes to one email by its id: (label to add, label to remove, label it must then have or not).
MAIL_LABELS = {
    "archive": ([], ["INBOX"]),
    "mark_read": ([], ["UNREAD"]),
    "mark_unread": (["UNREAD"], []),
    "star": (["STARRED"], []),
    "unstar": ([], ["STARRED"]),
    "to_inbox": (["INBOX"], []),
}
MAIL_VERBS = (*MAIL_LABELS, "trash")

MODELS = {
    "user.remind": RemindUser,
    "gmail.send": SendMail,
    "gmail.draft": SendMail,
    **{f"gmail.{v}": MailId for v in MAIL_VERBS},
    "calendar.create": EventCreate,
    "calendar.invite": EventInvite,
    "calendar.update": EventUpdate,
    "calendar.delete": ExistingItem,
    "tasks.create": TaskCreate,
    "tasks.update": TaskUpdate,
    "tasks.complete": ExistingItem,
    "tasks.delete": ExistingItem,
}
