"""Mavo's workplace: the one folder on this computer where Mavo works.

Chosen in setup (and changeable in Settings), it is where new projects go and the only place a
one-time agent may read, write and run commands. Choosing it turns on those defaults, limited to
that folder: deleting a file still always asks, and every command still has its safety review.
A default the person set in Actions themselves is never replaced: the workplace is only added to
the folders it already allows.
"""

from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from mavo.database import WorkspaceSetting

KEY = "workplace"
# What a one-time agent may do in the workplace, and only there.
WORKS_IN = (
    "files.list",
    "files.read",
    "files.find",
    "files.write",
    "files.copy",
    "files.move",
    "files.backup",
    "files.delete",
    "terminal.run",
    "project.create",
    "project.write",
    "project.read",
)


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    folder: str = Field(min_length=3, max_length=400)


def suggested() -> Path:
    return Path(os.environ.get("USERPROFILE", Path.home())) / "Documents" / "Mavo"


def current(session) -> Path | None:
    saved = session.get(WorkspaceSetting, KEY)
    folder = (saved.value or {}).get("folder") if saved else None
    return Path(folder) if folder else None


def refused(folder: Path) -> str | None:
    """Why a folder cannot be Mavo's workplace, or None: a drive's root or Windows' own folders
    would let one-time agents work across the whole computer."""
    if not folder.is_absolute():
        return "Choose a full folder path."
    if folder.parent == folder:
        return "Choose a folder, not a whole drive."
    system = [
        os.environ.get(name)
        for name in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData")
    ]
    for root in [Path(s) for s in system if s]:
        if folder == root or folder.is_relative_to(root):
            return "Choose a folder of your own, not one of Windows' or your programs'."
    if folder == Path.home():
        return "Choose a folder inside your user folder, not the whole of it."
    return None


def apply(session, runtime, folder: Path, before: Path | None = None) -> None:
    """New projects go to the folder, and a one-time agent may work in it (and only there)."""
    projects = getattr(
        getattr(getattr(runtime, "actions", None), "desktop", None), "projects", None
    )
    if projects is not None:
        projects.default_root = folder
    rules = runtime.actions.rules
    for operation in WORKS_IN:
        key = rules.key(operation, None)
        saved = session.get(WorkspaceSetting, key)
        value = dict(saved.value or {}) if saved else {}
        ours = not saved or value.get("origin") == "workplace" or not value.get("enabled")
        if ours:
            value = {
                **value,
                "enabled": True,
                "mode": "restricted",
                "folders": [str(folder)],
                "origin": "workplace",
            }
        elif value.get("mode") == "restricted":
            # Theirs: kept, with the workplace added (and the one it replaces taken out).
            kept = [f for f in value.get("folders") or [] if not before or f != str(before)]
            value["folders"] = list(dict.fromkeys([*kept, str(folder)]))[:8]
        else:
            continue  # allowed anywhere already, as they chose
        for field in ("domains", "apps", "recipients", "repositories"):
            value.setdefault(field, [])
        value["revision"] = str(uuid4())
        if saved:
            saved.value = value
        else:
            session.add(WorkspaceSetting(key=key, value=value))


def choose(session, runtime, folder: Path) -> Path:
    if why := refused(folder):
        raise HTTPException(400, why)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / f".mavo-{uuid4().hex[:8]}"
        probe.write_text("", encoding="utf-8")
        probe.unlink()
    except OSError:
        raise HTTPException(400, "Mavo cannot write in that folder. Choose another.") from None
    before = current(session)
    saved = session.get(WorkspaceSetting, KEY)
    if saved:
        saved.value = {"folder": str(folder)}
    else:
        session.add(WorkspaceSetting(key=KEY, value={"folder": str(folder)}))
    apply(session, runtime, folder, before)
    session.commit()
    return folder


def view(session) -> dict:
    folder = current(session)
    return {"folder": str(folder) if folder else None, "suggested": str(suggested())}


def build_workplace_api(runtime) -> APIRouter:
    router = APIRouter()

    @router.get("/workplace")
    def status():
        with runtime.factory() as session:
            return view(session)

    @router.put("/workplace")
    def pick(payload: Choice):
        with runtime.factory() as session:
            choose(session, runtime, Path(payload.folder.strip().strip('"')))
            return view(session)

    return router


def at_start(runtime) -> None:
    """New projects go to the chosen workplace from the moment Mavo starts."""
    with runtime.factory() as session:
        folder = current(session)
    projects = getattr(
        getattr(getattr(runtime, "actions", None), "desktop", None), "projects", None
    )
    if folder and projects is not None:
        projects.default_root = folder


def listing(folder: Path, most: int = 60) -> list[str]:
    """What is in the workplace, two levels down, as paths in it ("Reports/", "Reports/q3.pdf"):
    for an agent to name what it sends. Hidden files and links are left out."""
    found: list[str] = []
    try:
        for path in sorted(folder.iterdir()):
            if path.name.startswith(".") or path.is_symlink():
                continue
            found.append(path.name + ("/" if path.is_dir() else ""))
            if path.is_dir():
                for inner in sorted(path.iterdir())[:10]:
                    if not inner.name.startswith(".") and not inner.is_symlink():
                        found.append(f"{path.name}/{inner.name}" + ("/" if inner.is_dir() else ""))
            if len(found) >= most:
                break
    except OSError:
        return found
    return found[:most]


def confine(session, operation: str, rule):
    """An agent's file action or command with no folder of its own works in the workplace, and
    only there; one the person limited to folders keeps them. Anything else is unchanged."""
    folder_scoped = (
        operation.split(".")[0] in {"files", "terminal"} or operation == "project.create"
    )
    place = current(session)
    if not folder_scoped or place is None or not rule.enabled or rule.folders:
        return rule
    return rule.model_copy(update={"mode": "restricted", "folders": [str(place)]})
