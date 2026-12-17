"""MCP connectors: Notion, Slack and more, through their official MCP servers, beside Google.

Each server is signed in to with OAuth 2.0 (authorization code + PKCE, as the MCP authorization
spec requires), through the MCP SDK's own client: it finds the server's authorization server,
registers Mavo where the server allows that (Notion) or uses Mavo's fixed client ID where it does
not (Slack), sends the `resource` parameter and refreshes tokens. The browser opens for consent;
the answer comes back to a short-lived listener on this computer only. Tokens and the client
registration are kept encrypted (DPAPI) like Mavo's other keys, never shown or logged.

A server's tools are offered to agents only as Mavo's own actions, a curated set per server
("Search Notion", "Send Slack message"), each marked read or change by Mavo and never by the
server's own labels (Notion gives none). Every action then goes through Mavo's permissions,
setup cards, approvals and audit like Google's and GitHub's. What a tool returns is untrusted
data. The arguments an agent sees are the tool's live schema, so nothing is guessed."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
import webbrowser
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse

from typing import ClassVar

from pydantic import BaseModel, ConfigDict, model_validator

from .sign_in_page import CSP, sign_in_page

logger = logging.getLogger(__name__)

CALLBACK_PORT = 47821
REDIRECT_URI = f"http://localhost:{CALLBACK_PORT}/callback"
SIGN_IN_SECONDS = 300
CALL_SECONDS = 90


@dataclass(frozen=True)
class McpOperation:
    operation: str
    label: str
    read_only: bool
    # The server's tool for it: the first of these names it offers (Slack's names are matched
    # against its live list, as its docs do not publish them).
    tools: tuple[str, ...]
    hint: str = ""


@dataclass(frozen=True)
class McpServer:
    key: str
    name: str
    url: str
    description: str
    operations: tuple[McpOperation, ...]
    # Fixed client ID where the server has no dynamic registration (Slack). None: register.
    client_id_env: str | None = None
    scope: str | None = None
    docs: str = ""
    needs_admin: str = ""
    extras: dict = field(default_factory=dict)


NOTION = McpServer(
    key="notion",
    name="Notion",
    url="https://mcp.notion.com/mcp",
    description="Search, read and write your Notion pages and databases.",
    docs="https://developers.notion.com/docs/mcp",
    needs_admin="Only workspace members (not guests) can connect; an admin may block new connections.",
    operations=(
        McpOperation("notion.search", "Search Notion", True, ("notion-search",),
                     "Find pages and databases by words."),
        McpOperation("notion.fetch", "Read a Notion page", True, ("notion-fetch",),
                     "Read a page or database by its ID or URL from a search."),
        McpOperation("notion.query_database", "Query a Notion database", True,
                     ("notion-query-data-sources", "notion-query-database"),
                     "Read rows of a database, filtered."),
        McpOperation("notion.create_page", "Create a Notion page", False,
                     ("notion-create-pages",), "Add a page (or database row)."),
        McpOperation("notion.update_page", "Edit a Notion page", False,
                     ("notion-update-page",), "Change a page's content or properties."),
        McpOperation("notion.comment", "Comment in Notion", False,
                     ("notion-create-comment",), "Add a comment to a page."),
        McpOperation("notion.read_comments", "Read Notion comments", True,
                     ("notion-get-comments",), "Read the comments and discussions on a page."),
        McpOperation("notion.find_people", "Find people in Notion", True,
                     ("notion-get-users", "notion-get-user"),
                     "Look up the people in your workspace (to mention or assign them)."),
        McpOperation("notion.move_page", "Move a Notion page", False,
                     ("notion-move-pages",), "Move pages under another page or database."),
        McpOperation("notion.duplicate_page", "Duplicate a Notion page", False,
                     ("notion-duplicate-page",), "Make a copy of a page."),
        McpOperation("notion.create_database", "Create a Notion database", False,
                     ("notion-create-database",), "Make a new database (a table of pages)."),
    ),
)

SLACK_SCOPES = (
    "search:read.public search:read.private search:read.im search:read.mpim search:read.files "
    "search:read.users channels:history groups:history im:history mpim:history channels:read "
    "groups:read im:read mpim:read users:read chat:write reactions:read reactions:write "
    "files:read canvases:read canvases:write"
)

SLACK = McpServer(
    key="slack",
    name="Slack",
    url="https://mcp.slack.com/mcp",
    description="Search and read your Slack messages and channels, and send messages.",
    docs="https://docs.slack.dev/ai/slack-mcp-server/",
    client_id_env="MAVO_SLACK_CLIENT_ID",
    scope=SLACK_SCOPES,
    needs_admin="Your workspace admin may need to approve Mavo once.",
    operations=(
        McpOperation("slack.search", "Search Slack", True,
                     ("slack_search_public_and_private", "slack_search_messages",
                      "slack_search_public", "search_messages"),
                     "Find messages by words, people or channels."),
        McpOperation("slack.find_channels", "Find Slack channels", True,
                     ("slack_search_channels", "slack_list_channels", "search_channels"),
                     "Find channels by name."),
        McpOperation("slack.read_channel", "Read a Slack channel", True,
                     ("slack_read_channel", "slack_get_channel_history", "read_channel"),
                     "Read the latest messages in a channel."),
        McpOperation("slack.read_thread", "Read a Slack thread", True,
                     ("slack_read_thread", "slack_get_thread_replies", "read_thread"),
                     "Read a thread's replies."),
        McpOperation("slack.send_message", "Send a Slack message", False,
                     ("slack_send_message", "slack_post_message", "send_message"),
                     "Post a message to a channel, person or thread (as you)."),
        McpOperation("slack.react", "React in Slack", False,
                     ("slack_add_reaction", "add_reaction"), "Add an emoji reaction."),
        McpOperation("slack.my_channels", "List your Slack channels", True,
                     ("slack_list_user_channels",), "The channels and chats you are in."),
        McpOperation("slack.find_people", "Find people in Slack", True,
                     ("slack_search_users",), "Find someone by name, to message or mention them."),
        McpOperation("slack.read_profile", "Read a Slack profile", True,
                     ("slack_read_user_profile",), "Someone's name, title and time zone."),
        McpOperation("slack.channel_members", "List channel members", True,
                     ("slack_list_channel_members",), "Who is in a channel."),
        McpOperation("slack.read_file", "Read a Slack file", True,
                     ("slack_read_file",), "Read a file someone shared in Slack."),
        McpOperation("slack.read_canvas", "Read a Slack canvas", True,
                     ("slack_read_canvas",), "Read a canvas (Slack's shared documents)."),
        McpOperation("slack.draft_message", "Draft a Slack message", False,
                     ("slack_send_message_draft",),
                     "Leave a draft in Slack for you to review and send yourself."),
        McpOperation("slack.schedule_message", "Schedule a Slack message", False,
                     ("slack_schedule_message",), "Send a message later, at a set time (as you)."),
        McpOperation("slack.create_canvas", "Create a Slack canvas", False,
                     ("slack_create_canvas",), "Write a new canvas (a shared document)."),
        McpOperation("slack.update_canvas", "Edit a Slack canvas", False,
                     ("slack_update_canvas",), "Change a canvas's content."),
    ),
)

SERVERS: dict[str, McpServer] = {server.key: server for server in (NOTION, SLACK)}
OPERATIONS: dict[str, tuple[McpServer, McpOperation]] = {
    op.operation: (server, op) for server in SERVERS.values() for op in server.operations
}
# Connector capabilities: one to read and one to change, per server, as GitHub's.
CAPABILITIES = {
    f"{server.key}:{kind}": (server.name, text.format(name=server.name), "")
    for server in SERVERS.values()
    for kind, text in (("read", "Search and read {name}"), ("write", "Create and change in {name}"))
}


def capability_of(operation: str) -> str:
    server, op = OPERATIONS[operation]
    return f"{server.key}:{'read' if op.read_only else 'write'}"


# ---- the arguments an agent sees: the server's own live schema --------------------------------

_SCHEMAS: dict[str, dict] = {}  # operation -> the tool's inputSchema, from its last tools/list
# operation -> the server's own instructions for the tool (how to fill it in): without them an
# agent guessed Notion's older API (a "children" list, a "workspace" parent) and was refused.
_GUIDES: dict[str, str] = {}
GUIDE_CHARS = 4000  # of a tool's instructions an agent reads
DESCRIPTION_CHARS = 8000  # kept from the server's tool list


# Never an argument of a service's tool: an agent cannot slip its own approval into a call.
RESERVED = re.compile(r"^(?:approved|approval\w*|confirm\w*|consent\w*|authori[sz]\w*|_\w*)$", re.I)


class McpArguments(BaseModel):
    """Exactly the arguments the server's tool declares (its live schema), nothing else: an
    unknown field, or one claiming approval, is refused before anything is sent."""

    model_config = ConfigDict(extra="allow")
    operation: ClassVar[str] = ""

    @model_validator(mode="before")
    @classmethod
    def declared_only(cls, data):
        if not isinstance(data, dict):
            raise ValueError("Arguments must be an object")
        # An empty value is the same as leaving it out ('"parent": {}' was refused by Notion as
        # "page_id is a required property", '"description": null' as "not a string"): the
        # server's own default applies.
        data = {k: v for k, v in data.items() if v is not None and v != {}}
        reserved =sorted(k for k in data if RESERVED.match(str(k)))
        if reserved:
            raise ValueError("Not an argument of this action: " + ", ".join(reserved))
        if cls.operation == "notion.create_database":
            data = database_tidied(data)
        if cls.operation == "notion.create_page":
            data = pages_tidied(data)
        schema = _SCHEMAS.get(cls.operation)
        if schema is None:
            server, _ = OPERATIONS[cls.operation]
            raise ValueError(f"Connect {server.name} first: its actions take the arguments it declares")
        unknown = sorted(k for k in data if k not in (schema.get("properties") or {}))
        if unknown:
            raise ValueError("Not an argument of this action: " + ", ".join(unknown))
        return hoisted(data, schema)


DDL_TYPES = {
    "title": "TITLE", "rich_text": "RICH_TEXT", "text": "RICH_TEXT", "date": "DATE",
    "people": "PEOPLE", "person": "PEOPLE", "checkbox": "CHECKBOX", "url": "URL",
    "email": "EMAIL", "phone_number": "PHONE_NUMBER", "phone": "PHONE_NUMBER", "files": "FILES",
    "number": "NUMBER", "select": "SELECT", "multi_select": "MULTI_SELECT", "status": "SELECT",
    "created_time": "CREATED_TIME", "last_edited_time": "LAST_EDITED_TIME",
}
DDL_COLORS = {
    "default", "gray", "brown", "orange", "yellow", "green", "blue", "purple", "pink", "red",
}


def _ddl_column(name: str, spec) -> str | None:
    """One column of a CREATE TABLE line from the way Notion's own API writes a property
    ({"select": {"options": [...]}}, {"type": "number"}, or just "rich_text")."""
    kind, body = None, {}
    if isinstance(spec, str):
        kind = spec
    elif isinstance(spec, dict):
        kind = spec.get("type") if isinstance(spec.get("type"), str) else None
        if kind is None:
            kind = next((k for k in spec if k.lower() in DDL_TYPES), None)
        body = spec.get(kind) if kind and isinstance(spec.get(kind), dict) else spec
    ddl = DDL_TYPES.get(str(kind or "").strip().lower().replace(" ", "_"))
    if not ddl:
        return None
    column = '"' + str(name).replace('"', "'")[:100] + '" ' + ddl
    if ddl in {"SELECT", "MULTI_SELECT"}:
        options = []
        for option in (body or {}).get("options") or []:
            label = option.get("name") if isinstance(option, dict) else option
            label = re.sub(r"[,']", "", str(label or "")).strip()[:100]
            if not label:
                continue
            color = option.get("color") if isinstance(option, dict) else None
            options.append(f"'{label}'" + (f":{color}" if color in DDL_COLORS else ""))
        column += f"({', '.join(options)})" if options else ""
        if not options:
            column = column[: -len(ddl)] + "RICH_TEXT"  # a choice with no choices is text
    elif ddl == "NUMBER":
        fmt = (body or {}).get("format")
        if isinstance(fmt, str) and re.fullmatch(r"[a-z_]{1,30}", fmt) and fmt != "number":
            column += f" FORMAT '{fmt}'"
    return column


# Column types agents wrote the way SQL does: Notion refused "TEXT" again and again.
DDL_SQL_TYPES = {
    "TEXT": "RICH_TEXT", "STRING": "RICH_TEXT", "VARCHAR": "RICH_TEXT", "CHAR": "RICH_TEXT",
    "RICHTEXT": "RICH_TEXT", "LONGTEXT": "RICH_TEXT", "INTEGER": "NUMBER", "INT": "NUMBER",
    "FLOAT": "NUMBER", "DECIMAL": "NUMBER", "REAL": "NUMBER", "DOUBLE": "NUMBER",
    "PERCENT": "NUMBER", "BOOLEAN": "CHECKBOX", "BOOL": "CHECKBOX", "DATETIME": "DATE",
    "TIMESTAMP": "DATE", "LINK": "URL", "TAGS": "MULTI_SELECT", "MULTISELECT": "MULTI_SELECT",
    "PHONE": "PHONE_NUMBER", "PERSON": "PEOPLE", "STATUS": "SELECT",
}
UUID_LIKE = re.compile(r"[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}", re.I)


def _real_parent(parent) -> bool:
    """A parent that names a real page or data source by its id."""
    if isinstance(parent, dict):
        return any(
            isinstance(value, str) and UUID_LIKE.search(value)
            for key, value in parent.items()
            if key != "type"
        )
    return isinstance(parent, str) and bool(UUID_LIKE.search(parent))


def ddl_tidied(line: str) -> str:
    """A CREATE TABLE line Notion takes: SQL column types become Notion's ("Subtopic" TEXT was
    refused nine times in one run), and exactly one column is the title (two failed; the first
    stays the title, the others are text; with none, the first column is the title)."""
    line = re.sub(
        r'("[^"]+"\s+)([A-Za-z_]+)\b',
        lambda m: m[1] + DDL_SQL_TYPES.get(m[2].upper(), m[2]),
        line,
    )
    line = re.sub(r"\b(MULTI_SELECT|SELECT)\(\s*\)", r"\1", line, flags=re.I)  # no options
    seen = []

    def one_title(match):
        seen.append(match)
        return match[0] if len(seen) == 1 else match[1] + "RICH_TEXT"

    line = re.sub(r'("[^"]+"\s+)TITLE\b', one_title, line, flags=re.I)
    if not seen:
        line = re.sub(r'(\(\s*"[^"]+"\s+)[A-Za-z_]+(?:\([^)]*\))?', r"\1TITLE", line, count=1)
    return line


def pages_tidied(data: dict) -> dict:
    """New Notion pages as their tool takes them: a list of pages, each titled in its
    properties. Agents wrote {"title": ..., "content": ...} for one page, or put "title" on each
    page; Notion refused both ("'title' was unexpected"), and a 2-month plan was never saved."""
    data = dict(data)
    if "pages" not in data and ("title" in data or "content" in data):
        page = {k: data.pop(k) for k in ("title", "content", "properties", "icon") if k in data}
        data["pages"] = [page]
    pages = data.get("pages")
    if isinstance(pages, dict):
        pages = [pages]
    if not isinstance(pages, list):
        return data
    tidy = []
    for page in pages:
        if isinstance(page, dict) and "title" in page:
            page = dict(page)
            title = page.pop("title")
            properties = page.get("properties") if isinstance(page.get("properties"), dict) else {}
            if isinstance(title, str) and not properties.get("title"):
                page["properties"] = {**properties, "title": title}
        tidy.append(page)
    data["pages"] = tidy
    return data


def database_tidied(data: dict) -> dict:
    """A new Notion database's details as its tool takes them. Agents wrote the columns the way
    Notion's API does ({"Topic": {"title": {}}, ...}, sometimes as JSON text, sometimes the
    whole request inside "schema"), and a workspace parent ({"type": "workspace"}) the tool
    reads as a missing page: three tries failed, and the agent made a "tasks" database instead.
    The same columns become the CREATE TABLE line it asks for; anything else is left as is."""
    data = dict(data)
    parent = data.get("parent")
    if isinstance(parent, dict) and not parent.get("page_id") and (
        parent.get("workspace") or parent.get("type") == "workspace"
    ):
        data.pop("parent")  # left out, the database is made at the top of their workspace
    elif parent is not None and not _real_parent(parent):
        # A made-up parent ("memory", {"page_id": "memory"}): refused every time. Left out,
        # the database is made at the top of their workspace.
        data.pop("parent")
    for key in ("instructions_version", "skill"):
        data.pop(key, None)  # words of the agent's own, not the tool's
    if not data.get("database_type"):
        data.pop("database_type", None)
    columns = data.get("schema")
    if isinstance(columns, str) and columns.strip().upper().startswith("CREATE TABLE"):
        data["schema"] = ddl_tidied(columns)
        return data
    if isinstance(columns, str) and columns.strip().startswith("{"):
        try:
            columns = json.loads(columns)
        except ValueError:
            return data
    if not isinstance(columns, dict):
        return data
    if isinstance(columns.get("properties"), dict):
        if isinstance(columns.get("title"), str) and not data.get("title"):
            data["title"] = columns["title"][:200]
        columns = columns["properties"]
    made, titled = [], False
    for name, spec in columns.items():
        column = _ddl_column(name, spec)
        if column is None:
            continue
        if column.endswith(" TITLE"):
            if titled:  # one title column: the others are text
                column = column[: -len("TITLE")] + "RICH_TEXT"
            titled = True
        made.append(column)
    if made:
        data["schema"] = "CREATE TABLE (" + ", ".join(made) + ")"
        data.pop("database_type", None)
    return data


def hoisted(data: dict, schema: dict) -> dict:
    """A field the tool takes once for a whole batch, written instead on each item ("parent"
    on every Notion page, when the tool takes one parent for all): ten batches of database rows
    were refused for it. It is moved up when every item gives the same value, and only when the
    items do not take that field themselves; anything else is left for the server to refuse."""
    top = schema.get("properties") or {}
    for name, value in list(data.items()):
        items_schema = (top.get(name) or {}).get("items") or {}
        allowed = items_schema.get("properties")
        if not isinstance(value, list) or not isinstance(allowed, dict) or not value:
            continue
        if not all(isinstance(item, dict) for item in value):
            continue
        for key in top:
            if key in allowed or key == name or not all(key in item for item in value):
                continue
            first = value[0][key]
            if any(item[key] != first for item in value) or (
                key in data and data[key] != first
            ):
                continue
            data = {**data, key: first, name: [
                {k: v for k, v in item.items() if k != key} for item in value
            ]}
            value = data[name]
    return data


def _model_for(operation: str):
    server, op = OPERATIONS[operation]

    class Arguments(McpArguments):
        operation: ClassVar[str] = op.operation  # noqa: F811 - the action these arguments are for

        @classmethod
        def model_json_schema(cls, *args, **kwargs):  # noqa: ARG003 - pydantic's signature
            schema = _SCHEMAS.get(operation)
            if schema:
                said = op.hint or op.label
                guide = _GUIDES.get(operation)
                if guide:
                    said += f"\n\n{server.name}'s own instructions for this action:\n{guide}"
                return {**schema, "description": said, "additionalProperties": False}
            return {
                "type": "object",
                "description": f"{op.hint} Connect {server.name} to use it.",
                "properties": {},
                "additionalProperties": False,
            }

    Arguments.__name__ = re.sub(r"\W", "_", operation.title())
    return Arguments


MODELS = {operation: _model_for(operation) for operation in OPERATIONS}


# ---- encrypted storage, as the SDK's TokenStorage ---------------------------------------------


class Storage:
    """The SDK's token storage, kept in Mavo's encrypted credential store."""

    def __init__(self, credentials, server: McpServer, client_id: str | None = None):
        self.credentials, self.server, self.client_id = credentials, server, client_id

    @property
    def token_key(self):
        return f"mcp-{self.server.key}-tokens"

    @property
    def client_key(self):
        return f"mcp-{self.server.key}-client"

    async def get_tokens(self):
        from mcp.shared.auth import OAuthToken

        raw = self.credentials.get(self.token_key)
        return OAuthToken.model_validate_json(raw) if raw else None

    async def set_tokens(self, tokens):
        self.credentials.set(self.token_key, tokens.model_dump_json())
        # When it runs out, as a time: the token only says "for N seconds from now", which a
        # later call (a new sign-in helper) cannot know. Without it, a token Notion ended after
        # an hour was sent anyway, refused, and the sign-in called expired, never refreshed.
        if tokens.expires_in:
            self.credentials.set(self.expires_key, str(time.time() + int(tokens.expires_in)))
        else:
            self._drop(self.expires_key)

    @property
    def expires_key(self):
        return f"mcp-{self.server.key}-expires"

    @property
    def metadata_key(self):
        return f"mcp-{self.server.key}-auth-server"

    def expires_at(self) -> float | None:
        """When the saved access token runs out; None when that was never recorded."""
        raw = self.credentials.get(self.expires_key)
        try:
            return float(raw) if raw else None
        except ValueError:
            return None

    def auth_metadata(self):
        """The sign-in server's details (where to refresh), kept from the last sign-in."""
        from mcp.shared.auth import OAuthMetadata

        raw = self.credentials.get(self.metadata_key)
        try:
            return OAuthMetadata.model_validate_json(raw) if raw else None
        except Exception:  # noqa: BLE001 - found again by the next full sign-in
            return None

    def keep_metadata(self, metadata) -> None:
        if metadata is not None:
            self.credentials.set(self.metadata_key, metadata.model_dump_json())

    def _drop(self, key):
        try:
            self.credentials.delete(key)
        except Exception:  # noqa: BLE001 - already gone
            pass

    async def get_client_info(self):
        from mcp.shared.auth import OAuthClientInformationFull

        raw = self.credentials.get(self.client_key)
        if raw:
            return OAuthClientInformationFull.model_validate_json(raw)
        fixed = self.client_id or fixed_client_id(self.server)
        if fixed:
            # No dynamic registration (Slack): Mavo's own app, a public client with PKCE.
            return OAuthClientInformationFull(
                client_id=fixed,
                redirect_uris=[REDIRECT_URI],
                token_endpoint_auth_method="none",
                grant_types=["authorization_code", "refresh_token"],
                response_types=["code"],
                scope=self.server.scope,
            )
        return None

    async def set_client_info(self, client_info):
        self.credentials.set(self.client_key, client_info.model_dump_json())

    def forget(self):
        for key in (self.token_key, self.client_key, self.expires_key, self.metadata_key):
            self._drop(key)


