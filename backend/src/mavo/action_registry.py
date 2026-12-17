"""Canonical action contracts over Mavo's existing adapters, not a second executor.

Importing metadata never opens an account, starts a browser or calls a model. Input
models load lazily so policy/catalog imports cannot create adapter import cycles.
Saved operation IDs, grants and legacy presentation tuples remain compatible.
"""

from dataclasses import dataclass, replace
from functools import cache
from importlib import import_module
from types import MappingProxyType
from typing import Literal

from pydantic import BaseModel

LOCAL_SERVICES = frozenset(
    {"terminal", "browser", "windows", "project", "helper", "notes", "files"}
)


@dataclass(frozen=True)
class ActionSpec:
    operation: str
    group: str
    label: str
    consequential: bool
    input_source: tuple[str, str]
    read_only: bool = False
    provider: str = "local"
    capability: str = ""
    adapter: Literal["google", "connector", "desktop", "runtime"] = "desktop"
    verification: str = "adapter_reported"
    result_contract: str = "An adapter result; tool execution does not prove the user's goal."

    @property
    def grant(self):
        return self.capability

    @property
    def risk(self):
        if self.read_only:
            return "read"
        return "high" if self.consequential or self.operation == "terminal.run" else "change"

    @property
    def retry_policy(self):
        return "read_after_policy_recheck" if self.read_only else "reconcile_before_retry"

    @property
    def approval_policy(self):
        if self.operation == "files.delete":
            return "always"
        if self.operation == "project.run":
            return "exact_scripts_or_trusted_project"
        if self.operation == "terminal.run":
            return "command_safety_review"
        return "saved_policy_and_task_review"

    def input_model(self):
        module, name = self.input_source
        source = getattr(import_module(module), name)
        return source[self.operation] if isinstance(source, dict) else source

    def describe(self):
        from mavo.action_results import ActionReceipt

        schema = self.input_model().model_json_schema()
        return {
            "version": 1,
            "id": self.operation,
            "provider": self.provider,
            "risk": self.risk,
            "read_only": self.read_only,
            "required_capabilities": [self.grant],
            "parameters": list(schema.get("properties", {})),
            "input_schema": schema,
            "output_schema": ActionReceipt.model_json_schema(),
            "result_contract": self.result_contract,
            "verification": self.verification,
            "retry_policy": self.retry_policy,
            "approval_policy": self.approval_policy,
        }


from mavo.mcp_connectors import SERVERS as _MCP_SERVERS_BY_KEY

_MCP_SERVERS = tuple(_MCP_SERVERS_BY_KEY.values())


def _local(operation, group, label, consequential=False, *, read=False, source="desktop_actions"):
    names = {
        "desktop_actions": "DESKTOP_MODELS",
        "pc_controls": "PC_MODELS",
        "local_files": "FILE_MODELS",
        "projects": "PROJECT_MODELS",
    }
    input_source = (f"mavo.{source}", names[source])
    service = operation.split(".")[0]
    if service == "browser":
        contract = (
            "The current URL/page snapshot was returned. Login walls and source errors remain "
            "blockers; opening or reading a page does not prove useful information was found."
            if read
            else "The browser adapter reports the interaction and resulting page state; "
            "a click or fill is not proof a form was accepted or the task completed."
        )
    elif service == "terminal" or operation == "project.run":
        contract = (
            "The adapter reports process output, exit status or launch state. "
            "The requested artifact/build/test still needs its own verification."
        )
    elif service in {"files", "notes", "project"}:
        contract = (
            "The adapter returns content/listings from an allowed resolved path."
            if read
            else "The adapter reports the actual saved path or affected items within the allowed "
            "folders. It does not prove the content satisfies the user's objective."
        )
    else:
        contract = (
            "The adapter reports the observed windows or requested device operation. "
            "It does not prove the person saw or heard an update."
        )
    return ActionSpec(
        operation,
        group,
        label,
        consequential,
        input_source,
        read,
        capability="action:" + operation,
        result_contract=contract,
    )


def _google(operation, group, label, consequential, verification, contract):
    service, verb = operation.split(".")
    suffix = "send" if verb == "send" else "modify" if service == "gmail" else "write"
    return ActionSpec(
        operation,
        group,
        label,
        consequential,
        ("mavo.action_inputs", "MODELS"),
        provider="google",
        capability=f"google:{service}:{suffix}",
        adapter="google",
        verification=verification,
        result_contract=contract,
    )


def build_registry(specs):
    result = {}
    for spec in specs:
        if spec.operation in result:
            raise ValueError(f"Duplicate action registration: {spec.operation}")
        if not spec.capability or not spec.result_contract or not spec.input_source:
            raise ValueError(f"Incomplete action registration: {spec.operation}")
        result[spec.operation] = spec
    return MappingProxyType(result)


