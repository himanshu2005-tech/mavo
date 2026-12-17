# ruff: noqa: E501
"""Scoped desktop tools. No shell interpreters or personal browser profiles. Scripts run only as
project runs (see projects.py): inside a Mavo project folder, after the person's approval."""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import ipaddress
import json
import os
import re
import shutil
import socket
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

import psutil
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from mavo.browser_proxy import PublicBrowserProxy, same_site
from mavo.projects import Projects
from mavo.session_keeper import free_port, keep_session_cookies

# A currency sign drawn apart from its number ("$" above "0.58" in a big balance figure) read
# as two lines, and the credits agent reported the purchases table instead of the balance.
_SPLIT_AMOUNT = re.compile(r"(^|\n)[ \t]*([$₹€£¥])[ \t]*\n[ \t]*(\d[\d,]*(?:\.\d+)?)(?=[ \t]*(?:\n|$))")


def joined_amounts(text: str) -> str:
    """Page text with each split amount put back together: "$\\n0.58" is "$0.58"."""
    return _SPLIT_AMOUNT.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}", text or "")


def kill_tree(pid: int) -> None:
    """Stops a command and everything it started (npm, a dev server, a build's children)."""
    try:
        parent = psutil.Process(pid)
        family = [*parent.children(recursive=True), parent]
    except psutil.Error:
        return
    for process in family:
        try:
            process.kill()
        except psutil.Error:
            pass


# An element on the page: e<number>, or f<frame>_e<number> inside a frame. Numbers are never
# reused while the browser is open (see DesktopActions.snapshot), so a ref from an older read
# either still means the very same element or is refused; it can never quietly mean another.
REF_PATTERN = r"^(?:f[0-9]{1,2}_)?e[0-9]{1,6}$"
REF_LIMIT = 900000  # numbering starts over (with every old ref refused) past this


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @model_validator(mode="before")
    @classmethod
    def blank_is_not_given(cls, data):
        """An optional field sent empty ("find": "") means it was not given. A placement scout's
        page reads carried "find": "" and the whole run failed as an invalid reply, after it had
        read five pages. Required fields are untouched: an empty one is still refused."""
        if not isinstance(data, dict):
            return data
        return {
            key: value
            for key, value in data.items()
            if not (
                isinstance(value, str)
                and not value.strip()
                and key in cls.model_fields
                and not cls.model_fields[key].is_required()
            )
        }


def sequence_script(steps: list[str]) -> str:
    """One PowerShell script running `steps` in order: each announced, each checked, stopping at
    the first that fails (an error, or a program's non-zero exit) and saying which."""
    lines = ["$ErrorActionPreference = 'Stop'"]
    for n, step in enumerate(steps, 1):
        label = step.splitlines()[0][:80].replace("'", "''")
        lines += [
            f"Write-Output '--- step {n} of {len(steps)}: {label}'",
            "$global:LASTEXITCODE = 0",
            "try {",
            step,
            '} catch { Write-Output "step '
            + str(n)
            + ' failed: $($_.Exception.Message)"; exit 1 }',
            f'if ($LASTEXITCODE -ne 0) {{ Write-Output "step {n} failed (exit $LASTEXITCODE)"; '
            "exit $LASTEXITCODE }",
        ]
    lines.append(f"Write-Output '--- all {len(steps)} steps done'")
    return "\n".join(lines)


READY_CHECKS = {
    "git.status", "git.diff", "git.log", "git.branches", "python.version", "node.version",
    "system.info",
}


class TerminalArgs(ToolArgs):
    # A ready-made read-only check, or any command line (`shell`). A shell command is checked by
    # a separate safety reviewer first; anything risky waits for the person (terminal_safety).
    command: (
        Literal[
            "git.status",
            "git.diff",
            "git.log",
            "git.branches",
            "python.version",
            "node.version",
            "system.info",
        ]
        | None
    ) = Field(
        default=None,
        description="Only one of these ready-made checks; any other command goes in `shell`.",
    )
    shell: str | None = Field(
        default=None,
        min_length=1,
        max_length=4000,
        description="Any PowerShell command line, the usual way to run a command, check "
        "something or install an app (winget search <name>, then winget install --id <id> -e "
        "--silent --accept-package-agreements --accept-source-agreements). Run in `folder`. "
        "An app winget does not have: download its installer from the app's own site with the "
        "browser (it is saved in the workplace's Downloads folder), then run it here with "
        "Start-Process -Wait, adding its silent switch when it has one (/S, /quiet or /silent). "
        "Non-interactive: no prompts, "
        "no editors, no servers that never exit. Checked by a safety reviewer before it runs. "
        "To check an app is installed, look it up where Windows lists installed apps, not in "
        "Program Files only (most installers put an app in the user's own AppData): "
        "Get-ItemProperty 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*',"
        "'HKLM:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*',"
        "'HKLM:\\Software\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*' "
        "| Where-Object DisplayName -like '*Name*' | Select-Object DisplayName, InstallLocation "
        "(match names loosely, with wildcards: spaces, capitals and word order vary). "
        "To remove an app: winget uninstall --id <id> -e --silent, or for an app winget lists "
        "by name only, its UninstallString from that list (msiexec /x {...} /qn, or the "
        "uninstaller with its silent switch). An app installed for all users needs Windows' "
        "admin prompt: winget shows it; a hidden msiexec fails without one and says nothing. "
        "Never trust 'started' or exit code 0 alone: after any install or removal, look the app "
        "up again and report each one by what that check shows.",
    )
    steps: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=25,
        description="Several PowerShell commands to run one after another in `folder` (instead "
        "of `shell`), each its own step: it stops at the first that fails, and the output says "
        "which step said what. The whole sequence is checked by the safety reviewer first.",
    )
    folder: str = Field(
        min_length=1,
        max_length=1024,
        description="The folder it runs in (in a task, leave it out for Mavo's workplace "
        "folder).",
    )
    timeout_seconds: int = Field(default=120, ge=5, le=900)

    @model_validator(mode="before")
    @classmethod
    def sequence(cls, data):
        """Steps become one script, run in order and stopped at the first failure, so it is
        reviewed, approved and run as the whole it is."""
        if isinstance(data, dict) and not data.get("shell"):
            # A command line written under "command" or "cmd" is a shell command: a model wrote
            # {"command": "winget install ..."}, was refused twice and gave up on the terminal.
            for key in ("command", "cmd"):
                said = data.get(key)
                if isinstance(said, str) and said.strip() and said not in READY_CHECKS:
                    data = {k: v for k, v in data.items() if k != key} | {"shell": said}
                    break
        if isinstance(data, dict) and data.get("steps") and not data.get("shell"):
            steps = [str(s).strip() for s in data["steps"] if str(s).strip()]
            if steps:
                data = {**data, "shell": sequence_script(steps)}
        return data

    @model_validator(mode="after")
    def one_command(self):
        if (self.command is None) == (self.shell is None):
            raise ValueError("Give either a ready-made command or a shell command line")
        return self


class BrowserOpen(ToolArgs):
    url: str = Field(min_length=1, max_length=2048)

    @field_validator("url")
    @classmethod
    def public_https(cls, value):
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.port not in {None, 443}
        ):
            raise ValueError("Use a public HTTPS URL without credentials")
        return value


class BrowserFetch(BrowserOpen):
    """Read one public page or PDF without the browser (web_fetch.py)."""


# Labels Mavo will never click while finding a page, whatever the Crew asks.
DANGEROUS = re.compile(
    r"\b(?:delete|remove|sign ?out|log ?out|logout|pay|purchase|buy|checkout|subscribe|unsubscribe"
    r"|cancel|confirm|top ?up|deactivate|revoke|reset|submit|send|apply|withdraw|transfer|order"
    r"|add (?:credits?|funds?|money|balance)|recharge|upgrade|renew)\b",
    re.I,
)
# A dialog that warns about something irreversible is declined; ordinary "Are you sure?" is accepted.
DESTRUCTIVE_DIALOG = re.compile(
    r"\b(?:delete|remove|erase|permanent(?:ly)?|cannot be undone|can't be undone|deactivate"
    r"|close (?:your )?account|cancel (?:your )?(?:subscription|order)|pay|purchase|buy|checkout"
    r"|transfer|withdraw|unsubscribe)\b",
    re.I,
)
NAV_SYNONYMS = {
    "credits": {"credit", "balance", "billing", "usage", "wallet"},
    "credit": {"credits", "balance", "billing", "usage", "wallet"},
    "balance": {"credits", "billing", "wallet", "usage"},
    "billing": {"payments", "invoices", "plan", "credits"},
    "profile": {"account", "settings", "user"},
    "account": {"profile", "settings"},
    "settings": {"preferences", "account", "configuration"},
    "docs": {"documentation", "guide", "api", "help"},
    "pricing": {"plans", "price", "billing"},
    "jobs": {"careers", "openings", "listings", "placements", "opportunities"},
    "messages": {"inbox", "chat", "mail"},
    "orders": {"purchases", "history"},
    "usage": {"activity", "logs", "analytics"},
    "keys": {"api", "tokens", "credentials"},
}
# Pages about a thing (docs, guides, the blog), not the thing in the person's account.
DOCS_PATH = re.compile(r"/(?:docs?|documentation|blog|guides?|help|changelog|faq)(?:/|$|#)", re.I)
DOCS_WORDS = {"doc", "docs", "documentation", "blog", "guide", "guides", "help", "changelog",
              "faq", "article", "tutorial"}
OPENER = re.compile(r"\b(?:profile|account|menu|user|avatar|settings|more|options|me)\b", re.I)
# A link that starts another program (mailto:, tel:, an app's own scheme), never a page of the
# site. The browser hands these to the operating system, which opens the person's mail app.
APP_LINK = re.compile(r"^\s*(?!https?:|javascript:)[a-z][a-z0-9+.-]*:", re.I)
EMAIL_LABEL = re.compile(r"^\S+@\S+\.\S+$")

SEARCH_HOST = "html.duckduckgo.com"
# Looking at the page, never acting on it: allowed on Mavo's own search results page.
READ_ONLY_PAGE = {"browser.read", "browser.scroll", "browser.wait", "browser.screenshot"}
# What a click pressed: a plain link to a page, or a button / form control that may change things.
PRESSED = """el => {
  const a = el.closest('a[href]');
  const form = el.closest('form');
  return {
    tag: el.tagName.toLowerCase(),
    text: (el.innerText || el.value || el.getAttribute('aria-label') || '').trim().slice(0, 80),
    link: !!(a && /^https?:/i.test(a.href)) && !(el.closest('button,[type=submit],[type=button]')),
    submits: !!(el.matches('button,[type=submit],input[type=image]') && form),
  };
}"""
# browser.navigate goals that move through the browser's own history instead of finding a link.
HISTORY_GOALS = {
    **dict.fromkeys(
        ("back", "go back", "previous page", "previous", "back to the list", "back to list"),
        "back",
    ),
    **dict.fromkeys(("forward", "go forward", "next in history"), "forward"),
}


class BrowserSearch(ToolArgs):
    """A web search through one fixed engine. The model supplies words, never a URL."""

    query: str = Field(min_length=1, max_length=300)
    # Only results from the last day, week, month or year: "latest", "today", prices, news.
    recent: Literal["day", "week", "month", "year"] | None = None

    @field_validator("query")
    @classmethod
    def plain_words(cls, value):
        if any(ord(ch) < 32 for ch in value):
            raise ValueError("Search with plain words")
        return " ".join(value.split())


SITE_FILTER = re.compile(r"\s*\bsite:\S+", re.I)
FILLER_WORDS = frozenset("a an the of for in on to and or with by at from about is are".split())


def plain_query(query: str) -> str:
    """A search's words without the operators a plain search page may not understand: OR, AND,
    NOT, brackets, quotes and minus terms. "" when there was nothing to take out."""
    words = re.sub(r'[()"\[\]{}]', " ", str(query or ""))
    kept = [
        w
        for w in words.split()
        if w.upper() not in {"OR", "AND", "NOT", "|", "&"} and not w.startswith("-")
    ]
    return " ".join(dict.fromkeys(kept))[:200]


def search_url(query, recent=None):
    from urllib.parse import quote_plus

    since = {"day": "d", "week": "w", "month": "m", "year": "y"}.get(recent or "")
    return f"https://{SEARCH_HOST}/html/?q={quote_plus(query)}" + (f"&df={since}" if since else "")


class BrowserNavigate(ToolArgs):
    """Where to go, in words ("credits", "billing", "my profile"), not how to get there."""

    goal: str = Field(min_length=2, max_length=80)

    @field_validator("goal")
    @classmethod
    def plain_goal(cls, value):
        value = " ".join(value.split())
        if any(ord(ch) < 32 for ch in value) or DANGEROUS.search(value):
            raise ValueError("Name a page to find, such as credits or settings")
        return value


class BrowserRead(ToolArgs):
    scroll: bool = False  # scroll down first so lazily loaded rows and cards appear
    # Find text on the page instead of reading all of it: each match with the words around it
    # and the ref of what to click there (Ctrl+F, for an agent).
    find: str | None = Field(default=None, min_length=1, max_length=200)
    format: Literal["structured", "html"] = "structured"
    ref: str | None = Field(default=None, pattern=REF_PATTERN)
    table_ref: str | None = Field(default=None, pattern=REF_PATTERN)
    row_offset: int = Field(default=0, ge=0, le=100000)
    row_limit: int = Field(default=60, ge=1, le=100)
    filters: list[TableFilter] = Field(default_factory=list, max_length=5)
    # A question about a picture of what is on screen (sight.py), for what the text view cannot
    # show: a chart, a canvas, icon-only buttons. One AI call; the answer comes back in words.
    look: str | None = Field(default=None, min_length=3, max_length=300)

    @model_validator(mode="after")
    def compatible_read(self):
        if self.look and (self.find or self.format == "html" or self.table_ref):
            raise ValueError("Look on its own (or with scroll), not with find or a table query")
        if self.format == "html" and (
            not self.ref or self.find or self.table_ref or self.filters or self.row_offset
        ):
            raise ValueError("HTML needs one latest-read ref, without find or table filters")
        if self.ref and self.format != "html":
            raise ValueError("Use format:html with ref for a targeted fragment")
        if self.filters and not self.table_ref:
            raise ValueError("Choose a table_ref before filtering its columns")
        if self.find and (self.table_ref or self.filters or self.row_offset):
            raise ValueError("Use either find or a structured table query")
        return self


class TableFilter(ToolArgs):
    column: int | str = Field(description="Zero-based column index or exact, unambiguous header")
    operator: Literal["equals", "contains"] = "equals"
    value: str = Field(min_length=1, max_length=300)

    @field_validator("column")
    @classmethod
    def bounded_column(cls, value):
        if isinstance(value, int) and not 0 <= value < 40:
            raise ValueError("Column index must be between 0 and 39")
        if isinstance(value, str) and not 0 < len(value.strip()) <= 200:
            raise ValueError("Give a bounded nonempty column header")
        return value


BrowserRead.model_rebuild()


class BrowserElement(ToolArgs):
    """Point at something on the page: a `ref` from the latest browser.read (preferred, exact),
    or a CSS `selector` when a Crew was set up with one."""

    ref: str | None = Field(default=None, pattern=REF_PATTERN)
    selector: str | None = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def one_target(self):
        if bool(self.ref) == bool(self.selector):
            raise ValueError("Give either ref or selector")
        return self


class BrowserFill(BrowserElement):
    text: str = Field(max_length=4000)


class BrowserUpload(BrowserElement):
    """Attach one of the person's saved files (by its name, as listed in their saved files) to
    a file field: a résumé on a job application. Never any other file on the PC."""

    file: str = Field(min_length=1, max_length=160)


class BrowserSelect(BrowserElement):
    option: str = Field(min_length=1, max_length=200)


class BrowserDrag(BrowserElement):
    """Drag the element (`ref` or `selector`) either onto another element (`to_ref` or
    `to_selector`) or by a distance in pixels (`dx`, `dy`), such as a slider handle."""

    to_ref: str | None = Field(default=None, pattern=REF_PATTERN)
    to_selector: str | None = Field(default=None, min_length=1, max_length=500)
    dx: int | None = Field(default=None, ge=-3000, le=3000)
    dy: int | None = Field(default=None, ge=-3000, le=3000)

    @model_validator(mode="after")
    def one_destination(self):
        onto = bool(self.to_ref) + bool(self.to_selector)
        by = self.dx is not None or self.dy is not None
        if onto + by != 1:
            raise ValueError("Give one destination: to_ref, to_selector, or dx/dy")
        return self


class BrowserPress(ToolArgs):
    key: Literal["Enter", "Tab", "Escape", "ArrowDown", "ArrowUp", "PageDown", "PageUp", "Space"]


class BrowserScroll(ToolArgs):
    direction: Literal["down", "up", "top", "bottom"] = "down"


class BrowserWait(ToolArgs):
    """Wait for something to be true instead of guessing a time: some `text` to appear, some
    text to be `gone` (a "Loading…" spinner), the address to contain `url`, or the network to go
    `idle`. `seconds` is then the most it waits (10 by default); alone it is a plain pause. The
    result says whether the condition was met, never a silent pass."""

    seconds: float | None = Field(default=None, ge=0.5, le=30)
    text: str | None = Field(default=None, min_length=1, max_length=200)
    gone: str | None = Field(default=None, min_length=1, max_length=200)
    url: str | None = Field(default=None, min_length=1, max_length=300)
    idle: bool = False


class BrowserScreenshot(ToolArgs):
    """A picture of the page as it is now, saved as a PNG in the workplace's Screenshots folder:
    the visible part, the `whole` page, one picture on it by what it shows (`of`: "UPI QR code"),
    or one element by `ref` from the latest browser.read. Send it on with user.remind
    {"picture"}, whatsapp.send_file or an email."""

    name: str | None = Field(
        default=None, max_length=60, description="A short file name, such as 'upi-qr'."
    )
    of: str | None = Field(
        default=None,
        max_length=120,
        description="Words for one picture on the page (its alt text, label or the words beside "
        "it), such as 'QR code'. With none matching, the page's largest picture is taken.",
    )
    ref: str | None = Field(default=None, pattern=REF_PATTERN)
    whole: bool = Field(default=False, description="The whole page, not only what is in view.")


class WindowTarget(ToolArgs):
    window_id: int = Field(gt=0)
    process_id: int = Field(gt=0)
    process_started: float = Field(gt=0)


class WindowText(WindowTarget):
    text: str = Field(min_length=1, max_length=2000)


class WindowKey(WindowTarget):
    key: Literal["enter", "tab", "escape", "ctrl+a"]


DESKTOP_MODELS = {
    "terminal.run": TerminalArgs,
    "browser.open": BrowserOpen,
    "browser.fetch": BrowserFetch,
    "browser.search": BrowserSearch,
    "browser.navigate": BrowserNavigate,
    "browser.read": BrowserRead,
    "browser.click": BrowserElement,
    "browser.double_click": BrowserElement,
    "browser.hover": BrowserElement,
    "browser.drag": BrowserDrag,
    "browser.fill": BrowserFill,
    "browser.upload": BrowserUpload,
    "browser.select": BrowserSelect,
    "browser.press": BrowserPress,
    "browser.scroll": BrowserScroll,
    "browser.wait": BrowserWait,
    "browser.screenshot": BrowserScreenshot,
    "browser.close": ToolArgs,
    "windows.list": ToolArgs,
    "windows.focus": WindowTarget,
    "windows.minimize": WindowTarget,
    "windows.type": WindowText,
    "windows.key": WindowKey,
    "windows.sleep": ToolArgs,
    "windows.shutdown": ToolArgs,
}


