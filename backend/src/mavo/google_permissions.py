"""Publisher-owned capability catalog. Models can suggest these names, never grant them."""

from typing import Literal

GoogleCapability = Literal[
    "gmail:read",
    "gmail:body",
    "gmail:send",
    "gmail:modify",
    "calendar:read",
    "calendar:write",
    "tasks:read",
    "tasks:write",
    "drive:read",
    "contacts:read",
    "youtube:read",
]
BASE = "https://www.googleapis.com/auth/"
CAPABILITIES = {
    "gmail:read": ("Gmail", "See who emailed you and the subject", "gmail.metadata"),
    "gmail:body": ("Gmail", "Read your emails", "gmail.readonly"),
    "gmail:send": ("Gmail", "Send emails (follows your Action rules)", "gmail.send"),
    "gmail:modify": (
        "Gmail",
        "Write drafts, archive, mark as read, delete emails (follows your Action rules)",
        "gmail.modify",
    ),
    "calendar:read": ("Calendar", "See your calendar", "calendar.readonly"),
    "calendar:write": (
        "Calendar",
        "Add, change and delete events (follows your Action rules)",
        "calendar.events",
    ),
    "tasks:read": ("Tasks", "See your to-do list", "tasks.readonly"),
    "tasks:write": (
        "Tasks",
        "Add, change, tick off and delete to-dos (follows your Action rules)",
        "tasks",
    ),
    "drive:read": (
        "Drive",
        "Read file names, types and links (not contents)",
        "drive.metadata.readonly",
    ),
    "contacts:read": (
        "Contacts",
        "Read contact names, email addresses and phone numbers",
        "contacts.readonly",
    ),
    "youtube:read": (
        "YouTube",
        "See your subscriptions, their new videos and the videos you liked",
        "youtube.readonly",
    ),
}

# Request bounds must grow with the server-owned catalog (now 11 capabilities).
# Unknown capability IDs still fail the GoogleCapability literal validation.
GOOGLE_CAPABILITY_LIMIT = len(CAPABILITIES)
GOOGLE_SERVICES = ("gmail", "calendar", "tasks", "drive", "contacts", "youtube")


def granted_capabilities(scopes):
    granted = set(scopes)
    result = {key for key, (_, _, scope) in CAPABILITIES.items() if BASE + scope in granted}
    if BASE + "gmail.modify" in granted:
        result.update(("gmail:read", "gmail:body", "gmail:send"))
    if BASE + "gmail.readonly" in granted:
        result.add("gmail:read")
    if BASE + "tasks" in granted:
        result.add("tasks:read")
    return sorted(result)


def catalog():
    return [
        {
            "id": key,
            "service": service,
            "label": label,
            "write": key.endswith((":send", ":modify", ":write")),
            "scope": BASE + scope,
        }
        for key, (service, label, scope) in CAPABILITIES.items()
    ]