_specs = [
    _google(
        "gmail.send",
        "Mail",
        "Send & reply",
        True,
        "provider_acknowledged",
        "Gmail accepted a message ID using the connected identity; not proof of delivery/read.",
    ),
    _google(
        "gmail.draft",
        "Mail",
        "Create email draft",
        False,
        "draft_created_not_sent",
        "Gmail returned a draft ID and message ID. No message was sent.",
    ),
    *[
        _google(
            f"gmail.{verb}",
            "Mail",
            label,
            sensitive,
            "provider_state_verified",
            "The requested message ID has the expected mailbox labels in Google's response.",
        )
        for verb, label, sensitive in [
            ("archive", "Archive", False),
            ("mark_read", "Mark read", False),
            ("mark_unread", "Mark unread", False),
            ("star", "Star", False),
            ("unstar", "Remove star", False),
            ("to_inbox", "Move back to inbox", False),
            ("trash", "Move to trash", True),
        ]
    ],
    *[
        _google(
            f"{service}.{verb}",
            group,
            label,
            verb == "delete",
            "deletion_verified" if verb == "delete" else "read_back_verified",
            "A read after the write confirms the requested ID and changed fields; "
            "deletion requires the item to be absent. Only calendar.invite emails anyone.",
        )
        for service, group, operations in [
            (
                "calendar",
                "Calendar",
                [
                    ("create", "Create event"),
                    ("invite", "Add to your calendar and invite them (emails them)"),
                    ("update", "Edit event"),
                    ("delete", "Delete event"),
                ],
            ),
            (
                "tasks",
                "Tasks",
                [
                    ("create", "Create task"),
                    ("update", "Edit task"),
                    ("complete", "Complete task"),
                    ("delete", "Delete task"),
                ],
            ),
        ]
        for verb, label in operations
    ],
    *[
        ActionSpec(
            op,
            "GitHub",
            label,
            True,
            ("mavo.connectors.actions", "MODELS"),
            provider="github",
            capability="github:issues:write",
            adapter="connector",
            verification="read_back_verified",
            result_contract="The created issue/comment ID is read back from GitHub.",
        )
        for op, label in [
            ("github.create_issue", "Create issue"),
            ("github.comment", "Comment on issue"),
        ]
    ],
    # Notion, Slack and other MCP connectors (mcp_connectors): Mavo's curated actions over each
    # server's tools, read or change as Mavo marks them, through the same permissions.
    *[
        ActionSpec(
            op.operation,
            server.name,
            op.label,
            not op.read_only,
            ("mavo.connectors.actions", "MODELS"),
            read_only=op.read_only,
            provider=server.key,
            capability=f"{server.key}:{'read' if op.read_only else 'write'}",
            adapter="connector",
            result_contract=f"What {server.name} returned (untrusted data); a change is as "
            f"{server.name} reported it.",
        )
        for server in _MCP_SERVERS
        for op in server.operations
    ],
    # WhatsApp, linked like WhatsApp Web (whatsapp.py): what arrived, and texts sent as the person.
    ActionSpec(
        "whatsapp.read_messages",
        "WhatsApp",
        "Read messages",
        False,
        ("mavo.connectors.actions", "MODELS"),
        read_only=True,
        provider="whatsapp",
        capability="whatsapp:read",
        adapter="connector",
        result_contract="Messages that arrived on WhatsApp (untrusted data).",
    ),
    *[
        ActionSpec(
            op,
            "WhatsApp",
            label,
            False,
            ("mavo.connectors.actions", "MODELS"),
            read_only=True,
            provider="whatsapp",
            capability="whatsapp:read",
            adapter="connector",
            result_contract=contract,
        )
        for op, label, contract in [
            ("whatsapp.list_chats", "List chats", "Chats with messages lately (untrusted)."),
            ("whatsapp.find_contact", "Find a contact", "Matching contacts and their chat ids."),
            ("whatsapp.check_number", "Check a number", "Whether the number is on WhatsApp."),
        ]
    ],
    *[
        ActionSpec(
            op,
            "WhatsApp",
            label,
            True,
            ("mavo.connectors.actions", "MODELS"),
            provider="whatsapp",
            capability="whatsapp:write",
            adapter="connector",
            result_contract="The id WhatsApp gave the message.",
        )
        for op, label in [
            ("whatsapp.send_file", "Send a file"),
            ("whatsapp.react", "React to a message"),
        ]
    ],
    ActionSpec(
        "whatsapp.send_message",
        "WhatsApp",
        "Send message",
        True,
        ("mavo.connectors.actions", "MODELS"),
        provider="whatsapp",
        capability="whatsapp:write",
        adapter="connector",
        result_contract="The id WhatsApp gave the sent message.",
    ),
    _local("terminal.run", "Terminal", "Run a command"),
    *[
        _local(f"browser.{verb}", "Browser", label, consequential, read=read)
        for verb, label, consequential, read in [
            ("open", "Open page", False, True),
            ("search", "Search the web", False, True),
            ("navigate", "Find a page", False, True),
            ("read", "Read page", False, True),
            ("click", "Click element", True, False),
            ("double_click", "Double-click element", True, False),
            ("hover", "Hover over element", False, False),
            ("drag", "Drag and drop", True, False),
            ("fill", "Fill field", True, False),
            ("upload", "Attach a saved file", True, False),
            ("select", "Choose an option", True, False),
            ("press", "Press a key", True, False),
            ("scroll", "Scroll", False, True),
            ("wait", "Wait for the page", False, True),
            ("screenshot", "Take a screenshot", False, True),
            ("close", "Close browser", False, True),
        ]
    ],
    # Reads a public page or PDF without the browser (web_fetch.py). Allowed wherever opening a
    # page is: the same grant and the same site rule, so nothing new has to be switched on.
    replace(
        _local("browser.fetch", "Browser", "Read a page (fast)", read=True),
        capability="action:browser.open",
    ),
    *[
        _local(f"windows.{verb}", "Windows", label, consequential, read=verb == "list")
        for verb, label, consequential in [
            ("list", "Find windows", False),
            ("focus", "Focus window", False),
            ("minimize", "Minimize window", False),
            ("type", "Type text", True),
            ("key", "Press key", True),
            ("sleep", "Put the computer to sleep", True),
            ("shutdown", "Shut down the computer (60-second warning)", True),
        ]
    ],
    _local(
        "windows.clean_temp", "Windows", "Delete old temp files", True, source="pc_controls"
    ),
    *[
        _local(f"windows.{verb}", "Windows", label, source="pc_controls")
        for verb, label in [
            ("lock", "Lock the computer"),
            ("volume", "Set the volume"),
            ("media", "Play, pause or skip music"),
            ("speak", "Say something aloud"),
        ]
    ],
    *[
        _local(op, group, label, consequential, read=read, source="local_files")
        for op, group, label, consequential, read in [
            ("notes.find", "Notes", "Search notes", False, True),
            ("notes.read", "Notes", "Read a note", False, True),
            ("notes.write", "Notes", "Write or add to a note (never overwrites)", False, False),
            ("files.list", "Files", "List a folder", False, True),
            ("files.move", "Files", "Move or rename files (never overwrites)", True, False),
            ("files.backup", "Files", "Back up a folder as a zip", False, False),
            ("files.read", "Files", "Read a file", False, True),
            ("files.find", "Files", "Find files by name or text", False, True),
            ("files.copy", "Files", "Copy files (never overwrites)", False, False),
            ("files.write", "Files", "Write a file (new, or add to one)", True, False),
            ("files.delete", "Files", "Delete files (to the Recycle Bin, asks first)", True, False),
        ]
    ],
    *[
        _local(
            f"project.{verb}",
            "Projects",
            label,
            verb == "run",
            read=verb == "read",
            source="projects",
        )
        for verb, label in [
            ("create", "Create a project folder"),
            ("write", "Write a file in a project"),
            ("read", "Read a project's files"),
            ("run", "Run a script (asks first)"),
        ]
    ],
    ActionSpec(
        "helper.ask",
        "Agents",
        "Ask a one-time helper agent",
        False,
        ("mavo.helpers", "HelperAsk"),
        capability="action:helper.ask",
        adapter="runtime",
        result_contract="A helper model's report, not independently verified evidence.",
    ),
    # Preserve the historical grant spelling. The task runtime owns this utility,
    # not the Google HTTP adapter; changing existing saved grants is a separate migration.
    ActionSpec(
        "user.remind",
        "You",
        "Remind you",
        False,
        ("mavo.action_inputs", "MODELS"),
        provider="google",
        capability="google:user:write",
        adapter="runtime",
        result_contract="A recorded delivery request; not proof the person read it.",
    ),
]

