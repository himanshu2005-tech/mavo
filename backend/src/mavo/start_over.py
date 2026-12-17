"""Start over: every connection is revoked and everything Mavo kept is deleted, so the person goes
through setup again from the first step.

Every running agent and task is stopped first, then every connection is revoked, so nothing can
act while the rest goes: Google (its token revoked at Google), GitHub, news feeds, Notion and
Slack, WhatsApp (unlinked on its side), Telegram, saved
website logins and model keys. Then every agent, run, action permission, pending action, alert,
chat, memory fact and saved file is deleted, and so are the models Mavo downloaded (the memory
search embedding models) and the voice settings. Models the person pulled into Ollama themselves
are theirs and stay.
"""

from __future__ import annotations

import logging
import shutil

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, select

from mavo.database import Base, ModelRoute, ProviderConfig, WorkspaceSetting

logger = logging.getLogger(__name__)

KEEP: set[str] = set()  # nothing: Mavo has no account to keep
CONFIRM = "start over"


class StartOver(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: str


async def start_over(runtime, *, google, connectors, telegram, site_logins, credentials) -> list:
    """Returns what could not be finished, in plain words (empty when all of it was)."""
    left: list[str] = []
    for job in list(getattr(runtime.task_runner, "jobs", {}).values()):
        job.cancel()
    for crew_id in list(getattr(runtime, "tasks", {})):
        runtime.cancel(crew_id)  # every running agent stops before anything is revoked
    desktop = getattr(getattr(runtime, "actions", None), "desktop", None)
    if desktop is not None:
        try:
            await desktop.close()  # the agents' browser and any desktop control
        except Exception:  # noqa: BLE001
            logger.warning("Could not close desktop tools", exc_info=True)
    try:
        await google.revoke()
    except Exception:  # noqa: BLE001 - the rest still goes
        logger.warning("Could not revoke Google", exc_info=True)
    if connectors is not None:
        for provider in ("github", "feeds"):
            try:
                await connectors.disconnect(provider)
            except Exception:  # noqa: BLE001
                logger.warning("Could not disconnect %s", provider, exc_info=True)
        # Notion, Slack (MCP) and WhatsApp keep their sign-ins outside the database (tokens in
        # Windows' credential store, WhatsApp's keys in its folder), so they are let go of here;
        # left behind, Connect quietly reused them and setup never asked to sign in again.
        mcp = getattr(connectors, "mcp", None)
        if mcp is not None:
            from mavo.mcp_connectors import SERVERS

            for key in SERVERS:
                try:
                    mcp.disconnect(key)
                except Exception:  # noqa: BLE001
                    logger.warning("Could not disconnect %s", key, exc_info=True)
        whatsapp = getattr(connectors, "whatsapp", None)
        if whatsapp is not None:
            try:
                await whatsapp.disconnect()  # unlinks this computer on WhatsApp's side too
            except Exception:  # noqa: BLE001
                logger.warning("Could not disconnect WhatsApp", exc_info=True)
    if telegram is not None:
        telegram.disconnect()
    with runtime.factory() as session:
        memory = session.get(WorkspaceSetting, "memory-search")
        had_memory_model = bool(memory and (memory.value or {}).get("level") not in (None, "off"))
        logins = session.get(WorkspaceSetting, "site-logins")
        hosts = list((logins.value or {}).keys()) if logins else []
        saved = [*session.scalars(select(ModelRoute)), *session.scalars(select(ProviderConfig))]
        keys = {r.credential_id for r in saved if getattr(r, "credential_id", None)}
    for host in hosts:
        try:
            site_logins.delete(host)
        except Exception:  # noqa: BLE001
            logger.warning("Could not delete a saved login", exc_info=True)
    for key in keys:
        credentials.delete(key)
    with runtime.factory() as session:
        for table in reversed(Base.metadata.sorted_tables):
            if table.name == WorkspaceSetting.__tablename__:
                session.execute(delete(table).where(table.c.key.not_in(KEEP)))
            else:
                session.execute(delete(table))
        session.commit()
    import mavo.knowledge_files as knowledge_files

    if knowledge_files.ACTIVE is not None:
        shutil.rmtree(knowledge_files.folder(knowledge_files.ACTIVE), ignore_errors=True)
    import mavo.memory_search as memory_search

    if memory_search.VECTORS is not None:
        memory_search.VECTORS.unlink(missing_ok=True)
    if not await delete_models(runtime) and had_memory_model:
        left.append(
            "Memory models: Ollama was not reachable, so its embedding models were not removed. "
            "Open Ollama and run: ollama rm all-minilm nomic-embed-text mxbai-embed-large"
        )
    for cache in (getattr(runtime, "google_pool", None), getattr(connectors, "cache", None)):
        try:
            cache.clear()
        except Exception:  # noqa: BLE001
            pass
    return left


async def delete_models(runtime) -> bool:
    """Deletes the embedding models Mavo downloaded for memory search (every effort level).
    False only when one may still be on the computer: Ollama could not be reached."""
    import httpx

    import mavo.memory_search as memory_search

    for job in list(memory_search._jobs.values()):
        job.cancel()
    memory_search._jobs.clear()
    if getattr(getattr(runtime, "router", None), "ollama", None) is None:
        return True
    try:
        async with memory_search.client(runtime, 30.0) as http:
            for model, _ in memory_search.LEVELS.values():
                response = await http.request("DELETE", "/api/delete", json={"model": model})
                if response.status_code not in {200, 404}:  # 404: never downloaded
                    response.raise_for_status()
        return True
    except (httpx.HTTPError, AttributeError):
        logger.warning("Could not delete the memory models", exc_info=True)
        return False


def build_start_over_api(runtime, **stores) -> APIRouter:
    router = APIRouter()

    @router.post("/start-over")
    async def run(payload: StartOver):
        if payload.confirm.strip().lower() != CONFIRM:
            raise HTTPException(400, f'Type "{CONFIRM}" to confirm.')
        return {"left": await start_over(runtime, **stores)}

    return router