def fixed_client_id(server: McpServer) -> str | None:
    """Mavo's own client ID for a server without dynamic registration: built in for release
    (MAVO_SLACK_CLIENT_ID at build time), or one a company set for its own app (Advanced)."""
    if not server.client_id_env:
        return None
    return (
        os.environ.get(server.client_id_env)
        or _from_env_file(server.client_id_env)
        or BUILT_IN_CLIENT_IDS.get(server.key)
        or ""
    ).strip() or None


def _from_env_file(name: str) -> str:
    """MAVO_SLACK_CLIENT_ID written in Mavo's .env file (read by its settings, not the process)."""
    if name != "MAVO_SLACK_CLIENT_ID":
        return ""
    try:
        from mavo.config import Settings

        return Settings().slack_client_id
    except Exception:  # noqa: BLE001 - a broken .env leaves Slack unconfigured, not Mavo down
        return ""


# Filled in for release with the Mavo Slack app's client ID (public: PKCE, no secret).
BUILT_IN_CLIENT_IDS: dict[str, str] = {"slack": "12792733892119.12794967057031"}


# ---- the sign-in: a browser for consent, a one-shot listener for the answer --------------------


class Callback:
    """Listens on localhost:47821 for the one redirect of a sign-in, then stops."""

    def __init__(self, app: str | None = None):
        self.app = app  # named on the page the browser shows, under "Mavo Connected"
        self.result: asyncio.Future | None = None
        self.server = None

    async def start(self):
        loop = asyncio.get_running_loop()
        self.result = loop.create_future()

        async def handle(reader, writer):
            try:
                line = (await asyncio.wait_for(reader.readline(), 10)).decode("latin-1")
                while (await reader.readline()) not in (b"\r\n", b"\n", b""):
                    pass
                target = line.split(" ")[1] if len(line.split(" ")) > 1 else "/"
                url = urlparse(target)
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                ok = url.path == "/callback" and ("code" in query or "error" in query)
                body = sign_in_page(ok and "code" in query, self.app).encode()
                writer.write(
                    (
                        "HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
                        f"Content-Length: {len(body)}\r\nCache-Control: no-store\r\n"
                        f"Referrer-Policy: no-referrer\r\nContent-Security-Policy: {CSP}\r\n"
                        "Connection: close\r\n\r\n"
                    ).encode()
                    + body
                )
                await writer.drain()
                if ok and not self.result.done():
                    self.result.set_result(query)
            finally:
                writer.close()

        self.server = await asyncio.start_server(handle, "127.0.0.1", CALLBACK_PORT)

    async def wait(self):
        from mcp.shared.auth import AuthorizationCodeResult

        query = await asyncio.wait_for(self.result, SIGN_IN_SECONDS)
        if "error" in query:
            raise McpError(f"Sign-in was declined ({query.get('error')}).")
        # The issuer comes back too (RFC 9207), and the SDK checks it against the server it
        # signed in with; dropped here, Notion's sign-in was refused after the person approved.
        return AuthorizationCodeResult(code=query["code"], state=query.get("state"), iss=query.get("iss"))

    async def stop(self):
        if self.server:
            self.server.close()
            await self.server.wait_closed()
            self.server = None