ACTION_SPECS = build_registry(_specs)
CATALOG = MappingProxyType(
    {key: (s.group, s.label, s.consequential) for key, s in ACTION_SPECS.items()}
)
READ_ACTIONS = frozenset(key for key, s in ACTION_SPECS.items() if s.read_only)
ALWAYS_ASKS = frozenset(key for key, s in ACTION_SPECS.items() if s.approval_policy == "always")
SCRIPT_APPROVALS = frozenset(
    key
    for key, s in ACTION_SPECS.items()
    if s.approval_policy == "exact_scripts_or_trusted_project"
)


def get_action(operation):
    try:
        return ACTION_SPECS[operation]
    except KeyError:
        raise ValueError("Unsupported action operation") from None


@cache
def argument_models():
    models = {key: spec.input_model() for key, spec in ACTION_SPECS.items()}
    if any(not issubclass(model, BaseModel) for model in models.values()):
        raise ValueError("Every action must have a typed input schema")
    for module, name in {s.input_source for s in ACTION_SPECS.values()}:
        source = getattr(import_module(module), name)
        if isinstance(source, dict):
            expected = {key for key, s in ACTION_SPECS.items() if s.input_source == (module, name)}
            if set(source) != expected:
                raise ValueError(f"Action/schema inventory drift in {module}.{name}")
    return MappingProxyType(models)


def validate_arguments(operation, arguments, *, context=None):
    return (
        get_action(operation)
        .input_model()
        .model_validate(arguments, context=context)
        .model_dump(mode="json", exclude_unset=True)
    )