def enable_shutdown_privilege() -> bool:
    """Switch on this process's SeShutdownPrivilege (held but off by default): Windows refuses to
    sleep or shut down without it."""
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    class Luid(ctypes.Structure):
        _fields_ = [("low", wintypes.DWORD), ("high", wintypes.LONG)]

    class LuidAndAttributes(ctypes.Structure):
        _fields_ = [("luid", Luid), ("attributes", wintypes.DWORD)]

    class TokenPrivileges(ctypes.Structure):
        _fields_ = [("count", wintypes.DWORD), ("privileges", LuidAndAttributes * 1)]

    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    advapi.OpenProcessToken.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    advapi.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
    advapi.AdjustTokenPrivileges.argtypes = [
        wintypes.HANDLE,
        wintypes.BOOL,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    token = wintypes.HANDLE()
    if not advapi.OpenProcessToken(
        kernel.GetCurrentProcess(), 0x0020 | 0x0008, ctypes.byref(token)
    ):
        return False
    try:
        luid = Luid()
        if not advapi.LookupPrivilegeValueW(None, "SeShutdownPrivilege", ctypes.byref(luid)):
            return False
        wanted = TokenPrivileges(1, (LuidAndAttributes * 1)(LuidAndAttributes(luid, 0x2)))
        ctypes.set_last_error(0)
        done = advapi.AdjustTokenPrivileges(token, False, ctypes.byref(wanted), 0, None, None)
        return bool(done) and ctypes.get_last_error() == 0  # 1300: not all assigned
    finally:
        kernel.CloseHandle(token)


def sleep_computer() -> dict:
    """Put the computer to sleep (Modern Standby on laptops that have only that), and say what
    really happened. The call returns when the computer wakes again."""
    from ctypes import wintypes

    privileged = enable_shutdown_privilege()
    power = ctypes.WinDLL("powrprof", use_last_error=True)
    power.SetSuspendState.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_ubyte]
    power.SetSuspendState.restype = ctypes.c_ubyte
    ctypes.set_last_error(0)
    if power.SetSuspendState(0, 0, 0):
        return {"slept": True, "woke": True}
    error = ctypes.get_last_error()
    # Refused: the screen off at least (on a Modern Standby laptop, often the way into standby).
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user.PostMessageW(
        wintypes.HWND(0xFFFF), 0x0112, 0xF170, 2
    )  # WM_SYSCOMMAND, SC_MONITORPOWER, off
    raise ValueError(
        f"Windows did not put the computer to sleep (error {error}"
        + ("" if privileged else "; the shutdown privilege could not be switched on")
        + "). The screen was turned off instead."
    )


def without_www(host):
    return host[4:] if host and host.startswith("www.") else host


def host_allowed(url, domains):
    """May a Crew go to this page? The host must be one it was given, apart from the leading
    "www.": example.com and www.example.com are one site, and many sites redirect from one to the
    other, so a Crew allowed one must not be refused the page it was just sent to."""
    parsed = urlsplit(url)
    return (
        parsed.scheme == "https"
        and (
            parsed.hostname in domains
            or without_www(parsed.hostname) in {without_www(d) for d in domains}
        )
        and parsed.port in {None, 443}
        and not parsed.username
        and not parsed.password
    )


def page_allowed(operation, url, domains, unrestricted=False):
    """May this step be taken on the page the browser is on? Mavo's own search results may
    always be looked at: reaching them took an allowed search, and reading them is how the agent
    picks a listing. A Job Scout allowed to search, and to read seven job sites, was refused its
    own results page every run ("The current page is outside the approved scope")."""
    if unrestricted or host_allowed(url, domains):
        return True
    return operation in READ_ONLY_PAGE and host_allowed(url, [SEARCH_HOST])


# Some sites cannot be used without the hosts they hand the browser to. Microsoft Forms, for one,
# answers forms.office.com with a redirect to login.microsoftonline.com and lands on
# forms.cloud.microsoft: a Crew allowed only forms.office.com was stopped at the first redirect,
# signed in or not. Allowing such a site allows its own sign-in and landing hosts too.
MICROSOFT_SUFFIXES = (
    "office.com",
    "microsoft.com",
    "cloud.microsoft",
    "microsoftonline.com",
    "live.com",
)
# The sign-in pages and where their scripts and styles come from. Without the second line the page
# loads empty (blank "Sign in to your account") whenever a job is limited to certain sites.
MICROSOFT_SIGN_IN = (
    "login.microsoftonline.com",
    "login.live.com",
    "login.microsoft.com",
    "aadcdn.msauth.net",
    "aadcdn.msftauth.net",
)
MICROSOFT_FORMS = ("forms.office.com", "forms.cloud.microsoft", "forms.microsoft.com")


def with_companions(domains):
    result = list(domains)

    def under(host, suffixes):
        return any(host == s or host.endswith("." + s) for s in suffixes)

    if any(under(d, MICROSOFT_SUFFIXES) for d in domains):
        result += [h for h in MICROSOFT_SIGN_IN if h not in result]
    if any(d in MICROSOFT_FORMS for d in domains):
        result += [h for h in MICROSOFT_FORMS if h not in result]
    return result


async def public_host(host):
    addresses = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses or any(
        not ipaddress.ip_address(address[4][0]).is_global for address in addresses
    ):
        raise ValueError("Browser actions cannot access local or private networks")
    return next(
        (address[4][0] for address in addresses if address[0] == socket.AF_INET), addresses[0][4][0]
    )


BROWSERS = {
    # label -> (Windows ProgId prefix, install locations under Program Files / LocalAppData)
    "Edge": ("MSEdgeHTM", [r"Microsoft\Edge\Application\msedge.exe"]),
    "Chrome": ("ChromeHTML", [r"Google\Chrome\Application\chrome.exe"]),
    "Brave": ("BraveHTML", [r"BraveSoftware\Brave-Browser\Application\brave.exe"]),
}


def work_area():
    """The main screen's usable area (left, top, right, bottom), without the taskbar."""
    if os.name != "nt":
        return (0, 0, 1920, 1080)
    from ctypes import wintypes

    rect = wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0)  # SPI_GETWORKAREA
    return (rect.left, rect.top, rect.right, rect.bottom)


def default_window(area):
    """Where a new sign-in window goes: comfortably inside the screen, never off its edge."""
    left, top, right, bottom = area
    width, height = min(1280, right - left - 120), min(820, bottom - top - 70)
    return (left + 60, top + 30, width, height)


def fit_on_screen(rect, area):
    """None when a window is comfortably on the screen; otherwise a rectangle (x, y, width, height)
    that is. A window left mostly beyond an edge (the off-screen position Mavo's background
    browser uses is remembered by the profile) must not be where the person cannot reach it."""
    left, top, right, bottom = rect
    a_left, a_top, a_right, a_bottom = area
    width, height = right - left, bottom - top
    seen_w = max(0, min(right, a_right) - max(left, a_left))
    seen_h = max(0, min(bottom, a_bottom) - max(top, a_top))
    if width > 0 and height > 0 and seen_w >= 0.6 * width and seen_h >= 0.6 * height:
        return None
    return default_window(area)


def installed_browsers():
    found = {}
    for label, (_, paths) in BROWSERS.items():
        for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            root = os.environ.get(base)
            for relative in paths:
                if root and (Path(root) / relative).exists():
                    found[label] = str(Path(root) / relative)
                    break
            if label in found:
                break
    return found


def default_browser():
    """The engine behind the user's default browser, used only as an engine: Mavo always runs it
    with its own private profile, never the user's. If that browser cannot be found (or is
    Firefox, which cannot be driven this way) the first installed Chromium browser is used."""
    progid = ""
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice",
        ) as key:
            progid = winreg.QueryValueEx(key, "ProgId")[0]
    except (ImportError, OSError):
        pass
    installed = installed_browsers()
    preferred = next(
        (label for label, (prefix, _) in BROWSERS.items() if progid.startswith(prefix)), None
    )
    for label in [preferred, *BROWSERS]:
        if label in installed:
            return {"label": label, "executable_path": installed[label]}
    # Last resort: let Playwright resolve Edge itself.
    return {"label": "Edge", "channel": "msedge"}


# Text that usually means "still loading" or "genuinely nothing": wait longer before trusting it.
EMPTY_HINT = re.compile(
    r"\b0\s+(?:\w+\s+)?(?:listed|found|results?|items?|jobs?)\b"
    r"|loading|please wait|no (?:results|jobs)",
    re.I,
)
CAPTCHA = re.compile(
    r"verify (?:you(?:'|\u2019)re|you are) (?:a )?human|captcha|are you a robot"
    r"|security check",
    re.I,
)
# A site turning requests away for a while ("Sorry, we're not able to serve your requests this
# quickly"): retrying at once only makes it worse. Checked on short pages only.
RATE_LIMITED = re.compile(
    r"too many requests|rate[- ]limit|not able to serve your requests this quickly"
    r"|requests? (?:too|so) (?:quickly|fast)|slow down|\b429\b",
    re.I,
)
TRACKING_COOKIE = re.compile(
    r"_ga|_gid|_gat|_gcl|_fb|_hj|__utm|_cl[ik]|_uet|_dd_|ajs_|amp_|mp_|NID$|IDE$|__cf|cf_|"
    r"optanon|cookieconsent|cookie_?(?:consent|notice|policy)|_GRECAPTCHA|visitor|tracking",
    re.I,
)
# Seconds an action may take before the page is declared stuck (the rest get 80).
# Actions whose result says what they changed (see DesktopActions.effect_of).
EFFECT_CHECKED = {
    "browser.click",
    "browser.double_click",
    "browser.hover",
    "browser.press",
    "browser.select",
    "browser.drag",
}
# Actions on the page as a whole, captioned at the top of the page for whoever watches.
PAGE_CAPTIONED = {
    "browser.read",
    "browser.scroll",
    "browser.press",
    "browser.wait",
    "browser.navigate",
}
# A download saves in the background for up to DOWNLOAD_LIMIT seconds; an action's result waits
# for it only DOWNLOAD_WAIT seconds (within the action's own ceiling), and a larger file is
# reported by the next action's result.
DOWNLOAD_LIMIT, DOWNLOAD_WAIT = 900, 45
BROWSER_LIMITS = {"browser.open": 130, "browser.search": 130, "browser.navigate": 170}
SESSION_ENDED = re.compile(
    r"\b(?:session|login|log-?in|sign-?in)\b[^.\n]{0,40}\b(?:timed out|time out|expired|no longer valid)\b"
    r"|\b(?:timed out|expired)\b[^.\n]{0,40}\b(?:sign|log) ?in again"
    r"|please (?:sign|log) ?in again|you (?:have been|were|are) (?:signed|logged) out",
    re.I,
)


# The middle of a single sign-on (the site sends the browser to the identity provider, which sends
# it straight back): such an address is not where the person is going to stay.
AUTH_HOP = re.compile(r"/oauth2?/|/authorize\b|/signin-oidc|/saml2?\b|/sso/|/connect/", re.I)
SIGN_IN_FIELD = "input[type=password], input[type=email], input[name=loginfmt]"

# A page that loaded but reports its own failure: worth one reload before anyone trusts it.
SITE_ERROR = re.compile(
    r"failed to load|something went wrong|error (?:while )?loading|could not (?:load|be loaded)"
    r"|unable to load|try again later|temporarily unavailable",
    re.I,
)


async def verify_typed_field(element, text):
    """Do not report a successful fill when a controlled form discards the value.

    Never submits the form. A CAPTCHA, validation error or changed page still needs
    an explicit subsequent read/action under the saved browser policy.
    """
    script = "el => el.isContentEditable ? el.textContent : el.value"
    actual = await element.evaluate(script)
    if actual == text:
        return
    await element.press("ControlOrMeta+A", timeout=5000)
    await element.press_sequentially(text, delay=20, timeout=max(8000, len(text) * 70))
    actual = await element.evaluate(script)
    if actual != text:
        raise ValueError(
            "The form did not retain the typed value. Read the page for field validation or fresh refs before submitting. Nothing was submitted."
        )