class McpError(RuntimeError):
    pass


class McpRefused(McpError):
    """Nothing was done: refused before it was sent (not connected, sign-in, the arguments),
    or the service answered that it would not. Said as a failure with its reason, never as
    "outcome uncertain"."""


# ---- the connector itself -----------------------------------------------------------------------


class McpConnectors:
    def __init__(self, factory, credentials, transport=None):
        self.factory, self.credentials, self.transport = factory, credentials, transport
        self.signing_in: dict[str, dict] = {}  # server -> {"state": ..., "error": ...}
        self.tools: dict[str, list[dict]] = {}  # server -> its last tools/list
        self.lock = asyncio.Lock()
        self.loaded = False  # saved tool lists are read on first use (the database is ready then)

    def ensure_loaded(self):
        if self.loaded:
            return
        self.loaded = True
        for key in SERVERS:
            self._load_tools(key)

    # account record (WorkspaceSetting "connector-<server>") ---------------------------------
    def account(self, key):
        from mavo.database import WorkspaceSetting

        with self.factory() as session:
            row = session.get(WorkspaceSetting, f"connector-{key}")
            return dict(row.value) if row else None

    def _save_account(self, key, value):
        from mavo.database import WorkspaceSetting

        with self.factory() as session:
            row = session.get(WorkspaceSetting, f"connector-{key}")
            if value is None:
                if row:
                    session.delete(row)
            elif row:
                row.value = value
            else:
                session.add(WorkspaceSetting(key=f"connector-{key}", value=value))
            session.commit()

    def _relist(self, key, tools):
        account = self.account(key) or {}
        if not account.get("connected"):
            return
        self.tools[key] = _listed(tools)
        self._index(key)
        self._save_account(key, {**account, "tools": self.tools[key], "described": True})

    def _load_tools(self, key):
        account = self.account(key) or {}
        self.tools[key] = account.get("tools", [])
        self._index(key)

    def _index(self, key):
        names = {t["name"]: t for t in self.tools.get(key, [])}
        for op in SERVERS[key].operations:
            tool = self.resolve(key, op, names)
            if tool:
                _SCHEMAS[op.operation] = tool.get("inputSchema") or {}
                _GUIDES[op.operation] = (tool.get("description") or "").strip()[:GUIDE_CHARS]
            else:
                _SCHEMAS.pop(op.operation, None)
                _GUIDES.pop(op.operation, None)

    @staticmethod
    def resolve(key, op: McpOperation, names: dict):
        for name in op.tools:
            if name in names:
                return names[name]
        # Fall back to words: "slack_search_public_and_private" for "search" when renamed.
        flat = {re.sub(r"[^a-z]", "", n.lower()): t for n, t in names.items()}
        for name in op.tools:
            want = re.sub(r"[^a-z]", "", name.lower())
            hit = [t for n, t in flat.items() if want and want in n]
            if len(hit) == 1:
                return hit[0]
        return None

    def client_id(self, key) -> str | None:
        """The client ID to sign in with: one set in Connect (Advanced: a company's own app),
        else Mavo's built-in one. None for servers that register themselves (Notion)."""
        server = SERVERS[key]
        if not server.client_id_env:
            return None
        own = (self.account(f"{key}-app") or {}).get("client_id")
        return own or fixed_client_id(server)

    def set_client_id(self, key, client_id: str | None):
        server = SERVERS[key]
        if not server.client_id_env:
            raise McpError(f"{server.name} registers Mavo by itself; it takes no client ID.")
        value = (client_id or "").strip()
        if value and not re.fullmatch(r"[A-Za-z0-9._-]{4,120}", value):
            raise McpError("That doesn't look like a client ID.")
        self._save_account(f"{key}-app", {"client_id": value} if value else None)
        Storage(self.credentials, server).forget()  # a new app: sign in again
        self._save_account(key, None)

    def connected(self, key) -> bool:
        account = self.account(key)
        return bool(account and account.get("connected") and self.credentials.get(f"mcp-{key}-tokens"))

    def status(self, key):
        self.ensure_loaded()
        server = SERVERS[key]
        account = self.account(key) or {}
        connected = self.connected(key)
        names = {t["name"]: t for t in self.tools.get(key, [])}
        ready = [op.operation for op in server.operations if self.resolve(key, op, names)]
        sign_in = self.signing_in.get(key, {})
        needs_client = bool(server.client_id_env) and not self.client_id(key)
        return {
            "provider": key,
            "name": server.name,
            "kind": "mcp",
            "description": server.description,
            "configured": not needs_client,
            "connected": connected,
            "email": account.get("workspace") or account.get("email"),
            "capabilities": [c for c in CAPABILITIES if c.startswith(key + ":")] if connected else [],
            "available_capabilities": [c for c in CAPABILITIES if c.startswith(key + ":")],
            "actions": [
                {"operation": op.operation, "label": op.label, "read_only": op.read_only,
                 "description": op.hint,
                 "available": op.operation in ready}
                for op in server.operations
            ],
            "signing_in": sign_in.get("state") == "waiting",
            "error": sign_in.get("error") or account.get("error"),
            "needs": server.needs_admin,
            "setup_needed": (
                f"{server.name} needs a {server.name} app's client ID. Add it under Advanced."
                if needs_client
                else None
            ),
            "takes_client_id": bool(server.client_id_env),
            "own_client_id": bool((self.account(f"{key}-app") or {}).get("client_id")),
        }

    def subject(self, key):
        account = self.account(key)
        return f"{key}:{account.get('subject') or account.get('workspace') or 'account'}" if account and account.get("connected") else None

    # signing in ---------------------------------------------------------------------------
    def _provider(self, server, storage, callback):
        from mcp.client.auth import OAuthClientProvider
        from mcp.shared.auth import OAuthClientMetadata

        async def open_browser(url: str):
            if callback is None:
                # An agent's call, not the person pressing Connect: never a browser tab out of
                # nowhere. Only a refresh that failed gets here.
                raise McpError(f"{server.name} sign-in has expired. Connect it again.")
            self.signing_in[server.key] = {"state": "waiting", "url": url}
            webbrowser.open(url)

        class Renewing(OAuthClientProvider):
            """The SDK's sign-in, which also knows when the saved token runs out and where to
            renew it, so an hour-old token is refreshed quietly instead of refused."""

            async def _initialize(self):
                await super()._initialize()
                tokens = self.context.current_tokens
                if tokens is not None:
                    at = storage.expires_at()
                    # Never recorded (saved before Mavo kept it): renewed once, which records it.
                    self.context.token_expiry_time = (
                        at if at is not None else (1.0 if tokens.refresh_token else None)
                    )
                if self.context.oauth_metadata is None:
                    self.context.oauth_metadata = storage.auth_metadata()
                if (
                    self.context.oauth_metadata is None
                    and not self.context.is_token_valid()
                    and self.context.can_refresh_token()
                ):
                    # Connected before Mavo kept it: look it up once, so the renewal goes to
                    # the server's real token address rather than a guess.
                    found = await _find_auth_metadata(server.url)
                    if found is not None:
                        self.context.oauth_metadata = found
                        storage.keep_metadata(found)

        return Renewing(
            server_url=server.url,
            client_metadata=OAuthClientMetadata(
                client_name="Mavo",
                redirect_uris=[REDIRECT_URI],
                grant_types=["authorization_code", "refresh_token"],
                response_types=["code"],
                token_endpoint_auth_method="none",
                scope=server.scope,
            ),
            storage=storage,
            redirect_handler=open_browser,
            callback_handler=callback.wait if callback else _no_browser,
        )

    async def connect(self, key):
        """Opens the browser to sign in (when needed), then lists the server's tools."""
        server = SERVERS[key]
        if server.client_id_env and not self.client_id(key):
            raise McpError(f"{server.name} needs a {server.name} app's client ID first.")
        self.signing_in[key] = {"state": "starting"}
        callback = Callback(server.name)
        try:
            await callback.start()
        except OSError as exc:
            self.signing_in[key] = {"state": "error", "error": "Mavo's sign-in listener could not start (port 47821 is in use)."}
            raise McpError(self.signing_in[key]["error"]) from exc
        storage = Storage(self.credentials, server, self.client_id(key))
        try:
            tools, info = await self._session(server, storage, callback, lambda s: s.list_tools())
        except Exception as exc:  # noqa: BLE001 - said plainly in Connect
            message = _plain(exc, server)
            self.signing_in[key] = {"state": "error", "error": message}
            raise McpError(message) from exc
        finally:
            await callback.stop()
        listed = _listed(tools)
        self.tools[key] = listed
        self._index(key)
        self._save_account(key, {
            "connected": True,
            "workspace": (info or {}).get("name"),
            "subject": (info or {}).get("name") or key,
            "tools": listed,
            "described": True,
        })
        self.signing_in[key] = {"state": "done"}
        return self.status(key)

    def disconnect(self, key):
        Storage(self.credentials, SERVERS[key]).forget()
        self._save_account(key, None)
        self.tools[key] = []
        self._index(key)
        self.signing_in.pop(key, None)

    async def _session(self, server, storage, callback, work):
        import httpx2
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        auth = self._provider(server, storage, callback)
        async with httpx2.AsyncClient(auth=auth, timeout=CALL_SECONDS, follow_redirects=True) as http:
            async with streamable_http_client(server.url, http_client=http) as streams:
                read, write = streams[0], streams[1]
                async with ClientSession(read, write) as session:
                    init = await session.initialize()
                    info = getattr(init, "serverInfo", None) or getattr(init, "server_info", None)
                    result = await work(session)
        # Where it signs in, kept for the next call's refresh (found once, by a full sign-in).
        storage.keep_metadata(getattr(auth.context, "oauth_metadata", None))
        return result, {"name": getattr(info, "name", None)} if info else None

    def query_arguments(self, operation, text):
        """A search tool's arguments from words alone, under the name its server gives its
        query ("query" for Notion and Slack today). For Gather: setup saved only the words."""
        self.ensure_loaded()
        server, op = OPERATIONS[operation]
        tool = self.resolve(server.key, op, {t["name"]: t for t in self.tools.get(server.key, [])})
        schema = (tool or {}).get("inputSchema") or {}
        props = schema.get("properties") or {}
        for key in ("query", "search_query", "q", "text", "keywords"):
            if key in props:
                return {key: text}
        named = [
            k for k in schema.get("required") or [] if (props.get(k) or {}).get("type") == "string"
        ]
        return {named[0] if named else "query": text}

    # calling a tool -----------------------------------------------------------------------
    async def call(self, operation, arguments):
        self.ensure_loaded()
        server, op = OPERATIONS[operation]
        if not self.connected(server.key):
            raise McpRefused(f"Connect {server.name} in Connect first.")
        names = {t["name"]: t for t in self.tools.get(server.key, [])}
        tool = self.resolve(server.key, op, names)
        if tool is None:
            raise McpRefused(f"{server.name} does not offer '{op.label}' to this account.")
        schema = tool.get("inputSchema") or {}
        if schema:
            import jsonschema

            try:
                jsonschema.validate(arguments, schema)
            except jsonschema.ValidationError as exc:
                raise McpRefused(f"{op.label}: {exc.message[:300]}") from exc
        storage = Storage(self.credentials, server, self.client_id(server.key))
        stale = not (self.account(server.key) or {}).get("described")

        async def work(session):
            result = await session.call_tool(tool["name"], arguments)
            # Saved before Mavo kept each action's full instructions: read them again, once.
            fresh = await session.list_tools() if stale else None
            return result, fresh

        try:
            (result, fresh), _ = await asyncio.wait_for(
                self._session(server, storage, None, work), CALL_SECONDS
            )
        except TimeoutError as exc:
            raise McpError(f"{server.name} did not answer in time.") from exc
        except Exception as exc:  # noqa: BLE001
            message = _plain(exc, server)
            # Signing in happens before anything is sent: certainly not done.
            refused = message.endswith((" Connect it again.", " Connect again in Connect.")) or (
                " refused access" in message
            )
            raise (McpRefused if refused else McpError)(message) from exc
        if fresh is not None:
            self._relist(server.key, fresh)
        text = "\n".join(getattr(c, "text", "") for c in result.content if getattr(c, "text", None))
        structured = getattr(result, "structuredContent", None) or getattr(result, "structured_content", None)
        if getattr(result, "is_error", None) or getattr(result, "isError", None):
            raise McpRefused(f"{server.name}: {text[:400] or 'the tool reported an error'}")
        return {"text": text[:20000], "data": structured, "tool": tool["name"],
                "untrusted": True, "verification": "adapter_reported"}