class DesktopActions:
    close_patience = 10  # seconds each step of closing the browser may take before it is ended
    MAX_TABS = 4  # tabs a site may have open at once; one opening more than that is closed

    def __init__(self, root):
        self.root = Path(root)
        self.files_dir = None  # Mavo's data folder: its saved files are the only uploads
        self.new_tabs = []
        self.browser_lock = asyncio.Lock()
        self.context = self.playwright = self.page = None
        self.browser_owner = None
        self.active_domains = []
        self.blocked_hosts = []  # pages the browser tried to open outside the allowed sites
        self.guard = None
        self.children = set()
        self.projects = Projects(children=self.children)
        self.pinned_domains = []
        # A recording of each agent's turn in the browser (Playwright tracing): screenshots and
        # the page at every step, to replay what it did. One open part at a time.
        self.tracing = False
        self.trace_open = False
        self.loose_traces: list[Path] = []
        self.scope_guard = None
        self.proxy = None
        self.active_unrestricted = False
        self.active_tasks = set()
        self.interactive_owner = None
        self.interactive_generation = None
        self.interactive_until = 0
        self.probes = {}
        self.engine = None
        self.user_window_flag = False
        self.dialogs = []
        self.downloads = []  # files pages downloaded since the last action's result
        self.saving = set()  # downloads still being saved
        self.open_redirected = False
        self.session_hint = "unknown"  # "in", "out" or "unknown": what the last page said
        self.user_window_port = None  # the sign-in window's debug port while it is open
        self.login_link = ""  # that page's own "Sign in" link on the same site, if it had one
        self.login_lookup = None  # set by the app: hostname -> (username, password) | None
        # Refs (see REF_PATTERN): the next unused number, and for every ref handed out what it
        # was when the agent was shown it (fingerprint, page, document), to check before acting.
        self.ref_next = 0
        self.ref_info: dict[str, dict] = {}
        self.snapshot_signatures: dict[str, str | None] = {}
        self.snapshot_targets: dict[str, str] = {}
        self.last_read: dict = {"doc": None, "refs": set()}  # for marking what is [new]
        # Watching from the app (live_view.py): what is being done right now, in words.
        from mavo.live_view import LiveView

        self.live = LiveView(self)
        self.doing: dict | None = None
        # How to look at a page (observe.py): finds on one page that matched nothing in a row,
        # and whether agents can be shown a picture of the page (browser.look) yet.
        self.find_misses = {"url": None, "count": 0}
        # Looking at a picture of the page (sight.py), through the agent's own model; None when
        # nothing is wired to look with. The times each agent looked, capped per half hour.
        self.sight = None
        self.looks = {}
        # Reads of a page that came back empty in a row, per agent and page: (count, last time).
        self.blanks: dict[tuple[str, str], tuple[int, float]] = {}

    # A page rests after three empty reads in a row (an empty read, then a fresh open of it, is
    # what fixed a page that came back empty once); its whole site rests only when two of its
    # pages are resting at once. Ten minutes either way.
    BLANKS, BLANK_SITE, BLANK_PAUSE = 3, 2, 600

    @staticmethod
    def blank_read(result) -> bool:
        """A read of a page that rendered nothing at all: no text, no elements, no tables."""
        return (
            isinstance(result, dict)
            and "view" in result
            and not str(result.get("text") or "").strip()
            and not result.get("elements")
            and not result.get("tables")
        )

    def page_of(self, operation, args) -> str:
        """The page an action is about: the link it opens, else the page the browser is on."""
        url = args.get("url") if operation == "browser.open" else None
        if not url:
            page = self.page
            url = page.url if page is not None and not page.is_closed() else ""
        return urlsplit(url or "")._replace(fragment="").geturl()

    def site_of(self, operation, args) -> str:
        return (urlsplit(self.page_of(operation, args)).hostname or "").lower()

    def resting_pages(self, owner, site) -> list[str]:
        """This agent's pages of this site resting now (three empty reads in a row, lately)."""
        now, pages = time.time(), []
        for (who, url), (count, at) in list(self.blanks.items()):
            if who != owner or (urlsplit(url).hostname or "").lower() != site:
                continue
            if now - at > self.BLANK_PAUSE:
                self.blanks.pop((who, url), None)
            elif count >= self.BLANKS:
                pages.append(url)
        return pages

    def resting(self, owner, operation, args) -> str | None:
        """Why this page (or site) is not loaded now. A placement scout opened the same four
        list pages fourteen times in two minutes once they rendered empty; loading them again
        never helped. But one page that came back empty once was fixed by opening it again, and
        resting the whole site for it stopped a scout at page 4 of 7."""
        if operation not in {"browser.open", "browser.navigate", "browser.read", "browser.click"}:
            return None
        site = self.site_of(operation, args)
        if not site:
            return None
        resting = self.resting_pages(owner, site)
        if len(resting) >= self.BLANK_SITE:
            return (
                f"{site} showed empty pages again and again ({len(resting)} pages), so Mavo is "
                "not loading it for ten minutes (it may be limiting how fast it is read). Do not "
                "retry it now: report what you already read, and name the pages that could not "
                "be read because they came back empty."
            )
        url = self.page_of(operation, args)
        if url in resting and operation in {"browser.open", "browser.read"}:
            return (
                f"This page ({url}) came back empty {self.BLANKS} times in a row, so Mavo is "
                "not loading it again for ten minutes. Go on to the next page you need, and in "
                "your report name this page as not shown by the site."
            )
        return None

    def note_blank(self, owner, operation, args, result):
        if operation != "browser.read" or not isinstance(result, dict):
            return result
        url, site = self.page_of(operation, args), self.site_of(operation, args)
        if not self.blank_read(result):
            # The site shows pages: what was empty on it may show now.
            for key in [k for k in self.blanks if k[0] == owner]:
                if (urlsplit(key[1]).hostname or "").lower() == site:
                    self.blanks.pop(key, None)
            return result
        count = self.blanks.get((owner, url), (0, 0.0))[0] + 1
        self.blanks[(owner, url)] = (count, time.time())
        result["blank_page"] = True
        result["view"] = (
            "EMPTY PAGE: nothing rendered here (no text, no elements). Open this page's link "
            "again once (browser.open), and read it. If it is still empty, go on to the next "
            "page you need, and in your report name this page as not shown by the site. Never "
            "count an empty page as read.\n" + result["view"]
        )
        return result

    FILL_LOGIN = """({u, p}) => {
      const visible = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
        return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
      const pw = [...document.querySelectorAll('input[type=password]')].find(visible);
      if (!pw) return false;
      const scope = pw.form || document;
      const user = [...scope.querySelectorAll('input')]
        .filter(el => visible(el)
          && ['text', 'email', 'tel', ''].includes((el.getAttribute('type') || '').toLowerCase())
          && (el.compareDocumentPosition(pw) & Node.DOCUMENT_POSITION_FOLLOWING)).pop();
      const set = (el, v) => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, v);
        el.dispatchEvent(new Event('input', {bubbles: true}));
        el.dispatchEvent(new Event('change', {bubbles: true}));
      };
      if (user) set(user, u);
      set(pw, p);
      const form = pw.form;
      const button = (form || document).querySelector('button[type=submit], input[type=submit]');
      if (button && visible(button)) button.click();
      else if (form) { form.requestSubmit ? form.requestSubmit() : form.submit(); }
      return true;
    }"""

    async def autofill(self):
        """Fill and submit a sign-in form with the user's saved login for this exact site. Plain
        code, not a model action: the password never appears in any result or prompt."""
        if not self.login_lookup or not self.page or self.page.is_closed():
            return False
        parts = urlsplit(self.page.url)
        if parts.scheme != "https":
            return False
        login = self.login_lookup(parts.hostname)
        if not login:
            return False
        try:
            done = await self.page.evaluate(self.FILL_LOGIN, {"u": login[0], "p": login[1]})
            if done:
                await self.page.wait_for_load_state("domcontentloaded", timeout=6000)
            return bool(done)
        except Exception:
            return False

    # True when the element is (inside) a link whose address starts another program, not a page.
    OPENS_APP = """el => { const a = el.closest('a[href]');
      return !!a && !!a.protocol && !['http:', 'https:', 'javascript:'].includes(a.protocol); }"""

    # A box a web app edits itself (contenteditable), not a plain form field.
    RICH_EDITOR = """el => !['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)
      && (el.isContentEditable || el.getAttribute('role') === 'textbox')"""

    # What sits on top of the element, where a click would land: a dialog or banner by its name.
    COVERED_BY = """el => {
      el.scrollIntoView({block: 'center', inline: 'center'});
      const r = el.getBoundingClientRect();
      if (!r.width || !r.height) return {hidden: true};
      const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      if (!top || top === el || el.contains(top) || top.contains(el)) return null;
      let box = top;
      for (let n = top; n && n !== document.body; n = n.parentElement) {
        const role = n.getAttribute('role');
        if (role === 'dialog' || role === 'alertdialog' || n.getAttribute('aria-modal') === 'true') {
          box = n; break; }
      }
      const name = (box.getAttribute('aria-label') || box.innerText || '').trim()
        .replace(/\\s+/g, ' ').slice(0, 80);
      return {cover: name || box.tagName.toLowerCase()};
    }"""

    # The search engine's results: title, the real address (not the engine's redirect) and the
    # snippet. Ads are left out.
    SEARCH_RESULTS = """() => [...document.querySelectorAll('.result:not(.result--ad)')].map(r => {
      const a = r.querySelector('a.result__a'); if (!a) return null;
      let url = a.getAttribute('href') || '';
      try { const u = new URL(url, location.href); url = u.searchParams.get('uddg') || u.href; }
      catch (e) { return null; }
      const s = r.querySelector('.result__snippet');
      return {title: (a.innerText || '').trim().slice(0, 160), url,
              snippet: s ? (s.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 260) : ''};
    }).filter(x => x && /^https?:/.test(x.url) && !/duckduckgo\\.com/.test(x.url)).slice(0, 8)"""

    async def found(self, query: str) -> list[dict]:
        """The search's results. With none, what the search page showed instead is kept
        (search_page), so the model reading it says what happened (a bot check, an error, or
        truly nothing) rather than "found nothing". Mavo never tries to get around a check."""
        results = await self.search_results()
        self.search_page = ""
        plain = plain_query(query)
        if not results and plain and plain != query:
            # A query written like a database search ('(AI OR "machine learning") (intern OR
            # "entry level")') found nothing on the plain search page; its words alone do.
            try:
                await self.page.goto(search_url(plain, getattr(self, "search_recent", None)))
                results = await self.search_results()
                if results:
                    self.search_page = f"Searched again as: {plain}"
                    return results
            except Exception:  # noqa: BLE001 - the first search's page is reported below
                pass
        if not results and query:
            try:
                text = await self.body_text()
            except Exception:  # noqa: BLE001
                text = ""
            self.search_page = " ".join(text.split())[:600]
        return results

    async def search_results(self) -> list[dict]:
        """Each search hands back its own results, so a search that is followed by another one
        before a read is not lost (an agent ran five in a row and only ever saw the last)."""
        try:
            return await self.page.evaluate(self.SEARCH_RESULTS)
        except Exception:
            return []

    # The close control of a pop-up, only: never sign-up, login, "continue with" or accept.
    CLEAR_OVERLAYS = """() => {
      const vis = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
        return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
      const W = innerWidth, H = innerHeight;
      const boxes = [...document.querySelectorAll('[role=dialog], [aria-modal=true], .modal, [class*=modal], [class*=popup], [class*=overlay], [id*=modal], [id*=popup]')]
        .filter(vis);
      for (const el of document.querySelectorAll('body *')) {
        const s = getComputedStyle(el);
        if ((s.position === 'fixed' || s.position === 'sticky') && Number(s.zIndex) >= 100 && vis(el)) {
          const r = el.getBoundingClientRect();
          if (r.width * r.height > 0.2 * W * H) boxes.push(el);
        }
      }
      const word = /^\\s*(?:[×✕✖xX]|close|no,? thanks|not now|maybe later|skip|later|dismiss)\\s*$/i;
      const never = /sign|log ?in|register|continue with|accept|agree|allow|subscribe|apply|buy|pay/i;
      for (const box of boxes) {
        const controls = [...box.querySelectorAll('button, a, [role=button], span, i, div')].filter(vis);
        const close = controls.find(el => {
          const text = (el.innerText || '').trim(), label = el.getAttribute('aria-label') || '';
          const cls = (el.className && el.className.baseVal !== undefined ? el.className.baseVal : el.className) || '';
          if (never.test(text) || never.test(label)) return false;
          return word.test(text) || /^close|dismiss/i.test(label)
            || (/(^|[\\s_-])close([\\s_-]|$)|btn-close|modal-close|close-?btn|icon-close/i.test(String(cls)) && text.length < 3);
        });
        if (close) { close.click(); return (close.getAttribute('aria-label') || close.innerText || 'close').trim().slice(0, 40); }
      }
      return null;
    }"""

    # Text on the page, Ctrl+F style: visible matches only, each with the block around it and the
    # ref of the nearest thing to act on. The first match is scrolled into view.
    FIND = """(needle) => {
      const n = needle.toLowerCase(), out = [], seen = new Set();
      const shown = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
        return s.visibility !== 'hidden' && s.display !== 'none' && (r.width > 0 || r.height > 0); };
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      let node, count = 0;
      while ((node = walker.nextNode())) {
        if (!node.nodeValue || node.nodeValue.toLowerCase().indexOf(n) < 0) continue;
        const el = node.parentElement;
        if (!el || !shown(el) || el.closest('script,style,noscript')) continue;
        count++;
        let block = el;
        while (block.parentElement && block !== document.body
               && (block.innerText || '').length < 80
               && (block.parentElement.innerText || '').length < 700) block = block.parentElement;
        if (seen.has(block) || out.length >= 12) continue;
        seen.add(block);
        const target = el.closest('[data-mavo-ref]') || block.querySelector('[data-mavo-ref]');
        const text = (block.innerText || '').replace(/\\s+/g, ' ').trim();
        const at = Math.max(0, text.toLowerCase().indexOf(n) - 100);
        out.push({
          snippet: (at > 0 ? '…' : '') + text.slice(at, at + 260) + (text.length > at + 260 ? '…' : ''),
          ref: target ? target.getAttribute('data-mavo-ref') : null,
        });
        if (out.length === 1) el.scrollIntoView({block: 'center'});
      }
      return {count, matches: out};
    }"""

    async def clear_overlays(self) -> str | None:
        """Closes a pop-up over the page (Esc, then its close control), as a person would.
        Returns what it clicked, or None. Never anything but a close control."""
        with contextlib.suppress(Exception):
            await self.page.keyboard.press("Escape")
            await asyncio.sleep(0.3)
        try:
            closed = await self.page.evaluate(self.CLEAR_OVERLAYS)
        except Exception:
            return None
        if closed:
            await asyncio.sleep(0.5)
        return closed

    async def press_on(self, element, double=False):
        """Click as a person would. Something in the way (a banner, a tip, a dialog) is first
        dismissed with Escape, as a person would; if it is still there, the agent is told what it
        is, so its next step closes that instead of clicking the same spot again."""
        click = element.dblclick if double else element.click
        try:
            await click(timeout=8000)
            return
        except Exception as exc:
            if "Timeout" not in type(exc).__name__:
                raise
        await self.clear_overlays()
        try:
            await click(timeout=4000)
            return
        except Exception as exc:
            if "Timeout" not in type(exc).__name__:
                raise
            found = None
            with contextlib.suppress(Exception):
                found = await element.evaluate(self.COVERED_BY)
            if found and found.get("hidden"):
                raise ValueError(
                    "That element is hidden. Open the menu or section that holds it first, "
                    "then read the page again."
                ) from None
            if found and found.get("cover"):
                raise ValueError(
                    f'Something covers that element: "{found["cover"]}". Close or answer that '
                    "first (its close, OK or Dismiss button), then click again."
                ) from None
            raise

    SCAN = """() => {
      const vis = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
        return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'
          && r.bottom > 0 && r.right > 0; };
      const out = []; let i = 0;
      const sel = 'a[href], button, [role=button], [role=menuitem], [role=tab], [role=link], summary,'
        + ' [aria-haspopup], [aria-expanded], input[type=button]';
      for (const el of document.querySelectorAll(sel)) {
        if (!vis(el) || el.disabled) continue;
        // mailto:, tel: and app links open another program, not a page: never offer them.
        if (el.tagName === 'A' && el.protocol
            && !['http:', 'https:', 'javascript:'].includes(el.protocol)) continue;
        const aria = ((el.getAttribute('aria-label') || '') + ' ' + (el.title || '')).trim();
        const label = (el.innerText || aria || el.getAttribute('alt') || el.value || '')
          .trim().replace(/\\s+/g, ' ').slice(0, 120);
        if (el.tagName === 'A') el.removeAttribute('target');
        el.setAttribute('data-mavo-nav', String(i));
        const r = el.getBoundingClientRect();
        out.push({i, label, aria, href: el.getAttribute('href') || '', tag: el.tagName.toLowerCase(),
          pagination: !!el.closest('nav,[role=navigation],[class*="paginat" i],[aria-label*="pagination" i]'),
          popup: el.hasAttribute('aria-haspopup') || el.getAttribute('aria-expanded') === 'false',
          image: el.querySelector('img,svg') ? 1 : 0, top: Math.round(r.top), left: Math.round(r.left),
          right: Math.round(window.innerWidth - r.right)});
        if (++i >= 300) break;
      }
      return out; }"""

    async def scan(self):
        """Read the page's clickable things, tolerating a navigation that is still in flight."""
        for attempt in range(4):
            try:
                return await self.page.evaluate(self.SCAN)
            except Exception:
                if attempt == 3:
                    raise
                await self.settle(3)
        return []

    @staticmethod
    def nav_score(goal, item):
        text = " ".join([item["label"], item["aria"], item["href"]]).lower()
        if DANGEROUS.search(item["label"] + " " + item["aria"]) or re.search(
            r"logout|signout|sign-out|delete|checkout|purchase", item["href"], re.I
        ):
            return 0
        if APP_LINK.match(item["href"]) or EMAIL_LABEL.match(item["label"].strip()):
            return 0
        page = re.search(r"\bpage\s+(\d{1,5})\b", goal, re.I)
        if page:
            number = page.group(1)
            label = item.get("label", "").strip()
            aria = item.get("aria", "")
            # A page number is material: "Jobs page 2" must never become the Jobs menu.
            return (
                100
                if (
                    (label == number and item.get("pagination"))
                    or re.search(rf"\bpage\s+{re.escape(number)}\b", aria, re.I)
                )
                else 0
            )
        words = set(re.findall(r"[a-z0-9]+", text))
        goal_words = [w for w in re.findall(r"[a-z0-9]+", goal.lower()) if len(w) > 2]
        about = DOCS_PATH.search(item["href"]) or (
            # A question ("Do credits expire?", an FAQ) or a jump within the page
            # ("#insufficient-credits") is never the page asked for.
            item["label"].strip().endswith("?") or item["href"].startswith("#")
        )
        if about and not DOCS_WORDS.intersection(goal_words):
            # "credits" found the article "Insufficient credits is a 402" in the docs, and the
            # credits check read that instead of the account's balance. An article about a
            # thing is not the thing: the account menu is looked through instead.
            return 0
        synonyms = (
            set().union(*(NAV_SYNONYMS.get(w, set()) for w in goal_words)) if goal_words else set()
        )
        score = 0
        for word in goal_words:
            if word in words:
                score += 10
            elif any(word in token or token in word for token in words if len(token) > 3):
                score += 4
        score += 5 * len(synonyms & words)
        return score + (2 if score and len(item["label"]) <= 30 else 0)

    async def reached(self, goal):
        page = re.search(r"\bpage\s+(\d{1,5})\b", goal, re.I)
        if page:
            return await self.page.evaluate(
                """number => [...document.querySelectorAll(
              '[aria-current="page"], [class*="paginat" i] .active, [class*="paginat" i] .selected, '
              + '[class*="paginat" i] [aria-selected="true"], [class*="paginat" i] [aria-pressed="true"]')]
              .some(e => { const r=e.getBoundingClientRect(); return r.width>0 && r.height>0
                && ((e.innerText||'').trim() === number
                || new RegExp('\\\\bpage\\\\s+'+number+'\\\\b','i').test(e.getAttribute('aria-label')||'')); })""",
                page.group(1),
            )
        words = [w for w in re.findall(r"[a-z0-9]+", goal.lower()) if len(w) > 2]
        try:
            heading = await self.page.evaluate(
                "[...document.querySelectorAll('h1,h2,[role=heading]')].slice(0,6)"
                ".map(e => e.innerText).join(' ')"
            )
        except Exception:
            heading = ""
        haystack = (self.page.url + " " + await self.page.title() + " " + heading).lower()
        # A page called "Credits" is where "billing" was meant to lead: a synonym that appears as
        # a whole word counts as arriving, so the search stops instead of wandering on.
        tokens = set(re.findall(r"[a-z0-9]+", haystack))
        synonyms = set().union(*(NAV_SYNONYMS.get(w, set()) for w in words))
        return any(w in haystack for w in words) or bool(synonyms & tokens)

    async def navigate(self, goal, hops=4):
        numbered_page = bool(re.search(r"\bpage\s+\d{1,5}\b", goal, re.I))
        """Find a page by name the way a person would: look for a link, else open the account or
        menu button and look again, up to a few hops. Pure code, no model call; it never clicks
        anything that deletes, pays, signs out or submits."""
        steps, tried = [], set()
        start = self.page.url
        for _ in range(hops):
            self.check()
            items = await self.scan()
            ranked = sorted(
                (i for i in items if self.nav_score(goal, i) > 0 and i["i"] not in tried),
                key=lambda i: -self.nav_score(goal, i),
            )
            target = ranked[0] if ranked else None
            if numbered_page and not target:
                break  # No guessed section/menu click for a missing pagination control.
            if not target:
                header = [i for i in items if i["top"] < 140 and i["tag"] in {"a", "button"}][:8]
                for candidate in header:
                    try:
                        await self.page.locator(f'[data-mavo-nav="{candidate["i"]}"]').first.hover(
                            timeout=2000
                        )
                    except Exception:
                        continue
                    await asyncio.sleep(0.35)
                    shown = [
                        i
                        for i in await self.scan()
                        if self.nav_score(goal, i) > 0 and i["i"] not in tried
                    ]
                    if shown:
                        steps.append({"opened": (candidate["label"] or "menu")[:40]})
                        target = max(shown, key=lambda i: self.nav_score(goal, i))
                        break
            if not target:
                openers = sorted(
                    (
                        i
                        for i in items
                        if i["popup"]
                        or (
                            (i["tag"] != "a" or not i["href"] or i["href"].startswith("#"))
                            and OPENER.search(i["label"] + " " + i["aria"])
                        )
                        or (i["image"] and not i["label"] and i["top"] < 160)
                    ),
                    key=lambda i: (
                        not i["popup"],
                        not (i["top"] < 160 and i["right"] < 300),
                        i["top"],
                    ),
                )
                for opener in openers[:5]:
                    if DANGEROUS.search(opener["label"] + " " + opener["aria"]):
                        continue
                    opener_start = self.page.url
                    try:
                        await self.page.locator(f'[data-mavo-nav="{opener["i"]}"]').first.click(
                            timeout=4000
                        )
                    except Exception:
                        continue
                    await asyncio.sleep(0.7)
                    if self.page.url != opener_start:
                        await self.page.go_back(wait_until="domcontentloaded")
                        await self.settle(4)
                        continue
                    after = await self.scan()
                    found = [i for i in after if self.nav_score(goal, i) > 0]
                    if found:
                        steps.append({"opened": (opener["label"] or opener["aria"] or "menu")[:40]})
                        target = max(found, key=lambda i: self.nav_score(goal, i))
                        break
                    await self.page.keyboard.press("Escape")
            if not target:
                break
            tried.add(target["i"])
            before = self.page.url
            try:
                await self.page.locator(f'[data-mavo-nav="{target["i"]}"]').first.click(
                    timeout=6000
                )
            except Exception:
                continue
            await self.settle(8)
            steps.append(
                {
                    "clicked": (target["label"] or target["aria"] or target["href"])[:60],
                    "url": self.page.url,
                }
            )
            if numbered_page and await self.reached(goal):
                return {"reached": True, "steps": steps}
            if self.page.url == before:
                # A button that goes nowhere ("Get API Key" on a marketing page) is not progress:
                # it once ended five tries on the same homepage, each told "reached".
                steps[-1]["stayed"] = True
                continue
            if await self.reached(goal):
                return {"reached": True, "steps": steps}
        # Arrived only on a different page that matches: a homepage titled "One API for Every AI
        # Model" is not the "API keys" page just because it shares a word.
        if self.page.url != start and await self.reached(goal):
            return {"reached": True, "steps": steps}
        tried_names = ", ".join(
            dict.fromkeys(s.get("clicked") or s.get("opened") or "" for s in steps if s)
        ).strip(", ")
        return {
            "reached": False,
            "steps": steps,
            "note": (
                f"Not found from {self.page.url}"
                + (f" (tried: {tried_names})" if tried_names else "")
                + ". Do not ask for the same name again: try the name of the page that holds it "
                "(credits, billing, usage, settings, dashboard, account), or say it was not found."
            ),
        }

    TARGET_IDENTITY = r"""el => JSON.stringify([el.tagName,el.id,el.getAttribute('type')||'',el.getAttribute('name')||'',el.getAttribute('aria-label')||'',(el.innerText||'').replace(/\s+/g,' ').trim().slice(0,300),el.getAttribute('href')||'',(['radio','checkbox'].includes(el.type)&&el.getAttribute('value'))||''])"""
    SNAPSHOT = r"""(opts) => {
      opts = typeof opts === 'string' ? {prefix: opts} : (opts || {});
      const prefix = opts.prefix || '';
      const clean = t => (t || '').replace(/\s+/g, ' ').trim();
      const signature = el => JSON.stringify([el.tagName,el.id,el.getAttribute('type')||'',el.getAttribute('name')||'',el.getAttribute('aria-label')||'',clean(el.innerText).slice(0,300),el.getAttribute('href')||'',(['radio','checkbox'].includes(el.type)&&el.getAttribute('value'))||'']);
      const vis = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
        return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
      // Open shadow roots are part of the page: look inside them too.
      const deep = (sel, root = document) => {
        const out = [...root.querySelectorAll(sel)];
        for (const host of root.querySelectorAll('*')) if (host.shadowRoot) out.push(...deep(sel, host.shadowRoot));
        return out;
      };
      // Which document this is: a ref is only ever healed inside the page it came from.
      const doc = window.__mavoDoc
        || (window.__mavoDoc = Math.random().toString(36).slice(2) + Date.now().toString(36));
      if (opts.fresh) { deep('[data-mavo-ref]').forEach(e => e.removeAttribute('data-mavo-ref')); window.__mavoRefN = 0; }
      // Stable refs: an element keeps the ref it was given in an earlier read, and a new element
      // gets a number never used before in this browser (base comes from Mavo, so a new page
      // never reuses an old page's numbers). An old ref therefore means the same element or none.
      let n = Math.max(opts.base || 0, window.__mavoRefN || 0), made = 0;
      const taken = new Map();
      const ownRef = new RegExp('^' + prefix + 'e[0-9]+$');
      const refOf = el => {
        let ref = el.getAttribute('data-mavo-ref');
        // A copy a framework cloned (two elements, one ref) or a ref from another frame
        // position gets a fresh number; the original keeps its own.
        if (ref && ownRef.test(ref) && (!taken.has(ref) || taken.get(ref) === el)) {
          taken.set(ref, el); return ref; }
        if (made >= 9999) return null;
        made++; ref = prefix + 'e' + (++n); el.setAttribute('data-mavo-ref', ref); taken.set(ref, el);
        return ref; };
      const label = el => {
        const by = el.getAttribute('aria-labelledby');
        const named = by ? clean(by.split(' ').map(i => (el.getRootNode().getElementById(i) || {}).innerText || '').join(' ')) : '';
        const forLabel = el.id ? el.getRootNode().querySelector('label[for="' + CSS.escape(el.id) + '"]') : null;
        const wrapEl = el.closest('label');
        // The label's own words, without the options of a select it wraps.
        const wrap = wrapEl && (() => { const c = wrapEl.cloneNode(true);
          c.querySelectorAll('select,textarea,input,option').forEach(n => n.remove());
          return { innerText: c.textContent }; })();
        const own = el.tagName === 'INPUT' && ['button', 'submit', 'reset'].includes(el.type) ? el.value : '';
        return clean(el.getAttribute('aria-label') || named || (forLabel && forLabel.innerText)
          || (wrap && wrap.innerText) || el.getAttribute('placeholder') || own || el.innerText
          || el.title || el.getAttribute('alt') || el.name || '').slice(0, 100);
      };
      const role = el => {
        const r = el.getAttribute('role'); if (r) return r;
        const t = el.tagName.toLowerCase();
        if (t === 'a') return 'link';
        if (t === 'select') return 'select';
        if (t === 'textarea') return 'textbox';
        if (t === 'input') { const ty = el.type || 'text';
          return ['checkbox', 'radio'].includes(ty) ? ty : ['button', 'submit', 'reset'].includes(ty) ? 'button' : 'textbox'; }
        return t;
      };
      const sel = 'a[href],button,input:not([type=hidden]),select,textarea,[role=button],[role=tab],'
        + '[role=menuitem],[role=link],[role=checkbox],[role=switch],[role=option],summary,[contenteditable=true]';
      const modals = deep('[role=dialog],[role=alertdialog],dialog[open],[aria-modal=true]').filter(vis);
      const elements = []; const refNodes = new Map();
      const controls = deep(sel).sort((a,b) => Number(modals.some(d=>d.contains(b))) - Number(modals.some(d=>d.contains(a))));
      for (const el of controls) {
        if (!vis(el)) continue;
        const ref = refOf(el);
        if (!ref) break;
        refNodes.set(ref,el);
        const item = { ref, role: role(el), name: label(el), signature:signature(el) };
        if (el.tagName === 'A') { const h = el.getAttribute('href') || ''; if (h && !h.startsWith('javascript')) item.href = h.slice(0, 140); }
        if (['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)) {
          if (el.type !== 'password') item.value = (el.value || '').slice(0, 60);
          if (el.type === 'checkbox' || el.type === 'radio') item.checked = el.checked;
          if (el.tagName === 'SELECT') item.options = [...el.options].slice(0, 25).map(o => clean(o.text));
        }
        if (el.disabled || el.getAttribute('aria-disabled') === 'true') item.disabled = true;
        if (el.getAttribute('aria-expanded')) item.expanded = el.getAttribute('aria-expanded') === 'true';
        elements.push(item);
        if (elements.length >= 600) break;
      }
      // Twenty buttons all called "Apply": say which row or card each belongs to, so the agent
      // presses the right one. Also mark what is on screen now, which matters most when a long
      // page has to be shortened.
      const names = {};
      for (const e of elements) names[e.role + '|' + e.name] = (names[e.role + '|' + e.name] || 0) + 1;
      const nearOf = (el, name) => {
        const box = el.closest('tr,[role=row],li,[role=listitem],article,[role=article],fieldset,[class*=card i],[class*=item i],section,form');
        if (!box) return '';
        for (const h of box.querySelectorAll('h1,h2,h3,h4,h5,h6,[role=heading],th,td,[role=cell],[role=gridcell],label,strong,b,a')) {
          if (h === el || el.contains(h) || h.contains(el)) continue;
          const t = clean(h.innerText); if (t && t !== name) return t.slice(0, 70);
        }
        return clean((box.innerText || '').replace(el.innerText || '', '')).slice(0, 70);
      };
      let nearDone = 0;
      for (const e of elements) {
        const el = refNodes.get(e.ref);
        if (names[e.role + '|' + e.name] > 1 && nearDone++ < 400) {
          const near = nearOf(el, e.name); if (near && near !== e.name) e.near = near;
        }
        const r = el.getBoundingClientRect();
        if (r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth) e.inview = 1;
      }
      const headings = deep('h1,h2,h3,[role=heading]').filter(vis).slice(0, 14).map(h => clean(h.innerText)).filter(Boolean);
      const safeHref = el => { try { const u = new URL(el.getAttribute('href'), document.baseURI);
        if (!['http:', 'https:'].includes(u.protocol)) return null;
        u.username = ''; u.password = ''; return u.href.slice(0, 2000); } catch { return null; } };
      const tables = [];
      let tablesSeen=0;
      for (const t of deep('table,[role=table],[role=grid]')) {
        if (!vis(t))continue;
        tablesSeen++;
        if(tables.length>=6)continue;
        const tableRef=refOf(t);
        const rows = [...t.querySelectorAll('tr,[role=row]')].filter(r => vis(r) && r.closest('table,[role=table],[role=grid]') === t);
        const cellsOf = row => [...row.querySelectorAll('th,td,[role=cell],[role=gridcell],[role=columnheader],[role=rowheader]')]
          .filter(c => c.closest('tr,[role=row]') === row && vis(c)).slice(0,40);
        const headerRows = rows.filter(r => r.closest('thead') || cellsOf(r).some(c =>
          (c.tagName === 'TH' && !['row','rowgroup'].includes(c.getAttribute('scope'))) || c.getAttribute('role') === 'columnheader'));
        // Row headers (<th scope=row>) are data, not a reason to discard the row.
        const headersOnly = headerRows.filter(r => !cellsOf(r).some(c => c.tagName === 'TD' || ['cell','gridcell'].includes(c.getAttribute('role'))));
        const dataRows = rows.filter(r => !headersOnly.includes(r));
        if (!dataRows.length) continue;
        const header = headersOnly.at(-1);
        const headers = header ? cellsOf(header).map(c => clean(c.innerText).slice(0,200)) : [];
        let tableChars=0;
        const details = dataRows.slice(0,1000).map((row,index) => {
          if(tableChars>=180000)return null;
          const data=({ref:refOf(row), index, signature:signature(row),
          cells:cellsOf(row).map(c => ({text:clean(c.innerText).slice(0,600),
            colspan:Math.min(40,Number(c.getAttribute('colspan'))||1), rowspan:Math.min(1000,Number(c.getAttribute('rowspan'))||1),
            links:[...c.querySelectorAll('a[href]')].filter(vis).slice(0,3).map(a=>({ref:refOf(a),text:label(a),url:safeHref(a)})).filter(a=>a.url)}))});
          tableChars+=JSON.stringify(data).length;return data;
        }).filter(Boolean);
        tables.push({ref:tableRef,headers,rows:details.map(r=>r.cells.map(c=>c.text)),row_details:details,
          total_rows:dataRows.length,extraction_truncated:dataRows.length>details.length,
          nested_tables:!!t.querySelector('table,[role=table],[role=grid]'),
          declared_rowcount:t.getAttribute('aria-rowcount'),
          complex_headers:headersOnly.length>1 || details.some(r=>r.cells.some(c=>c.colspan>1||c.rowspan>1))});
      }
      const forms = deep('form').filter(vis).slice(0,20).map(f=>({ref:refOf(f),name:label(f),method:(f.method||'get').toUpperCase(),
        fields:[...f.querySelectorAll('input:not([type=hidden]),select,textarea,button')].filter(vis).slice(0,60)
          .map(e=>({ref:refOf(e),role:role(e),name:label(e),type:e.type,required:!!e.required,
            invalid:e.getAttribute('aria-invalid')==='true'||!!(e.validity&&!e.validity.valid),
            constraints:Object.fromEntries(['pattern','min','max','minlength','maxlength','inputmode']
              .filter(a=>e.hasAttribute(a)).map(a=>[a,e.getAttribute(a).slice(0,300)]))}))}));
      const navigation = deep('nav,[role=navigation]').filter(vis).slice(0,15).map(el=>({ref:refOf(el),name:label(el),text:clean(el.innerText).slice(0,1500)}));
      const dialogs = modals.slice(0,5).map(d=>({ref:refOf(d),name:label(d),text:clean(d.innerText).slice(0,1800),
        controls:elements.filter(e=>{const el=refNodes.get(e.ref);return el&&d.contains(el);}).slice(0,30)}));
      const shadow = [];
      const walk = root => { for (const host of root.querySelectorAll('*')) if (host.shadowRoot) {
        shadow.push(clean([...host.shadowRoot.children]
          .filter(c => vis(c) && !['STYLE', 'SCRIPT'].includes(c.tagName)).map(c => c.innerText || '').join(' ')));
        walk(host.shadowRoot); } };
      walk(document);
      window.__mavoRefN = n;
      return { elements, headings, tables, forms, navigation, dialogs, doc, next: n,
        limits:{tables_omitted:Math.max(0,tablesSeen-tables.length),refs_truncated:made>=9999},
        shadow: shadow.filter(Boolean).join(' ') };
    }"""

    @staticmethod
    def shortlist(snapshot, limit=220):
        """A long page's elements cut to `limit`, keeping what the agent most likely needs: a
        dialog's controls, what just appeared, what is on screen, form fields. The rest is left
        out (and said to be), never chosen by position alone, which used to drop the middle of
        the page, often the very list being worked on. Page order is kept."""
        everything = snapshot["elements"]
        if len(everything) <= limit:
            return everything
        in_dialog = {c["ref"] for d in snapshot.get("dialogs", []) for c in d.get("controls", [])}
        fields = {"textbox", "select", "checkbox", "radio", "combobox", "switch", "searchbox"}

        def rank(item):
            return (
                0
                if item["ref"] in in_dialog
                else 1
                if item.get("new")
                else 2
                if item.get("inview")
                else 3
                if item["role"] in fields
                else 4
            )

        order = sorted(range(len(everything)), key=lambda i: (rank(everything[i]), i))
        keep = set(order[:limit])
        return [item for i, item in enumerate(everything) if i in keep]

    @staticmethod
    def view_of(snapshot, url, title, text):
        """The page as a model should see it: compact lines, not JSON, with exact refs to act on."""
        lines = [f"PAGE {url} — {title}"]
        if snapshot["headings"]:
            lines.append("HEADINGS: " + " | ".join(snapshot["headings"]))
        for dialog in snapshot.get("dialogs", []):
            lines.append("VISIBLE DIALOG (handle before covered controls): " + dialog["text"])
            lines.extend(f"  [{e['ref']}] {e['role']} {e['name']}" for e in dialog["controls"])
        for number, table in enumerate(snapshot["tables"], 1):
            lines.append(
                f"TABLE {number} ({table['total_rows']} rows): "
                + " | ".join(table["headers"])
                + f" [ref={table.get('ref', '')}]"
            )
            for i, row in enumerate(table["rows"], 1):
                details = table.get("row_details") or []
                ref = details[i - 1].get("ref", "") if i <= len(details) else ""
                lines.append(
                    f"  {i + table.get('row_offset', 0)}. "
                    + " | ".join(row)
                    + (f" [ref={ref}]" if ref else "")
                )
            if table.get("coverage"):
                lines.append("  COVERAGE: " + str(table["coverage"]))
        everything = snapshot["elements"]
        shown = DesktopActions.shortlist(snapshot)
        lines.append(
            "ELEMENTS (act with ref; [new] = appeared since your last read of this page):"
            + (
                f" showing {len(shown)} of {len(everything)}: what is on screen, new or in a "
                "dialog or form comes first. To reach one not listed, browser.read {find} its "
                "words or browser.scroll to it"
                if len(shown) < len(everything)
                else ""
            )
        )
        for item in shown:
            bits = [f"[{item['ref']}]", item["role"], '"' + item["name"] + '"']
            if item.get("near"):
                bits.append('in "' + item["near"] + '"')
            if item.get("new"):
                bits.append("[new]")
            if "value" in item and item["value"]:
                bits.append("= " + repr(item["value"]))
            if item.get("checked") is not None:
                bits.append("checked" if item["checked"] else "unchecked")
            if item.get("options"):
                bits.append("options: " + ", ".join(item["options"][:12]))
            if item.get("disabled"):
                bits.append("(disabled)")
            if item.get("expanded") is not None:
                bits.append("expanded" if item["expanded"] else "collapsed")
            if item.get("href"):
                bits.append("→ " + item["href"])
            if item.get("frame"):
                bits.append('in frame "' + item["frame"] + '"')
            lines.append("  " + " ".join(bits))
        lines.append("TEXT: " + joined_amounts(text)[:7000])
        return "\n".join(lines)

    async def snapshot(self):
        """The page and its frames as one list of elements. A frame's refs start with f<number>_,
        so an action can reach into a payment or login frame as easily as the main page."""
        self.frames = [self.page.main_frame]
        merged = {
            "elements": [],
            "headings": [],
            "tables": [],
            "forms": [],
            "navigation": [],
            "dialogs": [],
            "shadow": "",
            "frame_texts": [],
            "frame_texts_omitted": 0,
            "frames_skipped": 0,
            "frames_omitted": max(0, len(self.page.frames) - 7),
            "limits": [],
        }
        for frame in [f for f in self.page.frames if f != self.page.main_frame][:6]:
            if frame.is_detached() or not frame.url.startswith(("http", "about:srcdoc")):
                continue
            self.frames.append(frame)
        fresh = self.ref_next >= REF_LIMIT
        if fresh:
            # Numbering starts over: every ref handed out so far is forgotten, so none of them
            # can be mistaken for a new element with the same number.
            self.ref_next = 0
            self.ref_info.clear()
            self.snapshot_signatures.clear()
            self.snapshot_targets.clear()
        docs = {}
        for index, frame in enumerate(self.frames):
            try:
                part = await frame.evaluate(
                    self.SNAPSHOT,
                    {
                        "prefix": "" if index == 0 else f"f{index}_",
                        "base": self.ref_next,
                        "fresh": fresh,
                    },
                )
                self.ref_next = max(self.ref_next, int(part.get("next") or 0))
                docs[index] = part.get("doc")
            except Exception:
                if index == 0:
                    raise ValueError("The page could not be read right now. Try again.") from None
                merged["frames_skipped"] += 1
                continue  # a frame that is mid-navigation is skipped, not fatal
            label = (
                ""
                if index == 0
                else (
                    frame.name
                    or await self.frame_title(frame)
                    or urlsplit(frame.url).hostname
                    or "frame"
                )
            )
            for item in part["elements"]:
                merged["elements"].append(
                    {**item, "doc": docs[index], **({"frame": label} if label else {})}
                )
            if index:
                text_url = frame.url
                if text_url == "about:srcdoc":
                    text_url = frame.parent_frame.url if frame.parent_frame else ""
                main_url, frame_url = urlsplit(self.page.url), urlsplit(text_url)
                # Existing frame refs are preserved. Do not expand text collection to a
                # third-party embedded origin merely because its parent was authorized.
                if (main_url.scheme, main_url.netloc) == (
                    frame_url.scheme,
                    frame_url.netloc,
                ):
                    try:
                        body = await frame.evaluate("document.body ? document.body.innerText : ''")
                    except Exception:
                        # A child can detach after its controls were scanned. Preserve the
                        # main-page evidence and explicitly record the incomplete child read.
                        merged["frame_texts_omitted"] += 1
                    else:
                        merged["frame_texts"].append(
                            {
                                "name": label,
                                "url": frame.url,
                                "text": body[:4000],
                                "truncated": len(body) > 4000,
                            }
                        )
                else:
                    merged["frame_texts_omitted"] += 1
            merged["headings"] += part["headings"]
            for table in part["tables"]:
                for row in table.get("row_details", []):
                    row["doc"] = docs[index]
            merged["tables"] += [{**t, "frame_url": frame.url} for t in part["tables"]]
            merged["limits"].append({"frame_url": frame.url, **part.get("limits", {})})
            merged["forms"] += [{**f, "frame_url": frame.url} for f in part.get("forms", [])]
            merged["navigation"] += [
                {**n, "frame_url": frame.url} for n in part.get("navigation", [])
            ]
            merged["dialogs"] += [{**d, "frame_url": frame.url} for d in part.get("dialogs", [])]
            merged["shadow"] = (merged["shadow"] + " " + part.get("shadow", "")).strip()
        # What every ref was when this read showed it. Kept across reads (refs are stable), so
        # a ref from an earlier read is still checked against what the agent saw then.
        url = self.page.url

        def remember(ref, signature, doc, name):
            self.ref_info.pop(ref, None)  # re-inserted last: the oldest are pruned first
            self.ref_info[ref] = {"signature": signature, "doc": doc, "url": url, "name": name}
            self.snapshot_signatures[ref] = signature
            self.snapshot_targets[ref] = name

        for element in merged["elements"]:
            remember(
                element["ref"],
                element.pop("signature", None),
                element.pop("doc", None),
                element.get("name") or element["role"],
            )
        for table in merged["tables"]:
            for row in table.get("row_details", []):
                remember(
                    row["ref"],
                    row.pop("signature", None),
                    row.pop("doc", None),
                    " · ".join(c["text"] for c in row["cells"])[:300],
                )
        for dialog in merged["dialogs"]:
            for control in dialog["controls"]:
                control.pop("signature", None)
                control.pop("doc", None)
        while len(self.ref_info) > 30000:
            old = next(iter(self.ref_info))
            del self.ref_info[old]
            self.snapshot_signatures.pop(old, None)
            self.snapshot_targets.pop(old, None)
        # [new]: what appeared since the last read of this same page (a menu that opened, the
        # rows a filter brought in). A different page is all new, so nothing is marked there.
        main_doc = docs.get(0)
        shown = {e["ref"] for e in merged["elements"]}
        if main_doc and self.last_read["doc"] == main_doc and self.last_read["refs"]:
            fresh_refs = shown - self.last_read["refs"]
            if len(fresh_refs) < len(shown):
                for element in merged["elements"]:
                    if element["ref"] in fresh_refs:
                        element["new"] = True
        self.last_read = {"doc": main_doc, "refs": shown}
        self.snapshot_token = str(uuid4())
        self.snapshot_url = self.page.url
        return merged

    @staticmethod
    async def frame_title(frame):
        try:
            owner = await frame.frame_element()
            return await owner.get_attribute("title")
        except Exception:
            return None

    def target(self, args):
        ref = args.get("ref")
        if ref:
            frame = self.page.main_frame
            if ref.startswith("f"):
                number = int(ref[1:].split("_")[0])
                frames = getattr(self, "frames", [])
                if number >= len(frames):
                    return self.page.locator("[data-mavo-ref='missing']").first
                frame = frames[number]
            return frame.locator(f'[data-mavo-ref="{ref}"]').first
        selector = re.sub(r""":contains\((['"])(.*?)\1\)""", r':has-text("\2")', args["selector"])
        return self.page.locator(selector).first

    def frame_of(self, ref):
        if not ref.startswith("f"):
            return self.page.main_frame
        number = int(ref[1:].split("_")[0])
        frames = getattr(self, "frames", [])
        frame = frames[number] if number < len(frames) else None
        return None if frame is None or frame.is_detached() else frame

    HEAL = r"""({signature, ref}) => {
      const clean = t => (t || '').replace(/\s+/g, ' ').trim();
      const sig = el => JSON.stringify([el.tagName,el.id,el.getAttribute('type')||'',el.getAttribute('name')||'',el.getAttribute('aria-label')||'',clean(el.innerText).slice(0,300),el.getAttribute('href')||'',(['radio','checkbox'].includes(el.type)&&el.getAttribute('value'))||'']);
      const vis = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
        return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
      const deep = (sel, root = document) => {
        const out = [...root.querySelectorAll(sel)];
        for (const host of root.querySelectorAll('*')) if (host.shadowRoot) out.push(...deep(sel, host.shadowRoot));
        return out; };
      const sel = 'a[href],button,input:not([type=hidden]),select,textarea,[role=button],[role=tab],'
        + '[role=menuitem],[role=link],[role=checkbox],[role=switch],[role=option],summary,'
        + '[contenteditable=true],tr,[role=row]';
      const found = deep(sel).filter(el => vis(el) && sig(el) === signature);
      if (found.length !== 1) return {count: found.length, doc: window.__mavoDoc || null};
      deep('[data-mavo-ref="' + ref + '"]').forEach(e => e.removeAttribute('data-mavo-ref'));
      found[0].setAttribute('data-mavo-ref', ref);
      return {count: 1, doc: window.__mavoDoc || null}; }"""

    @staticmethod
    def same_thing(was, now):
        """Whether an element is still what the agent was shown. Generated ids (React's ":r4:")
        may change on a redraw and are ignored; its kind, name, words and link may not."""
        try:
            was, now = json.loads(was), json.loads(now)
        except (TypeError, ValueError):
            return was == now
        return was[:1] + was[2:] == now[:1] + now[2:]

    async def element_for(self, args, verb="clicked", what="element"):
        """The element an action is for, checked first. A ref must still be the element the agent
        was shown in a read. If the site drew it again (a list refreshed, a framework re-render),
        the very same element is found again by what it was; if that is impossible or ambiguous,
        nothing happens and the agent is told why. A click therefore never lands on a different
        row that a page reused for other data (page 2 of a list drawn in page 1's rows)."""
        ref = args.get("ref")
        if not ref:
            element = self.target(args)
            if await element.count() == 0:
                raise ValueError(
                    f"That {what} is gone: nothing on the page matches that selector. Nothing "
                    f"was {verb}. Read the page again for fresh refs."
                )
            return element
        info = self.ref_info.get(ref)
        name = (info or {}).get("name") or ""
        called = f' ("{name[:80]}")' if name else ""
        frame = self.frame_of(ref)
        if frame is None:
            raise ValueError(
                f"The frame that {what}{called} was in has gone. Nothing was {verb}. Read the "
                "page again for fresh refs."
            )
        element = frame.locator(f'[data-mavo-ref="{ref}"]').first
        if await element.count():
            if not info or not info.get("signature"):
                return element
            try:
                now = await element.evaluate(self.TARGET_IDENTITY)
            except Exception:
                now = None
            if now is not None and self.same_thing(info["signature"], now):
                return element
        if not info or not info.get("signature"):
            raise ValueError(
                f"That {what} is gone. Nothing was {verb}. Read the page again for fresh refs."
            )
        try:
            healed = await frame.evaluate(self.HEAL, {"signature": info["signature"], "ref": ref})
        except Exception:
            healed = {"count": 0, "doc": None}
        same_page = healed.get("doc") == info.get("doc") or self.page.url == info.get("url")
        if healed.get("count") == 1 and same_page:
            return frame.locator(f'[data-mavo-ref="{ref}"]').first
        if healed.get("count") == 1:
            # It exists, but on another page than the one it was read on: refused, since the
            # agent's plan was made for that page.
            with contextlib.suppress(Exception):
                await frame.evaluate(
                    "r => document.querySelectorAll('[data-mavo-ref=\"'+r+'\"]')"
                    ".forEach(e => e.removeAttribute('data-mavo-ref'))",
                    ref,
                )
        if not same_page:
            raise ValueError(
                f"That {what}{called} was read on an earlier page ({info.get('url', '')[:120]}). "
                f"Nothing was {verb}. Read this page for fresh refs."
            )
        if healed.get("count", 0) > 1:
            raise ValueError(
                f"Several {what}s now look exactly like{called or ' that one'}. Nothing was "
                f"{verb}. Read the page again for fresh refs."
            )
        if await element.count():
            raise ValueError(
                f"That {what}{called} now shows something else. Nothing was {verb}. Read the "
                "page again for fresh refs."
            )
        raise ValueError(
            f"That {what}{called} is gone from the page. Nothing was {verb}. Read the page "
            "again for fresh refs."
        )

    # An outline round what Mavo is about to use, and a caption saying what it does, drawn on
    # the page for the person watching (live_view.py). In a closed shadow root outside <body>,
    # it is invisible to the page's text, to Mavo's own reads and to the site's scripts, and it
    # lets every click through. It removes itself after a moment.
    POINT_AT = r"""(el, text) => {
      const old = document.getElementById('__mavo_doing'); if (old) old.remove();
      const host = document.createElement('div'); host.id = '__mavo_doing';
      host.style.cssText = 'all:initial;position:fixed;inset:0;pointer-events:none;z-index:2147483647';
      const root = host.attachShadow({mode: 'closed'});
      root.innerHTML = '<style>*{pointer-events:none;box-sizing:border-box}'
        + '.b{position:fixed;border:2px solid #7c5cff;border-radius:6px;box-shadow:0 0 0 4px rgba(124,92,255,.28)}'
        + '.c{position:fixed;background:#7c5cff;color:#fff;font:600 12px/1.4 system-ui,sans-serif;padding:3px 8px;'
        + 'border-radius:5px;white-space:nowrap;max-width:70vw;overflow:hidden;text-overflow:ellipsis;'
        + 'box-shadow:0 2px 8px rgba(0,0,0,.25)}</style><div class="b"></div><div class="c"></div>';
      const box = root.querySelector('.b'), cap = root.querySelector('.c');
      cap.textContent = text;
      if (el && el.getBoundingClientRect) {
        const r = el.getBoundingClientRect();
        Object.assign(box.style, {left: (r.left - 4) + 'px', top: (r.top - 4) + 'px',
          width: (r.width + 8) + 'px', height: (r.height + 8) + 'px'});
        Object.assign(cap.style, {left: Math.max(4, r.left - 4) + 'px',
          top: (r.top > 30 ? r.top - 28 : r.bottom + 8) + 'px'});
      } else {
        box.remove();
        Object.assign(cap.style, {left: '50%', top: '10px', transform: 'translateX(-50%)'});
      }
      document.documentElement.appendChild(host);
      setTimeout(() => host.remove(), 2600);
    }"""

    async def point_at(self, element, text):
        """Show the person watching what is about to happen, then do it. Never fails an action;
        it pauses a moment only while someone is actually watching."""
        self.doing = {"text": text, "since": time.time()}
        try:
            if element is None:
                await self.page.evaluate(f"text => ({self.POINT_AT})(null, text)", text)
            else:
                with contextlib.suppress(Exception):
                    await element.scroll_into_view_if_needed(timeout=3000)
                await element.evaluate(self.POINT_AT, text)
        except Exception:  # noqa: BLE001, S110 - showing is a courtesy, never a failure
            return
        if self.live.watched:
            await asyncio.sleep(0.45)

    def caption(self, operation, args):
        """What an action is, in the words a person watching would use."""
        ref = args.get("ref")
        name = (self.snapshot_targets.get(ref) if ref else None) or args.get("selector") or ""
        name = " ".join(str(name).split())[:60]
        quoted = f" “{name}”" if name else ""
        goal = str(args.get("goal") or "").strip()
        return {
            "browser.click": f"Clicking{quoted}",
            "browser.double_click": f"Double-clicking{quoted}",
            "browser.hover": f"Pointing at{quoted}",
            "browser.fill": f"Typing into{quoted}",
            "browser.select": f"Choosing “{str(args.get('option', ''))[:40]}” in{quoted}",
            "browser.upload": f"Attaching {str(args.get('file', 'a file'))[:40]} to{quoted}",
            "browser.drag": f"Dragging{quoted}",
            "browser.press": f"Pressing {args.get('key', 'a key')}",
            "browser.scroll": f"Scrolling {args.get('direction', 'down')}",
            "browser.screenshot": "Taking a screenshot",
            "browser.read": "Looking for “" + str(args["find"])[:40] + "”"
            if args.get("find")
            else "Reading the page",
            "browser.wait": "Waiting"
            + (
                f" for “{(args.get('text') or args.get('gone') or args.get('url'))[:40]}”"
                + (" to go" if args.get("gone") and not args.get("text") else "")
                if args.get("text") or args.get("gone") or args.get("url")
                else ""
            ),
            "browser.navigate": "Going back"
            if goal.casefold() in {"back", "go back"}
            else f"Finding “{goal[:50]}”",
            "browser.open": "Opening " + (urlsplit(args.get("url", "")).hostname or "a page"),
            "browser.search": f"Searching for “{str(args.get('query', ''))[:50]}”",
        }.get(operation, "Working in the browser")

    FINGERPRINT = r"""() => {
      const t = document.body ? document.body.innerText : '';
      let h = 5381; for (let i = 0; i < t.length; i++) h = ((h << 5) + h + t.charCodeAt(i)) | 0;
      const shown = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
      const a = document.activeElement;
      return { url: location.href, doc: performance.timeOrigin, len: t.length, hash: h,
        dialogs: [...document.querySelectorAll('[role=dialog],[role=alertdialog],dialog[open],[aria-modal=true]')].filter(shown).length,
        open: document.querySelectorAll('[aria-expanded=true]').length,
        checked: [...document.querySelectorAll('input[type=checkbox],input[type=radio]')].filter(e => e.checked).length,
        focus: a ? a.tagName + '|' + (a.getAttribute('aria-label') || a.name || a.id || '') : '' }; }"""

    async def fingerprint(self):
        """A cheap summary of the page (address, document, text, dialogs, open menus) to tell
        afterwards whether an action did anything."""
        try:
            return await self.page.evaluate(self.FINGERPRINT)
        except Exception:
            return None

    @staticmethod
    def effect_of(before, after, new_tab=False):
        """What an action changed, in words, so the agent knows whether it worked instead of
        clicking the same thing again and again."""
        if new_tab:
            return {"changed": True, "summary": "A new tab opened; it is now the page."}
        if not before or not after:
            return {
                "changed": True,
                "summary": "The page was changing; read it to see where it is.",
            }
        seen = []
        if after["doc"] != before["doc"]:
            seen.append("a new page loaded")
        elif after["url"] != before["url"]:
            seen.append("the address changed")
        if after["dialogs"] > before["dialogs"]:
            seen.append("a dialog opened")
        elif after["dialogs"] < before["dialogs"]:
            seen.append("a dialog closed")
        if after["open"] > before["open"]:
            seen.append("a menu or section opened")
        elif after["open"] < before["open"]:
            seen.append("a menu or section closed")
        if after["checked"] != before["checked"]:
            seen.append("a checkbox or option changed")
        if after["doc"] == before["doc"] and after["hash"] != before["hash"]:
            seen.append(f"the page's text changed ({before['len']} → {after['len']} characters)")
        if seen:
            return {"changed": True, "summary": "; ".join(seen).capitalize() + "."}
        return {
            "changed": False,
            "summary": (
                "Nothing on the page changed"
                + (" (only the focus moved)" if after["focus"] != before["focus"] else "")
                + ". It may not have registered, it may need something else first, or it was "
                "already in that state. Read the page before trying again; do not repeat it as is."
            ),
        }

    WAIT_STATE = r"""({text, gone, url}) => {
      const body = (document.body ? document.body.innerText : '').toLowerCase();
      return { text: !text || body.includes(text.toLowerCase()),
        gone: !gone || !body.includes(gone.toLowerCase()),
        url: !url || location.href.toLowerCase().includes(url.toLowerCase()) }; }"""

    async def wait_for(self, args):
        """browser.wait: until each condition holds or the time is up, and says which."""
        wanted = {k: args.get(k) for k in ("text", "gone", "url") if args.get(k)}
        if not wanted and not args.get("idle"):
            seconds = args.get("seconds") or 2
            await asyncio.sleep(seconds)
            return {"paused_seconds": seconds}
        limit = args.get("seconds") or 10
        start = time.monotonic()
        idle = None
        if args.get("idle"):
            try:
                await self.page.wait_for_load_state("networkidle", timeout=limit * 1000)
                idle = True
            except Exception:
                idle = False
        state = {}
        while True:
            self.check()
            try:
                state = await self.page.evaluate(
                    self.WAIT_STATE, {k: wanted.get(k) for k in ("text", "gone", "url")}
                )
            except Exception:
                state = {}  # a navigation in flight: not yet
            if wanted and state and all(state.values()):
                break
            if not wanted or time.monotonic() - start >= limit:
                break
            await asyncio.sleep(0.25)
        conditions = {
            **({"idle": idle} if idle is not None else {}),
            **{k: bool(state.get(k)) for k in wanted},
        }
        met = all(conditions.values())
        return {
            "wait": {
                "met": met,
                "seconds": round(time.monotonic() - start, 1),
                "conditions": conditions,
                **(
                    {}
                    if met
                    else {
                        "note": f"Not true after {limit:g} seconds. The page may need longer, or "
                        "the words may differ: read the page to see what it shows."
                    }
                ),
            }
        }

    async def drag(self, args):
        """Drag one thing onto another, or by a distance (a slider, a resize handle, a canvas).
        Moves in small steps like a hand would, so pages that listen for movement see it."""
        source = await self.element_for(args, "dragged")
        await self.point_at(source, self.caption("browser.drag", args))
        await source.scroll_into_view_if_needed(timeout=5000)
        if args.get("to_ref") or args.get("to_selector"):
            destination = await self.element_for(
                {"ref": args.get("to_ref"), "selector": args.get("to_selector")},
                "dragged",
                "drop target",
            )
            await destination.scroll_into_view_if_needed(timeout=5000)
            await source.drag_to(destination, timeout=10000)
            return
        box = await source.bounding_box()
        if not box or box["width"] <= 0 or box["height"] <= 0:
            raise ValueError("That element has no visible area to drag")
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        dx, dy = args.get("dx") or 0, args.get("dy") or 0
        mouse = self.page.mouse
        await mouse.move(x, y)
        await mouse.down()
        try:
            steps = 12
            for step in range(1, steps + 1):
                await mouse.move(x + dx * step / steps, y + dy * step / steps)
                await asyncio.sleep(0.02)
        finally:
            await mouse.up()

    async def autoscroll(self):
        """Load lazily rendered rows and cards the way scrolling would, then return to the top."""
        height = 0
        for _ in range(8):
            now = await self.page.evaluate(
                "() => { window.scrollTo(0, document.body.scrollHeight); return document.body.scrollHeight; }"
            )
            await asyncio.sleep(0.8)
            if now == height:
                break
            height = now
        await self.page.evaluate("() => window.scrollTo(0, 0)")

    async def settle(self, limit=12.0, quiet=1.5, empty_hold=4.0):
        """Wait until the page has stopped changing. Modern sites draw an empty skeleton first
        ("0 Jobs Listed") and fill it in a moment later; reading too early reports nothing."""
        page, start = self.page, time.monotonic()
        try:
            await page.wait_for_load_state("load", timeout=min(limit, 10) * 1000)
        except Exception:  # noqa: S110 - a slow "load" event must not fail the read
            pass
        last, changed, sizes = None, time.monotonic(), []
        while time.monotonic() - start < limit:
            self.check()
            try:
                text = await page.evaluate("document.body ? document.body.innerText : ''")
            except Exception:
                text = last  # navigation in flight; try again
            if text != last:
                last, changed = text, time.monotonic()
            sizes = (sizes + [len(text or "")])[-8:]
            hold = max(quiet, empty_hold) if EMPTY_HINT.search(last or "") else quiet
            if last and time.monotonic() - changed >= hold:
                break
            # A rotating headline, ticker or clock keeps changing forever without the page
            # growing. If the size has been flat for a while, the page is as loaded as it gets.
            if (
                len(sizes) == 8
                and time.monotonic() - start >= 3.5
                and not EMPTY_HINT.search(last or "")
                and max(sizes) - min(sizes) <= max(40, 0.04 * max(sizes))
            ):
                break
            await asyncio.sleep(0.4)
        return round(time.monotonic() - start, 1)

    async def sign_in_wall(self):
        """Tell the Crew (and the user) when a page is a login or human-check, instead of letting
        a model mistake it for an empty result."""
        try:
            info = await self.page.evaluate(
                """() => ({
                  password: [...document.querySelectorAll('input[type=password]')].some(el => {
                    const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; }),
                  cta: [...document.querySelectorAll('a,button')].some(el => {
                    const r = el.getBoundingClientRect();
                    return r.width > 0 && r.height > 0
                      && /^\\s*(?:sign|log)\\s?in\\s*$/i.test(el.innerText || ''); }),
                  link: ([...document.querySelectorAll('a[href]')].find(el => {
                    const r = el.getBoundingClientRect();
                    return r.width > 0 && r.height > 0
                      && /^\\s*(?:sign|log)\\s?in\\s*$/i.test(el.innerText || ''); }) || {}).href || '',
                  text: (document.body ? document.body.innerText : '').slice(0, 2000),
                  size: document.body ? document.body.innerText.length : 0,
                  links: document.querySelectorAll('a[href]').length
                })"""
            )
        except Exception:
            return None
        host = urlsplit(self.page.url).hostname
        here = self.page.url.split("#")[0]

        def wall(kind, login=None):
            # Where to send the person so they land on the sign-in form itself.
            link = info["link"] if urlsplit(info["link"]).hostname == host else ""
            return {"kind": kind, "host": host, "url": here, "login_url": login or link or here}

        signed_in = re.search(r"\b(?:sign|log) ?out\b|\blogout\b", info["text"], re.I)
        # What the page itself says about the session: a sign-out control means signed in; a sign-in
        # form or button means signed out; a page showing neither tells us nothing.
        self.session_hint = (
            "in"
            if signed_in and not info["password"]
            else "out"
            if info["password"] or info["cta"]
            else "unknown"
        )
        self.login_link = info["link"] if urlsplit(info["link"]).hostname == host else ""
        if len(info["text"]) < 3000 and RATE_LIMITED.search(info["text"]):
            return wall("rate_limited")
        if CAPTCHA.search(info["text"] + " " + self.page.url):
            return wall("captcha")
        # A full page with a sign-up pop-up over it (Internshala's results behind "Register")
        # is not a wall: the listings are right there. A real sign-in page is a form and little
        # else.
        if info.get("size", 0) > 4000 and info.get("links", 0) > 60:
            return None
        if info["password"]:
            return wall("login", here)
        sso = re.search(
            r"continue with (?:google|github|microsoft|apple)|sign in with|log in with|login with",
            info["text"],
            re.I,
        )
        looks_like_login = re.search(
            r"/(?:log-?in|sign-?in|auth|sso|accounts?/login)\b", self.page.url, re.I
        )
        if not signed_in and (sso or looks_like_login):
            return wall("login", here if looks_like_login else None)
        # "Your session has timed out. Please sign in again." is a login wall too.
        if not signed_in and SESSION_ENDED.search(info["text"]):
            return wall("login")
        # Asked for a deep page, bounced to the front page that offers "Sign in": a logged-out
        # redirect, which must never be read as "the balance/jobs/messages are empty".
        if self.open_redirected and info["cta"] and not signed_in:
            return wall("login")
        return None

    async def goto(self, url):
        """Open a page that may be slow or briefly unreachable: two patient attempts."""
        self.snapshot_token = None
        for attempt in range(2):
            try:
                await self.page.goto(
                    url, wait_until="domcontentloaded" if attempt == 0 else "commit", timeout=45000
                )
                return
            except Exception as exc:
                self.check()
                if "Download is starting" in str(exc):
                    return  # a link straight to a file: saved by save_download
                timed_out = "Timeout" in type(exc).__name__
                network = "net::ERR_" in str(exc)
                if (timed_out or network) and not attempt:
                    await asyncio.sleep(2)
                    continue
                if timed_out:
                    raise ValueError(
                        "The site took too long to respond. Check that it opens normally."
                    ) from None
                if self.blocked_hosts:
                    raise ValueError(self.blocked_message()) from None
                if network:
                    raise ValueError(
                        "Mavo could not reach the site. Check your connection and that the "
                        "address is right."
                    ) from None
                raise

    def blocked_message(self):
        """Say which site the page was sent to and refused, so the fix is obvious."""
        names = ", ".join(dict.fromkeys(self.blocked_hosts))
        return (
            f"The site sent the browser to {names}, which this Crew is not allowed to open. "
            "Add it to the Crew's allowed sites (usually a sign-in or landing address)."
        )

    def watch_dialogs(self, page):
        """alert/confirm/prompt: accepted unless they warn about something destructive, and always
        reported to the model so a silently dismissed confirmation cannot hide a failed step."""

        async def on_dialog(dialog):
            risky = bool(DESTRUCTIVE_DIALOG.search(dialog.message))
            self.dialogs.append(
                {"type": dialog.type, "message": dialog.message[:200], "accepted": not risky}
            )
            if risky or dialog.type == "prompt":
                await dialog.dismiss()
            else:
                await dialog.accept()

        page.on("dialog", lambda d: asyncio.create_task(on_dialog(d)))
        page.on("download", self.save_download)

    def download_folder(self) -> Path:
        """Where a page's downloads go: Downloads in Mavo's workplace folder, where a command
        (terminal.run runs there by default) can open or install what was saved."""
        place = getattr(getattr(self, "projects", None), "default_root", None)
        folder = (Path(place) if place else Path(self.root)) / "Downloads"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    async def screenshot(self, args) -> dict:
        """The page now, as a PNG in the workplace's Screenshots folder (beside Downloads), so it
        can be sent on: a payment QR code a site shows only on screen reaches the person's phone.
        """
        stem = " ".join(re.sub(r"[^\w\- ]+", " ", str(args.get("name") or "")).split())[:60]
        folder = self.download_folder().parent / "Screenshots"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{stem or 'screenshot'} {datetime.now():%Y-%m-%d %H%M%S}.png"
        how = None
        if args.get("ref"):
            element = await self.element_for(args, "pictured", "element")
        elif args.get("of"):
            element, how = await self.picture_on_page(str(args["of"]))
        if args.get("ref") or args.get("of"):
            await element.scroll_into_view_if_needed(timeout=5000)
            await element.screenshot(path=str(target), timeout=15000)
        else:
            await self.page.screenshot(
                path=str(target), full_page=bool(args.get("whole")), timeout=20000
            )
        return {
            "screenshot": str(target),
            "size_kb": round(target.stat().st_size / 1024),
            **({"found_by": how} if how else {}),
            "to_send": 'user.remind {"message": ..., "picture": "<this path>"} shows it to the '
            "person (and on their phone, if Telegram is linked); whatsapp.send_file or an "
            "email's attachment sends it.",
        }

    async def picture_on_page(self, words: str):
        """One picture (an image, canvas or drawing) by what it shows: its alt text, label or
        title, else the visible text nearest it; with none, the largest picture on the page.
        Pictures get no ref in a page read (only what can be clicked or typed in does), so a QR
        code could not be pointed at. Returns the element and how it was found."""
        pictures = self.page.locator("img, canvas, svg, [role=img]")
        found = await self.page.evaluate(
            """([selector, words]) => {
              const want = words.toLowerCase().split(/\W+/).filter(w => w.length > 1);
              const all = [...document.querySelectorAll(selector)];
              const seen = all.map((el, i) => {
                const r = el.getBoundingClientRect();
                const cs = getComputedStyle(el);
                const shown = r.width >= 24 && r.height >= 24 && cs.visibility !== 'hidden'
                  && cs.display !== 'none';
                const own = [el.getAttribute('alt'), el.getAttribute('aria-label'),
                  el.getAttribute('title'), el.id, el.getAttribute('class'),
                  el.querySelector && el.querySelector('title')?.textContent]
                  .filter(Boolean).join(' ').toLowerCase();
                const near = (el.closest('figure,section,div,form')?.innerText || '')
                  .slice(0, 400).toLowerCase();
                const score = want.filter(w => own.includes(w)).length * 3
                  + want.filter(w => near.includes(w)).length;
                return {i, shown, score, area: r.width * r.height, own: !!want.filter(w => own.includes(w)).length};
              }).filter(p => p.shown);
              if (!seen.length) return null;
              const best = [...seen].sort((a, b) => b.score - a.score || b.area - a.area)[0];
              if (best.score > 0) return {i: best.i, how: best.own ? 'its own label' : 'the words beside it'};
              const largest = [...seen].sort((a, b) => b.area - a.area)[0];
              return {i: largest.i, how: 'largest picture on the page (nothing matched the words)'};
            }""",
            ["img, canvas, svg, [role=img]", words],
        )
        if not found:
            raise ValueError("There is no picture on this page to take: read the page, or take "
                            "the page itself (leave out 'of').")
        return pictures.nth(found["i"]), found["how"]

    def save_download(self, download):
        """A file a page downloads (an installer behind a site's Download button) is saved, and
        the next result says where: apps with no package to install by command are installed
        from their own site's download."""

        async def save():
            name = Path(download.suggested_filename or "download").name or "download"
            folder = self.download_folder()
            target = folder / name
            stem, suffix, n = target.stem, target.suffix, 1
            while target.exists():
                n += 1
                target = folder / f"{stem} ({n}){suffix}"
            try:
                async with asyncio.timeout(DOWNLOAD_LIMIT):
                    await download.save_as(str(target))
                self.downloads.append(
                    {"file": str(target), "size_mb": round(target.stat().st_size / 1e6, 1),
                     "from": download.url[:300]}
                )
            except Exception as exc:  # noqa: BLE001 - told to the model, never raised
                with contextlib.suppress(Exception):
                    await download.cancel()
                self.downloads.append(
                    {"file": name, "failed": str(exc).splitlines()[0][:160] if str(exc) else
                     type(exc).__name__, "from": download.url[:300]}
                )

        task = asyncio.create_task(save())
        self.saving.add(task)
        task.add_done_callback(self.saving.discard)

    async def take_downloads(self) -> dict:
        """Downloads saved since the last result; one still saving is said to be."""
        await asyncio.sleep(0)
        if self.saving:
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(DOWNLOAD_WAIT):
                    await asyncio.gather(*list(self.saving), return_exceptions=True)
        found, self.downloads = self.downloads, []
        out = {"downloaded": found} if found else {}
        if self.saving:
            out["still_downloading"] = (
                f"{len(self.saving)} file(s) still downloading into {self.download_folder()}: "
                "browser.wait, then any browser action's result lists it when it is saved."
            )
        return out

    async def find_in_frames(self, words: str) -> dict:
        """Matches on the page and in its frames: a page built of frames had its download link in
        one, and find said it was "not on this page" though the full read showed it."""
        found = await self.page.evaluate(self.FIND, words)
        for frame in getattr(self, "frames", [])[1:]:
            if len(found["matches"]) >= 12:
                break
            try:
                if frame.is_detached():
                    continue
                more = await frame.evaluate(self.FIND, words)
            except Exception:  # noqa: BLE001, S112 - a frame that cannot be searched is skipped
                continue
            found["count"] += more.get("count", 0)
            found["matches"] += more.get("matches", [])
        return found

    async def body_text(self) -> str:
        """The page's text, without waiting for a <body>: a page built of frames (<frameset>) has
        none, and every read of it timed out waiting (its frames are read with the rest)."""
        return await self.page.evaluate(
            "() => (document.body && document.body.innerText) || ''"
        )

    def take_dialogs(self):
        found, self.dialogs = self.dialogs, []
        return {"dialogs": found} if found else {}

    def track_tabs(self):
        """Note every tab a page opens (script `window.open`, as Microsoft Forms' "New Form" does),
        to be followed after the action that opened it."""
        self.new_tabs = []
        self.context.on("page", self.tab_opened)

    def tab_opened(self, tab):
        if tab == self.page:
            return
        if len(self.context.pages) > self.MAX_TABS:  # a page opening tab after tab
            asyncio.create_task(tab.close())
        else:
            self.new_tabs.append(tab)

    async def follow_new_tab(self):
        """A site may do its work in a new tab: Microsoft Forms opens the form designer that way, and
        used to look as if "New Form" did nothing. Model actions work on one page, so the newest tab
        on a site this job may use becomes that page, as it would for a person; the tab before it
        stays behind and returns when the new one closes. A tab anywhere else is closed."""
        followed = False
        fresh, self.new_tabs = self.new_tabs, []
        for tab in fresh:
            try:
                if tab.is_closed():
                    continue
                try:
                    await tab.wait_for_load_state("domcontentloaded", timeout=8000)
                except Exception:  # noqa: S110 - judged by where it is, loaded or not
                    pass
                if tab.is_closed():
                    continue
                if not tab.url.startswith(("http://", "https://")):
                    # The browser's own pages (its downloads list opens when a file downloads)
                    # are never the page to work on: the download is in the result.
                    await tab.close()
                    continue
                if not (self.active_unrestricted or host_allowed(tab.url, self.active_domains)):
                    await tab.close()
                    continue
            except Exception:  # noqa: S112 - a tab that vanished while it was being looked at
                continue
            tab.set_default_timeout(15000)
            self.watch_dialogs(tab)
            tab.once("close", self.tab_closed)
            self.page, followed = tab, True
        return followed

    async def wait_out_redirects(self, patience=10):
        """A sign-in that is only passing the person through (an OAuth hop that signs them in again
        from the saved session and sends them on) is not a page. Mavo used to hand the agent that
        screen mid-hop, and the agent reported "needs sign-in" about a login that was working.
        Wait for it to land. A real sign-in form (a password or email box) is never waited on."""
        for _ in range(patience):
            try:
                if not AUTH_HOP.search(urlsplit(self.page.url).path):
                    return
                if await self.page.locator(SIGN_IN_FIELD).first.is_visible():
                    return
            except Exception:
                return
            await asyncio.sleep(1)
        await self.settle(4)

    def tab_closed(self, tab):
        if tab != self.page or not self.context:
            return
        left = [p for p in self.context.pages if not p.is_closed()]
        self.page = left[-1] if left else None

    def profile_dir(self):
        return str(self.root / "browser" / "mavo")

    def _profile_mains(self):
        """Main browser processes using Mavo's profile, with their arguments (children carry
        --type=). Two kinds exist: the automated browser, which Playwright drives through a
        pipe, and the sign-in window, which has a debug port instead."""
        import psutil

        marker = self.profile_dir().lower()
        found = []
        for proc in psutil.process_iter(["pid", "cmdline"]):
            args = [a.lower() for a in (proc.info.get("cmdline") or [])]
            if any(marker in a for a in args) and not any(a.startswith("--type=") for a in args):
                found.append((proc.info["pid"], args))
        return found

    def automated_pids(self):
        """Mavo's automated browser: a Crew's, or one that was closed and is still leaving."""
        return [pid for pid, args in self._profile_mains() if "--remote-debugging-pipe" in args]

    def user_window_pids(self):
        """The sign-in window. A leftover automated browser is not one: mistaking it for one made
        every run say "please sign in" until it was gone."""
        return [pid for pid, args in self._profile_mains() if "--remote-debugging-pipe" not in args]

    async def clear_leftovers(self, patience=3.0):
        """An automated browser that was closed but has not finished leaving still holds the
        profile, and a new one cannot start beside it. Give it a moment, then end it (the profile
        is Mavo's own) and wait until it is really gone."""
        import subprocess

        waited = 0.0
        while self.automated_pids() and waited < patience:
            await asyncio.sleep(0.3)
            waited += 0.3
        for pid in self.automated_pids():
            subprocess.run(  # noqa: S603, S607 - fixed command, a process using Mavo's own profile
                ["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False
            )
        for _ in range(25):
            if not self.automated_pids():
                return
            await asyncio.sleep(0.3)

    def user_window_open(self):
        try:
            return bool(self.user_window_pids())
        except Exception:
            return False

    @staticmethod
    def _site_names(host):
        """The domains whose cookies a site sees: itself and each parent, never a bare suffix."""
        parts = (host or "").lower().split(".")
        return {".".join(parts[i:]) for i in range(len(parts) - 1)}

    async def saved_login(self, host):
        """True or False as saved_session, and also while a Crew has the browser open, when its
        cookie file is locked: then the running browser is asked instead. None means it cannot be
        told right now, which is not the same as "no login saved"."""
        if self.context is not None:
            names = self._site_names(host)
            try:
                cookies = await asyncio.wait_for(self.context.cookies(), 5)
            except Exception:
                return None
            now = time.time()
            return any(
                c.get("domain", "").lstrip(".").lower() in names
                and c.get("expires", -1) > now
                and not TRACKING_COOKIE.match(c.get("name", ""))
                for c in cookies
            )
        return await asyncio.to_thread(self.saved_session, host)

    def saved_session(self, host):
        """Does Mavo's browser hold a saved login for this site? A look at its cookie store (no
        browser started): is there an unexpired cookie that is not a tracker? It says a sign-in
        was kept, not that the site still accepts it; only opening the site tells that. While a
        browser has the store open Windows will not let it be read: that answers None (cannot
        tell), never False, so a locked file is not mistaken for "nothing saved"."""
        import shutil
        import sqlite3
        import tempfile

        source = Path(self.profile_dir()) / "Default" / "Network" / "Cookies"
        names = self._site_names(host)
        if not source.exists() or not names:
            return False
        hosts = sorted(names | {"." + n for n in names})
        chrome_now = int((time.time() + 11644473600) * 1_000_000)  # microseconds since 1601
        try:
            with tempfile.TemporaryDirectory() as folder:
                copy = Path(folder) / "cookies.db"
                shutil.copyfile(source, copy)
                db = sqlite3.connect(copy)
                try:
                    rows = db.execute(
                        "select name from cookies where is_persistent = 1 and expires_utc > ? "
                        f"and host_key in ({','.join('?' * len(hosts))})",
                        [chrome_now, *hosts],
                    ).fetchall()
                finally:
                    db.close()
        except Exception:
            return None  # a browser has the store locked: not the same as "nothing saved"
        return any(not TRACKING_COOKIE.match(name) for (name,) in rows)

    def open_user_window(self, url):
        """Open Mavo's browser profile as an ordinary window. Google and other strict sites refuse
        to sign in inside a remote-controlled browser, so the person signs in here, by hand, and
        Crew later reuse that session."""
        import subprocess

        if self.context or self.automated_pids():
            raise ValueError("A Crew is using the browser. Try again shortly.")
        if self.user_window_open():
            return
        options = self.engine_options()
        exe = options.get("executable_path") or installed_browsers().get(options["label"])
        if not exe:
            raise ValueError("No supported browser was found on this computer.")
        Path(self.profile_dir()).mkdir(parents=True, exist_ok=True)
        x, y, width, height = default_window(work_area())
        port = free_port()
        subprocess.Popen(  # noqa: S603 - fixed executable, our own profile, a validated https URL
            [
                exe,
                f"--user-data-dir={self.profile_dir()}",
                "--no-first-run",
                "--no-default-browser-check",
                # Keep sign-ins that last only "for the session": without this the browser forgets
                # them the moment it closes, and a site that uses them would sign Mavo out again.
                "--restore-last-session",
                # Always on screen. The profile remembers the off-screen spot of the background
                # browser, and would otherwise open this window where nobody can reach it.
                f"--window-position={x},{y}",
                f"--window-size={width},{height}",
                # The browser's own debug channel, on this computer only, for as long as the window
                # is open: it lets Mavo keep session-only sign-ins (see session_keeper.py).
                f"--remote-debugging-port={port}",
                # Its own console notes stay out of Mavo's: closing the window printed Chromium's
                # harmless "Failed to unregister class Chrome_WidgetWin_0. Error = 1412".
                "--log-level=3",
                url,
            ],
            close_fds=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.interactive_until = time.monotonic() + 1800
        self.user_window_flag = True
        self.user_window_port = port
        threading.Thread(target=self._keep_sign_ins, args=(port,), daemon=True).start()
        # Belt and braces: once it has opened, move it onto the screen if the browser put it elsewhere.
        for delay in (2.5, 6.0):
            timer = threading.Timer(delay, self.bring_on_screen)
            timer.daemon = True
            timer.start()

    async def show_window(self):
        """Put the agent's own browser window on the screen, normal-sized and in front (it runs
        off-screen for scheduled work). Never fails the action: at worst it stays where it was."""
        if not self.context or not self.page or self.page.is_closed():
            return
        x, y, width, height = default_window(work_area())
        try:
            cdp = await self.context.new_cdp_session(self.page)
            try:
                window = await cdp.send("Browser.getWindowForTarget")
                await cdp.send(
                    "Browser.setWindowBounds",
                    {"windowId": window["windowId"], "bounds": {"windowState": "normal"}},
                )
                await cdp.send(
                    "Browser.setWindowBounds",
                    {
                        "windowId": window["windowId"],
                        "bounds": {"left": x, "top": y, "width": width, "height": height},
                    },
                )
            finally:
                await cdp.detach()
            await self.page.bring_to_front()
        except Exception:  # noqa: BLE001, S110 - a window that cannot be moved is still usable
            pass

    def bring_on_screen(self):
        """Move any visible window of Mavo's own browser that is out of reach onto the screen.
        Returns how many it moved."""
        if os.name != "nt":
            return 0
        from ctypes import wintypes

        try:
            mains = self.user_window_pids()
            owners = set(mains)
            for pid in mains:
                owners.update(child.pid for child in psutil.Process(pid).children(recursive=True))
        except Exception:
            return 0
        user32 = ctypes.windll.user32
        area = work_area()
        moved = []

        def visit(hwnd, _):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            name = ctypes.create_unicode_buffer(40)
            user32.GetClassNameW(hwnd, name, 40)
            if (
                pid.value in owners
                and name.value == "Chrome_WidgetWin_1"
                and user32.IsWindowVisible(hwnd)
            ):
                rect = wintypes.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(rect))
                # The background browser's off-screen window is not one a person can reach, and
                # is not what they are waiting for: only ordinary-sized windows are moved.
                if rect.right - rect.left < 200:
                    return True
                fit = fit_on_screen((rect.left, rect.top, rect.right, rect.bottom), area)
                if fit:
                    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                    user32.SetWindowPos(hwnd, 0, fit[0], fit[1], fit[2], fit[3], 0x0040)
                    moved.append(hwnd)
            return True

        callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(visit)
        user32.EnumWindows(callback, 0)
        return len(moved)

    def _keep_sign_ins(self, port):
        """While the sign-in window is open, make its session-only cookies last, once a second, so
        the person can close it any way they like without ending their sign-in."""

        async def watch():
            await asyncio.sleep(1.5)
            while self.user_window_open():
                try:
                    await keep_session_cookies(port)
                except Exception:  # noqa: S110 - not up yet, or already closing
                    pass
                await asyncio.sleep(1.0)

        asyncio.run(watch())

    async def close_user_window(self):
        """Close the sign-in window so everything signed in is saved, then insist."""
        import subprocess

        port = getattr(self, "user_window_port", None)
        if port and self.user_window_open():
            try:
                # Keep the session cookies, then close through the browser's own channel: the one
                # way a browser saves them. A plain window-close message would drop them.
                await keep_session_cookies(port, close=True)
            except Exception:  # noqa: S110 - fall back to closing it from outside
                pass
            for _ in range(20):
                if not self.user_window_open():
                    self.user_window_flag = False
                    return
                await asyncio.sleep(0.4)
        for pid in self.user_window_pids():
            subprocess.run(["taskkill", "/PID", str(pid)], capture_output=True, check=False)  # noqa: S603, S607
        for _ in range(20):
            if not self.user_window_open():
                self.user_window_flag = False
                return
            await asyncio.sleep(0.4)
        for pid in self.user_window_pids():
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False
            )  # noqa: S603, S607
        self.user_window_flag = False

    def engine_options(self):
        if self.engine is None:
            self.engine = default_browser()
        return self.engine

    def hold_for_sign_in(self, owner, generation):
        self.interactive_owner, self.interactive_generation = owner, generation
        self.interactive_until = time.monotonic() + 900

    def sign_in_held(self, crew):
        return bool(
            crew
            and self.interactive_owner == crew.id
            and self.interactive_generation == crew.runtime_generation
            and time.monotonic() < self.interactive_until
        )

    def check(self):
        if self.guard and not self.guard():
            why = getattr(self, "why_blocked", None)
            raise ValueError(why() if why else "Desktop actions are paused or Mavo is signed out")

    async def trace_part(self):
        """Start recording this turn, if not already (the browser is open and recording)."""
        if self.tracing and not self.trace_open and self.context:
            try:
                await self.context.tracing.start_chunk()
                self.trace_open = True
            except Exception:  # noqa: BLE001 - a recording never stops the work
                self.tracing = False

    async def end_trace_part(self, path: Path) -> bool:
        """Save the open recording to `path`. Caller holds the browser lock or is closing it."""
        if not (self.tracing and self.trace_open and self.context):
            return False
        self.trace_open = False
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            async with asyncio.timeout(20):
                await self.context.tracing.stop_chunk(path=str(path))
            return path.exists()
        except Exception:  # noqa: BLE001 - no recording, nothing else lost
            return False

    async def keep_trace(self, path: Path, after: float = 0.0) -> bool:
        """Keep the recording of the turn that just ended at `path` (a run's step): the open one,
        or the one saved when the browser closed at the end of that turn, if made after `after`
        (seconds): never another run's."""
        async with self.browser_lock:
            if await self.end_trace_part(path):
                return True
            fresh = [p for p in self.loose_traces if int(p.stem) / 1e9 >= after]
            if fresh:
                loose = fresh[-1]
                self.loose_traces = [p for p in self.loose_traces if p not in fresh]
                try:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    loose.replace(path)
                    return True
                except OSError:
                    return False
        return False

    async def teardown(self, force=False):
        """Close Mavo's automated browser whatever state it is in. Each step is bounded: a frozen
        page cannot stop it from closing, and a browser that will not close is ended outright
        (its profile is Mavo's own) so the next launch is not blocked by a leftover process."""
        self.snapshot_token = None
        if self.trace_open and self.context and not force:
            # Closing at the end of a turn: its recording is kept for the run to claim.
            loose = self.root / "traces" / "loose" / f"{time.time_ns()}.zip"
            if await self.end_trace_part(loose):
                self.loose_traces = [*self.loose_traces[-2:], loose]
        self.trace_open = self.tracing = False
        context, playwright, proxy = self.context, self.playwright, self.proxy
        self.context = self.playwright = self.page = self.proxy = None
        self.browser_owner = self.scope_guard = self.interactive_owner = None
        stuck = force
        for step in (
            context.close() if context else None,
            playwright.stop() if playwright else None,
            proxy.close() if proxy else None,
        ):
            if step is None:
                continue
            try:
                async with asyncio.timeout(self.close_patience):
                    await step
            except Exception:  # includes the timeout: keep closing the rest
                stuck = True
        if stuck:
            await self.clear_leftovers(patience=0)

    async def close_owner(self, owner):
        async with self.browser_lock:
            if self.browser_owner == owner:
                await self.teardown()

    async def close(self):
        for task in list(self.active_tasks):
            if task != asyncio.current_task():
                task.cancel()
        for process in list(self.children):
            if process.returncode is None:
                process.kill()
        # Mavo is closing: nothing may hold it up. A browser that is already gone or frozen, or a
        # lock something still holds, is waited for briefly and then ended outright.
        locked = False
        try:
            async with asyncio.timeout(self.close_patience):
                await self.browser_lock.acquire()
            locked = True
        except TimeoutError:
            pass
        try:
            await self.teardown()
        finally:
            if locked:
                self.browser_lock.release()
        for process in list(self.children):
            if process.returncode is None:
                process.kill()

    async def shell(self, args):
        """Any command line, already passed by the safety review (or approved by the person)."""
        from mavo.terminal_safety import clean_environment

        folder = Path(args["folder"]).resolve(strict=True)
        if not folder.is_dir():
            raise ValueError("Choose an existing folder for the command")
        if os.name == "nt":
            executable = shutil.which("powershell") or "powershell.exe"
            argv = [
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                # UTF-8 output, so text in any language or script is read back correctly.
                "[Console]::OutputEncoding = [Text.Encoding]::UTF8; " + args["shell"],
            ]
        else:
            executable, argv = "/bin/sh", ["-c", args["shell"]]
        process = await asyncio.create_subprocess_exec(
            executable,
            *argv,
            cwd=folder,
            env=clean_environment(),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            **({"creationflags": 0x08000000} if os.name == "nt" else {}),
        )
        self.children.add(process)
        chunks, size, timed_out = [], 0, False
        try:
            try:
                async with asyncio.timeout(args.get("timeout_seconds", 120)):
                    while chunk := await process.stdout.read(8192):
                        chunks.append(chunk)
                        size += len(chunk)
                        if size > 400_000:  # keep reading so it never blocks, keep only the end
                            joined = b"".join(chunks)[-200_000:]
                            chunks, size = [joined], len(joined)
                    await process.wait()
            except TimeoutError:
                timed_out = True
            output = b"".join(chunks).decode(errors="replace")
            return {
                "stdout": ("…\n" + output[-12000:]) if len(output) > 12000 else output,
                "exit_code": process.returncode if not timed_out else None,
                "timed_out": timed_out,
                "truncated": len(output) > 12000,
            }
        finally:
            if process.returncode is None:
                kill_tree(process.pid)
                try:
                    await asyncio.wait_for(process.wait(), 10)
                except TimeoutError:
                    pass
            self.children.discard(process)

    async def terminal(self, args):
        if args.get("shell"):
            return await self.shell(args)
        folder = Path(args["folder"]).resolve(strict=True)
        command = args["command"]
        if command == "python.version":
            return {"stdout": "Python " + sys.version.split()[0], "exit_code": 0}
        if command == "system.info":
            import platform

            return {"stdout": platform.platform(), "exit_code": 0}
        if command.startswith("git."):
            metadata = folder / ".git"
            if not metadata.is_dir() or not metadata.resolve().is_relative_to(folder):
                raise ValueError("Select a Git repository root with a local .git directory")
            executable = shutil.which("git")
            commands = {
                "git.status": ["status", "--short", "--branch"],
                "git.diff": ["diff", "--no-ext-diff", "--no-textconv", "--stat"],
                "git.log": ["log", "-10", "--format=%h %s"],
                "git.branches": ["branch", "--list"],
            }
            argv = [
                "--no-pager",
                "-c",
                "core.fsmonitor=false",
                "-c",
                "core.hooksPath=" + str(self.root / "no-hooks"),
                *commands[command],
            ]
        else:
            executable, argv = shutil.which("node"), ["--version"]
        if not executable:
            raise ValueError("The requested command is not installed")
        if Path(executable).resolve().is_relative_to(folder):
            raise ValueError("Commands must use an installed tool outside the work folder")
        environment = {
            key: value
            for key, value in os.environ.items()
            if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP"}
        }
        environment.update(
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_TERMINAL_PROMPT="0",
            GIT_PAGER="cat",
            NO_COLOR="1",
        )
        process = await asyncio.create_subprocess_exec(
            executable,
            *argv,
            cwd=folder,
            env=environment,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            **({"creationflags": 0x08000000} if os.name == "nt" else {}),
        )
        self.children.add(process)
        try:
            async with asyncio.timeout(20):
                output = await process.stdout.read(32001)
                if len(output) > 32000:
                    process.kill()
                await process.wait()
            return {
                "stdout": output[:32000].decode(errors="replace"),
                "exit_code": process.returncode,
                "truncated": len(output) > 32000,
            }
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
            self.children.discard(process)

    LOOKS = 6  # pictures one agent may have looked at in half an hour: each is an AI call

    async def can_look(self, owner):
        """Can this agent look at a picture of the page: something is wired to look with, and
        its own model takes pictures? A check that fails says no; the read goes on as text."""
        if not self.sight:
            return False
        try:
            return bool(await self.sight.can_see(owner))
        except Exception:  # noqa: BLE001 - never stops a read
            return False

    async def look_at(self, owner, question, can_look):
        """A question about a picture of what is on screen, answered in words by the agent's
        own model (sight.py). Says plainly when it could not look, so nothing is guessed."""
        asked = {"question": question, "untrusted": True}
        if not can_look:
            return {
                **asked,
                "answer": None,
                "why": "This agent's model cannot see pictures, so only the text view was read. "
                "Report what the text does not show as not readable; never guess it.",
            }
        now = time.monotonic()
        recent = [t for t in self.looks.get(owner, []) if now - t < 1800]
        if len(recent) >= self.LOOKS:
            return {
                **asked,
                "answer": None,
                "why": f"It already looked {len(recent)} times in the last half hour, the most "
                "allowed. Work from what those looks and the text view showed.",
            }
        picture = await self.page.screenshot(type="jpeg", quality=70, timeout=15000)
        self.looks[owner] = [*recent, now]
        try:
            seen = await self.sight.look(owner, picture, question)
        except Exception as exc:  # noqa: BLE001 - a look that fails is reported, not raised
            return {**asked, "answer": None, "why": f"The look did not work: {exc}"[:300]}
        return {
            **asked,
            "answer": seen["answer"],
            "seen_by": seen["model"],
            "scope": "what is on screen now (one window); scroll, then look again for more",
        }

    async def browser(self, operation, args, rule, owner, scope_guard=None, limit=None):
        """Run one browser action. Failures come back as a short, actionable sentence.

        Every action has a ceiling (`limit` seconds, or the usual one for that action). A page
        that never answers (a script stuck in a loop, a frozen tab) must not hold the browser and
        its lock for ever: it is closed, the action fails with a plain reason, and the next
        action starts from a clean browser."""
        if why := self.resting(owner, operation, args):
            raise ValueError(why)
        try:
            async with asyncio.timeout(limit or BROWSER_LIMITS.get(operation, 80)) as ceiling:
                result = await self._browser(operation, args, rule, owner, scope_guard)
                return self.note_blank(owner, operation, args, result)
        except TimeoutError:
            if not ceiling.expired():
                raise
            async with self.browser_lock:
                if self.context and self.browser_owner in {owner, None}:
                    await self.teardown(force=True)
            raise ValueError(
                "The page stopped responding, so Mavo closed it. Try again in a moment."
            ) from None
        except ValueError:
            raise
        except Exception as exc:
            if "playwright" not in type(exc).__module__:
                raise
            if "Timeout" in type(exc).__name__:
                raise ValueError(
                    f"{operation} timed out. The element may be covered by a pop-up or banner, "
                    "hidden, or not ready. Close any pop-up, read the page again, then retry."
                ) from None
            reason = str(exc).strip().splitlines()[0][:160]
            if "not a valid selector" in str(exc) or "Unexpected token" in str(exc):
                raise ValueError(
                    "That selector is not valid. Use the ref of the element from the latest "
                    "browser.read instead (for example ref e12)."
                ) from None
            raise ValueError("The page rejected that action: " + reason) from None
        finally:
            if self.doing is not None:
                self.doing["finished"] = time.time()

    async def _browser(self, operation, args, rule, owner, scope_guard=None):
        used_saved_login = False
        navigation = None
        before, checked, waited_for = None, False, None
        async with self.browser_lock:
            self.scope_guard = scope_guard
            self.check()
            if self.context and self.browser_owner != owner:
                raise ValueError(
                    "Mavo's browser is open for sign-in. Close it first."
                    if self.browser_owner == "core"
                    else "Another Crew owns the browser. Close its session first."
                )
            if self.context and operation != "browser.close":
                await self.trace_part()
            if operation == "browser.close":
                if self.context:
                    await self.context.close()
                if self.playwright:
                    await self.playwright.stop()
                self.context = self.playwright = self.page = None
                self.browser_owner = None
                self.interactive_owner = None
                if self.proxy:
                    await self.proxy.close()
                    self.proxy = None
                return {"closed": True}
            self.doing = {"text": self.caption(operation, args), "since": time.time()}
            searched = operation == "browser.search"
            asked_for = args.get("query", "") if searched else ""
            self.search_recent = args.get("recent") if searched else None
            if searched:
                # A search is an ordinary page load of the fixed engine, with the same scope,
                # proxy and public-address checks as browser.open.
                operation, args = (
                    "browser.open",
                    {"url": search_url(args["query"], args.get("recent"))},
                )
            self.active_domains = with_companions(rule["domains"])
            self.active_unrestricted = rule["mode"] == "unrestricted"
            if self.proxy:
                self.proxy.domains = None if self.active_unrestricted else self.active_domains
            if operation == "browser.open":
                if self.context and (not self.page or self.page.is_closed()):
                    await self.context.close()
                    await self.playwright.stop()
                    if self.proxy:
                        await self.proxy.close()
                    self.context = self.playwright = self.page = self.proxy = None
                    self.browser_owner = None
                if not self.active_unrestricted and not host_allowed(
                    args["url"], self.active_domains
                ):
                    raise ValueError("This site is outside the approved scope")
                await public_host(urlsplit(args["url"]).hostname)
                if not self.context:
                    if self.user_window_open():
                        raise ValueError("Mavo's browser is open for sign-in. Close it first.")
                    await self.clear_leftovers()
                    from playwright.async_api import async_playwright

                    self.playwright = await async_playwright().start()
                    try:

                        def proxy_guard():
                            self.check()
                            if self.scope_guard:
                                self.scope_guard()

                        self.proxy = PublicBrowserProxy(
                            None if self.active_unrestricted else self.active_domains, proxy_guard
                        )
                        proxy_settings = await self.proxy.start()
                        # Default browser's engine, Mavo's own profile. A file a page downloads
                        # is saved in the workplace's Downloads folder (see save_download).
                        self.context = await self.playwright.chromium.launch_persistent_context(
                            self.profile_dir(),
                            chromium_sandbox=True,
                            **{k: v for k, v in self.engine_options().items() if k != "label"},
                            proxy=proxy_settings,
                            env={
                                key: value
                                for key, value in os.environ.items()
                                if key.upper()
                                in {
                                    "PATH",
                                    "SYSTEMROOT",
                                    "WINDIR",
                                    "TEMP",
                                    "TMP",
                                    "LOCALAPPDATA",
                                    "USERPROFILE",
                                    "PROGRAMFILES",
                                    "PROGRAMFILES(X86)",
                                    "COMMONPROGRAMFILES",
                                }
                            },
                            # Visible on purpose: the person can watch it and step in to sign
                            # in. Only automated test runs hide it (they set this), so tests never
                            # open windows on the person's screen.
                            headless=os.environ.get("MAVO_BROWSER_HIDDEN") == "1",
                            ignore_default_args=["--enable-automation"],
                            accept_downloads=True,
                            service_workers="block",
                            no_viewport=True,
                            args=[
                                "--disable-extensions",
                                # No "--restore-last-session" here: reopening the last run's tab
                                # (another Crew's site, outside this one's scope) can stop the
                                # browser from starting at all. Sign-ins made in the sign-in window
                                # are already made lasting there (see session_keeper.py).
                                "--disable-blink-features=AutomationControlled",
                                "--proxy-bypass-list=<-loopback>",
                                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                                # Scheduled work must not pop windows over what you are doing.
                                "--window-position=-32000,-32000",
                                "--window-size=1366,900",
                                # Kept off-screen, the window must still draw and run its timers:
                                # Windows calls it hidden, and Chrome would stop painting (no live
                                # view) and slow the page's scripts (a list that never loads).
                                "--disable-features=CalculateNativeWinOcclusion",
                                "--disable-backgrounding-occluded-windows",
                                "--disable-renderer-backgrounding",
                                "--disable-background-timer-throttling",
                            ],
                        )

                        async def route(request_route):
                            request = request_route.request
                            host = urlsplit(request.url).hostname or ""
                            top_level = (
                                request.resource_type == "document"
                                and request.frame.parent_frame is None
                            )
                            in_scope = (
                                host_allowed(request.url, self.active_domains)
                                if top_level
                                else request.url.startswith("https://")
                                and same_site(host, self.active_domains)
                            )
                            if not in_scope and not (
                                self.active_unrestricted and host_allowed(request.url, [host])
                            ):
                                if top_level and host and host not in self.blocked_hosts:
                                    self.blocked_hosts.append(host)
                                await request_route.abort()
                                return
                            try:
                                self.check()
                                if self.scope_guard:
                                    self.scope_guard()
                                await public_host(urlsplit(request.url).hostname)
                            except (ValueError, OSError, RuntimeError):
                                await request_route.abort()
                                return
                            await request_route.continue_()

                        # Restoring the last session also reopens its tabs: keep one, close the rest.
                        for extra in self.context.pages[1:]:
                            try:
                                await extra.close()
                            except Exception:  # noqa: S110 - a tab that is already gone is fine
                                pass
                        await self.context.route("**/*", route)
                        await self.context.route_web_socket(
                            "**/*", lambda connection: connection.close()
                        )
                        self.page = (
                            self.context.pages[0]
                            if self.context.pages
                            else await self.context.new_page()
                        )
                        self.page.set_default_timeout(15000)
                        self.watch_dialogs(self.page)
                        # Model actions operate one page. A tab a site opens is followed only if it
                        # is on a site this job may use (see follow_new_tab); the scope rules above
                        # cover every tab of this context.
                        self.track_tabs()
                        self.browser_owner = owner
                        self.pinned_domains = list(self.active_domains)
                        try:
                            await self.context.tracing.start(screenshots=True, snapshots=True)
                            self.tracing = True
                        except Exception:  # noqa: BLE001 - a recording never stops the browser
                            self.tracing = False
                    except Exception:
                        if self.context:
                            await self.context.close()
                        await self.playwright.stop()
                        self.context = self.playwright = self.page = None
                        if self.proxy:
                            await self.proxy.close()
                            self.proxy = None
                        raise
                self.blocked_hosts = []
                if self.interactive_owner and self.interactive_owner == owner:
                    # Let me drive and sign-in hand this browser to the person: it was started
                    # off-screen for scheduled work, so it showed in the taskbar but nowhere on
                    # the screen. Brought onto the screen, in front, before the page loads.
                    await self.show_window()
                await self.goto(args["url"])
                await self.settle(12)
                asked, landed = urlsplit(args["url"]).path, urlsplit(self.page.url).path
                self.open_redirected = asked.strip("/") != "" and landed.strip("/") == ""
                used_saved_login = await self.autofill()
                if used_saved_login:
                    await self.settle(12)
                else:
                    # A sign-up nag or newsletter box over the page: closed before the agent
                    # looks, so it reads the page, not the pop-up.
                    await self.clear_overlays()
            else:
                if not self.page or self.page.is_closed():
                    raise ValueError("Open a page in Mavo's browser first")
                binding = getattr(scope_guard, "browser_binding", None)
                if binding and binding.get("ref") and binding.get("signature"):
                    original = self.target({"ref": binding["ref"]})
                    if (
                        not await original.count()
                        or await original.evaluate(self.TARGET_IDENTITY) != binding["signature"]
                    ):
                        raise ValueError(
                            "The approved browser element changed. Nothing was clicked. Read the page again and confirm a fresh action."
                        )
                if not page_allowed(
                    operation, self.page.url, self.active_domains, self.active_unrestricted
                ):
                    raise ValueError(
                        self.blocked_message()
                        if self.blocked_hosts
                        else "The current page is outside the approved scope"
                    )
                navigation = None
                if operation in PAGE_CAPTIONED:
                    await self.point_at(None, self.caption(operation, args))
                if operation in EFFECT_CHECKED:
                    before, checked = await self.fingerprint(), True
                if operation in {
                    "browser.navigate",
                    "browser.click",
                    "browser.double_click",
                    "browser.drag",
                }:
                    self.open_redirected = False
                came_from = self.page.url
                said = " ".join(str(args.get("goal") or "").casefold().split())
                history = HISTORY_GOALS.get(said) or (
                    "back" if said.startswith(("back to ", "go back to ", "return to ")) else None
                )
                if operation == "browser.navigate" and history:
                    # Back to the page before (the jobs list after a listing), or forward again:
                    # the browser's own history, so the list is as it was, page and filters. An
                    # agent that opened one listing could not get back to the other nineteen.
                    moved = await (
                        self.page.go_back(wait_until="domcontentloaded", timeout=15000)
                        if history == "back"
                        else self.page.go_forward(wait_until="domcontentloaded", timeout=15000)
                    )
                    if moved is None and self.page.url == came_from:
                        raise ValueError(
                            f"There is no page to go {history} to. Open the page by its address."
                        )
                    await self.settle(6, quiet=0.7, empty_hold=2.5)
                    navigation = {"reached": True, "how": history, "from": came_from}
                elif operation == "browser.navigate":
                    navigation = await self.navigate(args["goal"])
                elif operation == "browser.hover":
                    element = await self.element_for(args, "hovered over")
                    await self.point_at(element, self.caption(operation, args))
                    await element.hover(timeout=8000)
                    await self.settle(3, quiet=0.5, empty_hold=1.5)
                elif operation == "browser.drag":
                    await self.drag(args)
                    await self.settle(6, quiet=0.7, empty_hold=2.5)
                elif operation in {"browser.click", "browser.double_click"}:
                    element = await self.element_for(args, "clicked")
                    await self.point_at(element, self.caption(operation, args))
                    if await element.evaluate(self.OPENS_APP):
                        raise ValueError(
                            "That link opens another program (such as email), not a page. "
                            "Mavo does not follow it."
                        )
                    await element.evaluate(
                        "el => el.tagName === 'A' && el.removeAttribute('target')"
                    )
                    # What was pressed, so a plain link that opened a page (a listing) is known
                    # from a button that may have submitted something (Apply).
                    self.last_pressed = await element.evaluate(PRESSED)
                    double = operation == "browser.double_click"
                    try:
                        await self.press_on(element, double=double)
                    except Exception:
                        # Drawn again by the site while being clicked (it is no longer there,
                        # so the click did not happen): found again by what it was, once.
                        if not args.get("ref") or await element.count():
                            raise
                        element = await self.element_for(args, "clicked")
                        await self.press_on(element, double=double)
                    await self.settle(6, quiet=0.7, empty_hold=2.5)
                elif operation == "browser.fill":
                    element = await self.element_for(args, "typed", "field")
                    await self.point_at(element, self.caption(operation, args))
                    if (await element.get_attribute("type") or "").lower() in {"password", "file"}:
                        raise ValueError("Enter passwords and choose files yourself in the browser")
                    if await element.evaluate(self.RICH_EDITOR):
                        # Web apps (Microsoft Forms, docs, chat boxes) edit in their own boxes,
                        # which only hear typed keys: text set in one go shows on the page but
                        # is never saved. Typed like a person, it is.
                        await self.press_on(element)
                        await self.page.keyboard.press("Control+A")
                        text = args["text"]
                        await element.press_sequentially(
                            text, delay=15, timeout=max(8000, len(text) * 60)
                        )
                    else:
                        try:
                            await element.fill(args["text"], timeout=8000)
                        except Exception as exc:
                            if "Timeout" not in type(exc).__name__:
                                raise
                            # A pop-up over the box (a sign-up nag, a newsletter box): close it
                            # as a person would, then type.
                            await self.clear_overlays()
                            await element.fill(args["text"], timeout=5000)
                    await verify_typed_field(element, args["text"])
                elif operation == "browser.upload":
                    from mavo.knowledge_files import find

                    found = find(self.files_dir, args["file"]) if self.files_dir else None
                    if not found:
                        raise ValueError(
                            f'"{args["file"]}" is not one of the person\'s saved files. Only '
                            "files saved in Mavo (Knowledge, or attached in the chat) can be "
                            "attached."
                        )
                    element = await self.element_for(args, "attached", "field")
                    await self.point_at(element, self.caption(operation, args))
                    if (await element.get_attribute("type") or "").lower() != "file":
                        # Job sites hide the real file field behind an "Upload résumé" button:
                        # the field inside what was pointed at, or the page's only one.
                        inner = element.locator("input[type=file]")
                        page_fields = self.page.locator("input[type=file]")
                        if await inner.count() == 1:
                            element = inner
                        elif await page_fields.count() == 1:
                            element = page_fields
                        else:
                            raise ValueError(
                                "That is not a file field. Use the ref of the file input."
                            )
                    await element.set_input_files(str(found[1]), timeout=15000)
                    await self.settle(4, quiet=0.7, empty_hold=2.5)
                elif operation == "browser.select":
                    element = await self.element_for(args, "chosen", "list")
                    await self.point_at(element, self.caption(operation, args))
                    await element.select_option(label=args["option"], timeout=8000)
                    await self.settle(4, quiet=0.7, empty_hold=2.5)
                elif operation == "browser.press":
                    await self.page.keyboard.press(args["key"])
                    await self.settle(4, quiet=0.7, empty_hold=2.5)
                elif operation == "browser.scroll":
                    script = {
                        "down": "window.scrollBy(0, window.innerHeight * 0.85)",
                        "up": "window.scrollBy(0, -window.innerHeight * 0.85)",
                        "top": "window.scrollTo(0, 0)",
                        "bottom": "window.scrollTo(0, document.body.scrollHeight)",
                    }[args["direction"]]
                    await self.page.evaluate(f"() => {script}")
                    await asyncio.sleep(1)
                elif operation == "browser.wait":
                    waited_for = await self.wait_for(args)
                elif operation == "browser.screenshot":
                    waited_for = await self.screenshot(args)
            opened_tab = await self.follow_new_tab()
            await self.wait_out_redirects()
            self.check()
            effect = None
            if checked:
                after = await self.fingerprint()
                effect = self.effect_of(before, after, bool(opened_tab))
                if not effect["changed"]:
                    # A slow single-page app answers a moment later: look once more before
                    # saying nothing happened.
                    await asyncio.sleep(1.5)
                    after = await self.fingerprint()
                    effect = self.effect_of(before, after)
            if operation != "browser.read":
                return {
                    "url": self.page.url,
                    "title": await self.page.title(),
                    "untrusted": True,
                    "content_available_via": "browser.read",
                    **(
                        {"new_tab": "The page opened a new tab, and it is now the page."}
                        if opened_tab
                        else {}
                    ),
                    **({"signed_in_with_saved_login": True} if used_saved_login else {}),
                    **({"navigation": navigation} if navigation else {}),
                    **({"effect": effect} if effect else {}),
                    **(waited_for or {}),
                    **(
                        {
                            "came_from": came,
                            "to_return": 'browser.navigate {"goal": "back"} (or browser.open '
                            "came_from) returns to that page as it was",
                        }
                        if operation
                        in {"browser.click", "browser.double_click", "browser.navigate"}
                        and (came := locals().get("came_from"))
                        and came != self.page.url
                        else {}
                    ),
                    **(
                        {"pressed": self.last_pressed}
                        if operation in {"browser.click", "browser.double_click"}
                        and getattr(self, "last_pressed", None)
                        else {}
                    ),
                    **({"results": await self.found(asked_for)} if searched else {}),
                    **(
                        {"search_page": self.search_page}
                        if searched and getattr(self, "search_page", "")
                        else {}
                    ),
                    **self.take_dialogs(),
                    **(await self.take_downloads()),
                    **({"sign_in_required": wall} if (wall := await self.sign_in_wall()) else {}),
                    "session": self.session_hint,
                    **(
                        {"login_url": self.login_link}
                        if self.session_hint == "out" and self.login_link
                        else {}
                    ),
                }
            waited = await self.settle(10, quiet=1.0)
            for _ in range(2):
                body = await self.body_text()
                if len(body) > 600 or not SITE_ERROR.search(body):
                    break
                await asyncio.sleep(2)
                await self.page.reload(wait_until="domcontentloaded", timeout=45000)
                waited += await self.settle(10)
            if args.get("scroll"):
                await self.autoscroll()
                waited += await self.settle(4)
            page_text = await self.body_text()
            if args.get("format") == "html":
                from mavo.page_projection import HTML_FRAGMENT

                element = self.target({"ref": args["ref"]})
                if not await element.count():
                    raise ValueError(
                        "The requested fragment is gone. Read the page for fresh refs."
                    )
                fragment = await element.evaluate(HTML_FRAGMENT)
                return {
                    "url": self.page.url,
                    "title": await self.page.title(),
                    "ref": args["ref"],
                    "format": "html",
                    "untrusted": True,
                    **fragment,
                }
            snapshot = await self.snapshot()
            from mavo.page_projection import evidence_hash, project_tables

            for frame in snapshot.get("frame_texts", []):
                page_text += f"\nFRAME {frame['name']} ({frame['url']}):\n{frame['text']}"
                if frame["truncated"]:
                    page_text += "\n[Frame text truncated; use a focused read.]"
            page_hash = evidence_hash(self.page.url, snapshot["tables"], page_text)
            snapshot = project_tables(snapshot, args, url=self.page.url)
            if snapshot["shadow"]:
                page_text += "\n" + snapshot["shadow"]
            url, title = self.page.url, await self.page.title()
            # How to look at this page (observe.py): the text view, unless what matters is drawn
            # as pictures. Measured in the page, no model call; a page it cannot measure is read
            # as text, as before.
            from mavo.observe import VISUAL_SIGNS, advise

            try:
                signs = await self.page.evaluate(VISUAL_SIGNS)
            except Exception:  # noqa: BLE001 - a measurement never stops a read
                signs = None
            can_look = await self.can_look(owner)
            if args.get("find"):
                # Only the matches, each with its surroundings and what to click: a 2,000-item
                # results page answered in a few lines instead of 12,000 characters.
                found = await self.find_in_frames(args["find"])
                misses = self.find_misses
                if found["matches"]:
                    misses.update(url=url, count=0)
                else:
                    misses.update(count=misses["count"] + 1 if misses["url"] == url else 1, url=url)
                advice = advise(signs, page_text, misses["count"], can_look=can_look)
                return {
                    **({"observe": advice} if advice else {}),
                    "url": url,
                    "title": title,
                    "find": {"text": args["find"], **found},
                    "content_hash": page_hash,
                    "coverage": {
                        "scope": "text matches on current rendered DOM only",
                        "all_pages_checked": False,
                    },
                    "untrusted": True,
                    "note": (
                        "Matches only, first one scrolled into view; act on a match's ref, or "
                        "browser.read without find for the whole page."
                        if found["matches"]
                        else f'"{args["find"]}" is not on this page. Try other words, scroll, or '
                        "read the whole page."
                    ),
                    **({"sign_in_required": wall} if (wall := await self.sign_in_wall()) else {}),
                }
            advice = advise(signs, page_text, can_look=can_look)
            view = self.view_of(snapshot, url, title, page_text)
            looked = await self.look_at(owner, args["look"], can_look) if args.get("look") else None
            if looked:
                said = looked.get("answer") or looked["why"]
                view = f"LOOKED AT A PICTURE OF THE PAGE ({args['look']}): {said}\n{view}"
            elif advice:
                view = f"NOT ALL IN TEXT: {advice['why']} {advice['next']}\n{view}"
            return {
                **({"observe": advice} if advice else {}),
                **({"look": looked} if looked else {}),
                "url": url,
                "title": title,
                "view": view,
                "text": page_text[:12000],
                "untrusted": True,
                "waited_seconds": waited,
                **(
                    {"site_error": True}
                    if len(page_text) <= 600 and SITE_ERROR.search(page_text)
                    else {}
                ),
                "tables": snapshot["tables"],
                "forms": snapshot["forms"],
                "dialogs": snapshot["dialogs"],
                "navigation": snapshot["navigation"],
                "coverage": {
                    "scope": "current rendered DOM only",
                    "frames_skipped": snapshot["frames_skipped"],
                    "frames_omitted": snapshot["frames_omitted"],
                    "frame_texts_omitted": snapshot.get("frame_texts_omitted", 0),
                    "limits": snapshot["limits"],
                    "all_pages_checked": False,
                },
                "content_hash": page_hash,
                "elements": self.shortlist(snapshot),
                "elements_total": len(snapshot["elements"]),
                **self.take_dialogs(),
                **(await self.take_downloads()),
                **({"sign_in_required": wall} if (wall := await self.sign_in_wall()) else {}),
            }

    @staticmethod
    def windows(operation, args, rule):
        if os.name != "nt":
            raise ValueError("Windows actions require Windows")
        from ctypes import wintypes

        from mavo.action_rules import BLOCKED_INPUT_APPS

        if operation == "windows.shutdown":
            # Windows' own shutdown, a minute from now, with its warning on screen: the person
            # can still stop it (shutdown /a). Nothing is forced closed.
            import subprocess

            subprocess.run(
                [
                    "shutdown",
                    "/s",
                    "/t",
                    "60",
                    "/c",
                    "Mavo is shutting down this computer in 60 seconds. "
                    "To cancel, run: shutdown /a",
                ],
                check=True,
                capture_output=True,
                timeout=15,
            )
            return {"shutting_down_in_seconds": 60, "cancel_with": "shutdown /a"}
        if operation == "windows.sleep":
            return sleep_computer()
        user = ctypes.WinDLL("user32", use_last_error=True)
        user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user.IsWindowVisible.argtypes = [wintypes.HWND]
        user.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user.GetForegroundWindow.restype = wintypes.HWND
        user.SetForegroundWindow.argtypes = [wintypes.HWND]
        user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]

        def identify(hwnd):
            pid = wintypes.DWORD()
            user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            process = psutil.Process(pid.value)
            name = process.name().lower()
            if rule["mode"] != "unrestricted" and name not in rule["apps"]:
                raise ValueError("This application is outside the approved scope")
            text = ctypes.create_unicode_buffer(min(user.GetWindowTextLengthW(hwnd), 500) + 1)
            user.GetWindowTextW(hwnd, text, len(text))
            return {
                "window_id": hwnd,
                "process_id": pid.value,
                "process_started": process.create_time(),
                "app": name,
                "title": text.value,
            }

        if operation == "windows.list":
            windows = []
            callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

            def collect(hwnd, _):
                if user.IsWindowVisible(hwnd):
                    try:
                        item = identify(hwnd)
                        if item["title"]:
                            windows.append(item)
                    except (ValueError, psutil.Error):
                        pass  # Unapproved or already-closed windows are intentionally excluded.
                return True

            user.EnumWindows(callback_type(collect), 0)
            return {"windows": windows[:50]}
        hwnd = args["window_id"]
        target = identify(hwnd)
        if operation in {"windows.type", "windows.key"} and target["app"] in BLOCKED_INPUT_APPS:
            raise ValueError("Use scoped Terminal and Browser actions for this app")
        if (
            target["process_id"] != args["process_id"]
            or abs(target["process_started"] - args["process_started"]) > 0.01
        ):
            raise ValueError("The target window changed. Find windows again.")
        if operation == "windows.minimize":
            user.ShowWindow(hwnd, 6)
            return {"minimized": True, **target}
        user.ShowWindow(hwnd, 9)
        user.SetForegroundWindow(hwnd)
        if user.GetForegroundWindow() != hwnd:
            raise ValueError("Windows did not allow focus. Select the target app and try again.")
        if operation == "windows.focus":
            return {"focused": True, **target}

        class Keyboard(ctypes.Structure):
            _fields_ = [
                ("vk", wintypes.WORD),
                ("scan", wintypes.WORD),
                ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("extra", ctypes.c_size_t),
            ]

        class Mouse(ctypes.Structure):
            _fields_ = [
                ("dx", wintypes.LONG),
                ("dy", wintypes.LONG),
                ("data", wintypes.DWORD),
                ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("extra", ctypes.c_size_t),
            ]

        class Union(ctypes.Union):
            _fields_ = [("keyboard", Keyboard), ("mouse", Mouse)]

        class Input(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("value", Union)]

        user.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int]
        entries = []

        def add(vk=0, scan=0, flags=0):
            entries.append(Input(1, Union(keyboard=Keyboard(vk, scan, flags, 0, 0))))

        if operation == "windows.type":
            encoded = args["text"].encode("utf-16-le")
            for index in range(0, len(encoded), 2):
                code = int.from_bytes(encoded[index : index + 2], "little")
                add(scan=code, flags=4)
                add(scan=code, flags=6)
        else:
            key = {"enter": 13, "tab": 9, "escape": 27, "ctrl+a": 65}[args["key"]]
            if args["key"] == "ctrl+a":
                add(vk=17)
            add(vk=key)
            add(vk=key, flags=2)
            if args["key"] == "ctrl+a":
                add(vk=17, flags=2)
        inputs = (Input * len(entries))(*entries)
        if user.GetForegroundWindow() != hwnd or user.SendInput(
            len(entries), inputs, ctypes.sizeof(Input)
        ) != len(entries):
            raise ValueError("Input could not be delivered safely to the approved window")
        return {"input_sent": True, **target}

    async def fetch(self, args, rule, owner, scope_guard=None):
        """Read a public page or PDF without opening the browser. A page that only the browser
        can show (a sign-in, a page built by scripts) is opened and read there instead, with the
        same rules, so the agent still gets the page."""
        import httpx

        from mavo.web_fetch import fetch_page

        if scope_guard:
            scope_guard()
        rule = rule or {"mode": "restricted", "domains": []}
        url = args["url"]
        try:
            result = await fetch_page(
                url, with_companions(rule.get("domains") or []), rule.get("mode") == "unrestricted"
            )
        except (httpx.HTTPError, OSError) as exc:
            from mavo.google_actions import unreachable_words

            if "certificate" in str(exc).lower():
                # The site's own security certificate is broken (gate.iitkgp.ac.in): Windows and
                # browsers refuse it too, so Mavo does not read it either.
                raise ValueError(
                    "That site's security certificate is not valid, so Mavo did not read it. "
                    "Find the same document on another official or well-known site."
                ) from None
            raise ValueError(unreachable_words(exc)) from None
        if "needs_browser" not in result:
            return {**result, "untrusted": True, "verification": "local_tool_result"}
        why = result["needs_browser"]
        await self.browser("browser.open", {"url": result.get("url") or url}, rule, owner,
                           scope_guard)
        read = await self.browser("browser.read", {}, rule, owner, scope_guard)
        return {**read, "read_with": f"the browser, because {why}"}

    SEARCHES_BEFORE_READING = 6
    # Searches one agent makes in an hour. A research agent read 203 pages through 71 searches,
    # most the same words reordered ("GATE CS syllabus official IIT Madras PDF" six ways), and
    # never wrote its answer. Past this it is told to answer from what it has read.
    SEARCHES_PER_HOUR = 20
    SAME_SEARCH = 0.8  # share of words in common that makes two searches the same one

    @staticmethod
    def search_words(args) -> frozenset:
        query = SITE_FILTER.sub(" ", str(args.get("query", ""))).lower()
        return frozenset(
            # "reviews" and "review" are one word; "the", "for" and "of" change no search.
            word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss")
            else word
            for word in re.findall(r"[a-z0-9]+", query)
            if word not in FILLER_WORDS
        )

    def searched_before(self, owner, args) -> dict | None:
        """A search this agent already made (the same words in any order, or nearly the same
        words), or one too many: a task's agents made 449 searches in 50 minutes and read no
        page; another read 203 pages and never answered."""
        self.__dict__.setdefault("searches_unread", {})
        done = self.__dict__.setdefault("searches_done", {}).setdefault(owner, {})
        words = self.search_words(args)
        for (earlier, recent), result in reversed(done.items()):
            if recent != args.get("recent") or not words or not earlier:
                continue
            if len(words & earlier) / len(words | earlier) >= self.SAME_SEARCH:
                return {
                    **result,
                    "repeated": "You already made this search (or one with nearly the same "
                    "words): these are its results. Read the ones that fit with browser.fetch, "
                    "search for something different, or write your answer.",
                }
        if self.searches_unread.get(owner, 0) >= self.SEARCHES_BEFORE_READING:
            raise ValueError(
                f"You have made {self.SEARCHES_BEFORE_READING} searches without reading a page. "
                "Read the results that fit with browser.fetch first; search again after that."
            )
        now = time.monotonic()
        times = self.__dict__.setdefault("search_times", {}).setdefault(owner, [])
        times[:] = [t for t in times if now - t < 3600]
        if len(times) >= self.SEARCHES_PER_HOUR:
            raise ValueError(
                f"You have searched {len(times)} times in this hour: that is enough. Stop "
                "searching and write your answer now from the pages you have read, marking "
                "estimates as estimates and naming your sources."
            )
        times.append(now)
        self.searches_unread[owner] = self.searches_unread.get(owner, 0) + 1
        return None

    def remember_search(self, owner, args, result) -> None:
        done = self.__dict__.setdefault("searches_done", {}).setdefault(owner, {})
        done[(self.search_words(args), args.get("recent"))] = result
        while len(done) > 60:
            done.pop(next(iter(done)))

    READ_WITH_SEARCH = 3  # results Mavo reads for the agent with each search
    PAGE_ROOM = 5000  # of each page's view

    async def read_results(self, results, rule) -> list[dict]:
        """The top results of a search, read for the agent (one per site, the same rules as
        reading a page). Small models searched 23 times and never read a page; now every
        search comes back with what the best results say."""
        from mavo.web_fetch import fetch_page

        rule = rule or {"mode": "restricted", "domains": []}
        unrestricted = rule.get("mode") == "unrestricted"
        domains = with_companions(rule.get("domains") or [])
        picked, hosts = [], set()
        for item in results:
            host = without_www(urlsplit(item["url"]).hostname or "")
            if not item["url"].startswith("https://") or host in hosts:
                continue
            if not unrestricted and not host_allowed(item["url"], domains):
                continue
            hosts.add(host)
            picked.append(item)
            if len(picked) >= self.READ_WITH_SEARCH:
                break

        async def one(item):
            try:
                async with asyncio.timeout(25):
                    page = await fetch_page(item["url"], domains, unrestricted)
            except Exception:  # noqa: BLE001 - a page that cannot be read is left out
                return None
            if "needs_browser" in page:
                return None
            return {
                "url": page["url"],
                "title": page.get("title") or item["title"],
                "view": page["view"][: self.PAGE_ROOM],
            }

        read = await asyncio.gather(*(one(item) for item in picked))
        return [page for page in read if page]

    async def search_plainly(self, args, rule=None, *, read_pages=True) -> dict | None:
        """The search, read without the browser; None when only the browser can do it (a check
        page, an error, no results), and the browser searches instead."""
        import httpx

        from mavo.web_fetch import search_web

        query, recent = args["query"], args.get("recent")
        try:
            result = await search_web(query, recent)
            plain = plain_query(query)
            if "needs_browser" in result and plain and plain != query:
                result = await search_web(plain, recent)
                if "results" in result:
                    result["searched_as"] = plain
        except (httpx.HTTPError, OSError, ValueError):
            return None
        if result.get("throttled"):
            # The first engine asked for a rest: the second one searches instead.
            from mavo.web_fetch import search_backup

            reader = getattr(self, "search_key", None)
            try:
                key = reader() if reader else None
            except Exception:  # noqa: BLE001 - an unreadable key means the keyless engine
                key = None
            backup = await search_backup(query, key)
            if backup and backup["results"]:
                result = backup
        if result.get("throttled"):
            raise ValueError(
                "The search engine asked Mavo to slow down, so searching rests for a minute. "
                "Meanwhile read the results you already have with browser.fetch, and pages you "
                "know the address of (a well-known reference or official site's page) with "
                "browser.fetch directly; then write your answer from what you read.",
            )
        if "needs_browser" in result:
            return None
        if not result["results"] and SITE_FILTER.search(query):
            # Agents name sites that do not exist ("site:gate.npt.ac.in"): the same words
            # without the site find the real ones.
            wider = SITE_FILTER.sub(" ", query).strip()
            if wider:
                again = await search_web(wider, recent)
                if again.get("results"):
                    result = {**again, "searched_as": wider}
        if not result["results"]:
            return {
                **result,
                "untrusted": True,
                "verification": "local_tool_result",
                "next": "No results. Search again with other, simpler words (no site: filter).",
            }
        pages = await self.read_results(result["results"], rule) if read_pages else []
        if result.get("engine") == "Wikipedia":
            result["note"] = (
                "The main search engine is resting, so these results are from Wikipedia only. "
                "For other sites, fetch pages you know the address of with browser.fetch."
            )
        return {
            **result,
            **({"pages": pages} if pages else {}),
            "untrusted": True,
            "verification": "local_tool_result",
            "next": (
                "Mavo read the top results for you (pages). Answer from what they say; read "
                "more results or their LINKS with browser.fetch if they do not cover the task."
                if pages
                else "Fetch the results that fit the task with browser.fetch, several in one "
                "batch, and answer from what those pages say, not from these snippets."
            ),
        }

    async def perform(self, action, rule, scope_guard=None):
        self.check()
        task = asyncio.current_task()
        self.active_tasks.add(task)
        try:
            if action.operation == "terminal.run":
                return await self.terminal(action.arguments)
            if action.operation.startswith("project."):
                return await self.projects.perform(action, rule, scope_guard)
            owner = action.crew_id or "core"
            if action.operation in {"browser.fetch", "browser.read"}:
                self.__dict__.setdefault("searches_unread", {}).pop(owner, None)
            if action.operation == "browser.fetch":
                return await self.fetch(action.arguments, rule, owner, scope_guard)
            if action.operation == "browser.search":
                if earlier := self.searched_before(owner, action.arguments):
                    return earlier
            if action.operation == "browser.search" and not self.context:
                # Search without the browser (it opens only for the person's own accounts).
                # With the browser already open for this agent, it searches there as before.
                if found := await self.search_plainly(action.arguments, rule):
                    self.remember_search(owner, action.arguments, found)
                    if found.get("pages"):
                        self.__dict__.setdefault("searches_unread", {}).pop(owner, None)
                    return found
            if action.operation.startswith("browser."):
                return await self.browser(
                    action.operation, action.arguments, rule, action.crew_id or "core", scope_guard
                )
            if action.operation.startswith(("notes.", "files.")):
                from mavo import local_files

                place = getattr(getattr(self, "projects", None), "default_root", None)
                if place and not (rule or {}).get("folders"):
                    # Allowed with no folder of its own: the workplace chosen in setup, and only
                    # there. A note ("save the dates as a note") had nowhere it could go.
                    rule = {**(rule or {}), "mode": "restricted", "folders": [str(place)]}
                return await asyncio.to_thread(
                    local_files.perform, action.operation, action.arguments, rule
                )
            if action.operation in {
                "windows.clean_temp",
                "windows.lock",
                "windows.volume",
                "windows.media",
                "windows.speak",
            }:
                from mavo import pc_controls

                return await asyncio.to_thread(
                    pc_controls.perform, action.operation, action.arguments
                )
            if action.operation == "windows.sleep":
                # It returns only when the computer wakes: off the event loop.
                return await asyncio.to_thread(
                    self.windows, action.operation, action.arguments, rule
                )
            return self.windows(action.operation, action.arguments, rule)
        except (ValueError, OSError):
            raise
        except Exception as exc:
            raise RuntimeError(
                f"Desktop tool failed ({type(exc).__name__}). Check the target before retrying."
            ) from None
        finally:
            self.active_tasks.discard(task)