def _listed(tools) -> list[dict]:
    """A server's tools as kept: name, its own instructions, arguments and hints."""
    return [
        {"name": t.name, "description": (t.description or "")[:DESCRIPTION_CHARS],
         "inputSchema": getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {},
         "annotations": t.annotations.model_dump(exclude_none=True) if t.annotations else {}}
        for t in tools.tools
    ]


async def _find_auth_metadata(server_url: str):
    """The sign-in server's published details for an MCP server; None when they can't be read."""
    import httpx2
    from mcp.client.auth.utils import (
        build_oauth_authorization_server_metadata_discovery_urls,
        build_protected_resource_metadata_discovery_urls,
        handle_auth_metadata_response,
        handle_protected_resource_response,
    )

    try:
        async with httpx2.AsyncClient(timeout=10, follow_redirects=True) as http:
            auth_server = None
            for url in build_protected_resource_metadata_discovery_urls(None, server_url):
                prm = await handle_protected_resource_response(await http.get(url))
                if prm and prm.authorization_servers:
                    auth_server = str(prm.authorization_servers[0])
                    break
            urls = build_oauth_authorization_server_metadata_discovery_urls(auth_server, server_url)
            for url in urls:
                ok, metadata = await handle_auth_metadata_response(await http.get(url))
                if metadata is not None:
                    return metadata
                if not ok:
                    break
    except Exception as error:  # noqa: BLE001 - the renewal falls back to the usual address
        logger.info("Could not read sign-in details for %s: %s", server_url, error)
    return None


async def _no_browser():
    raise McpError("The sign-in has expired. Connect again in Connect.")


def _root(exc):
    """The real error inside an exception group ("unhandled errors in a TaskGroup")."""
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return exc


def _plain(exc, server) -> str:
    exc = _root(exc)
    logger.warning("%s connector error: %s", server.name, exc.__class__.__name__, exc_info=exc)
    said = str(exc) or exc.__class__.__name__
    if "401" in said or "invalid_token" in said or "expired" in said.lower():
        return f"{server.name} sign-in has expired. Connect it again."
    if "403" in said:
        return f"{server.name} refused access. {server.needs_admin}".strip()
    if "redirect" in said.lower():
        return f"{server.name} did not accept Mavo's sign-in address ({REDIRECT_URI})."
    return f"{server.name} could not be reached: {said[:200]}"
