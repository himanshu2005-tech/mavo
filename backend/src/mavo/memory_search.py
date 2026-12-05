"""Finding the facts that matter by meaning, not only by shared names: "my boss" finds "Priya is
their manager". A small local embedding model (through Ollama, on this computer, so no fact leaves
it) turns each fact and each run into a vector; the closest facts join those found by links
(team_memory.recall). The person picks how much effort memory takes (Light, Balanced, Deep, or
Off), never a model name; the model for that effort is downloaded when they pick it.

Anything that fails here (Ollama closed, a model still downloading) falls back to links alone:
memory never stops an agent.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from mavo.database import WorkspaceSetting

logger = logging.getLogger(__name__)

KEY = "memory-search"
# Effort the person picks -> the model it uses (never shown) and its download size, in MB.
LEVELS = {
    "light": ("all-minilm", 46),
    "balanced": ("nomic-embed-text", 274),
    "deep": ("mxbai-embed-large", 670),
}
TOP = 6  # facts found by meaning, at most, beside those found by links
NEAR = 0.12  # how close to the best match a fact must be to count
FLOOR = 0.3  # and at least this close
VECTORS: Path | None = None  # set at start (main.py): where fact vectors are kept
_jobs: dict[str, asyncio.Task] = {}


def state(session) -> dict:
    saved = session.get(WorkspaceSetting, KEY)
    return dict(saved.value or {}) if saved else {}


def save(session, **change) -> dict:
    value = {**state(session), **change}
    saved = session.get(WorkspaceSetting, KEY)
    if saved:
        saved.value = value
    else:
        session.add(WorkspaceSetting(key=KEY, value=value))
    return value


def client(runtime, timeout: float = 30.0) -> httpx.AsyncClient:
    ollama = runtime.router.ollama
    return httpx.AsyncClient(
        base_url=ollama.base_url, timeout=timeout, transport=getattr(ollama, "transport", None)
    )


async def available(runtime) -> bool:
    try:
        async with client(runtime, 3.0) as http:
            return (await http.get("/api/version")).status_code == 200
    except (httpx.HTTPError, AttributeError):
        return False


async def download(runtime, level: str) -> None:
    """Pulls the model for this effort, keeping its progress for the screen."""
    model = LEVELS[level][0]
    factory = runtime.factory
    try:
        async with client(runtime, None) as http:
            async with http.stream("POST", "/api/pull", json={"model": model}) as response:
                response.raise_for_status()
                last = -1
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    step = json.loads(line)
                    if step.get("error"):
                        raise RuntimeError(step["error"])
                    total, done = step.get("total") or 0, step.get("completed") or 0
                    percent = int(done * 100 / total) if total else last
                    if percent != last and percent >= 0:
                        last = percent
                        with factory() as session:
                            if state(session).get("level") == level:
                                save(session, progress=percent)
                                session.commit()
        with factory() as session:
            if state(session).get("level") == level:
                save(session, status="ready", progress=100, error=None)
                session.commit()
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - said on screen; memory keeps working by links
        logger.warning("Could not download the memory model", exc_info=True)
        with factory() as session:
            if state(session).get("level") == level:
                save(session, status="failed", error=f"Could not download it: {str(exc)[:160]}")
                session.commit()


def choose(runtime, level: str) -> dict:
    """The person's choice: Off, or an effort whose model is downloaded now (in the background)."""
    with runtime.factory() as session:
        if level == "off":
            value = save(session, level="off", status="off", progress=0, error=None)
        else:
            value = save(session, level=level, status="downloading", progress=0, error=None)
        session.commit()
    for job in _jobs.values():
        job.cancel()
    _jobs.clear()
    if level != "off":
        _jobs[level] = asyncio.get_running_loop().create_task(download(runtime, level))
    return value


def _load() -> dict:
    try:
        return json.loads(VECTORS.read_text("utf-8")) if VECTORS and VECTORS.exists() else {}
    except (OSError, ValueError):
        return {}


def _store(vectors: dict) -> None:
    if VECTORS is None:
        return
    try:
        VECTORS.parent.mkdir(parents=True, exist_ok=True)
        VECTORS.write_text(json.dumps(vectors), "utf-8")
    except OSError:
        logger.info("Could not keep memory vectors", exc_info=True)


def _id(model: str, text: str) -> str:
    return hashlib.sha256(f"{model}\0{text}".encode()).hexdigest()[:24]


async def embed(runtime, model: str, texts: list[str]) -> list[list[float]]:
    async with client(runtime) as http:
        response = await http.post("/api/embed", json={"model": model, "input": texts})
        response.raise_for_status()
        found = response.json().get("embeddings") or []
    if len(found) != len(texts):
        raise ValueError("The memory model gave the wrong number of answers")
    return found


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    size = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / size if size else 0.0


async def by_meaning(runtime, lines: list[str], about: str) -> list[str]:
    """The facts closest in meaning to this run; [] when memory search is off or not ready."""
    with runtime.factory() as session:
        now = state(session)
    if now.get("status") != "ready" or now.get("level") not in LEVELS or not lines:
        return []
    model = LEVELS[now["level"]][0]
    kept = _load()
    missing = [t for t in dict.fromkeys(lines) if _id(model, t) not in kept]
    for start in range(0, len(missing), 64):
        batch = missing[start : start + 64]
        for text, vector in zip(batch, await embed(runtime, model, batch), strict=True):
            kept[_id(model, text)] = [round(x, 5) for x in vector]
    if missing:
        alive = {_id(model, t) for t in lines}
        _store({k: v for k, v in kept.items() if k in alive})
    [query] = await embed(runtime, model, [about[:4000]])
    scored = sorted(((cosine(query, kept[_id(model, t)]), t) for t in lines), reverse=True)
    if not scored:
        return []
    best = scored[0][0]
    return [t for s, t in scored[:TOP] if s >= max(FLOOR, best - NEAR)]


async def recall(runtime, lines: list[str], about: str, limit: int = 12) -> list[str]:
    """By links, then by meaning (when the person turned it on), in the order they were kept."""
    from mavo.team_memory import recall as linked

    picked = linked(lines, about, limit)
    try:
        near = await by_meaning(runtime, lines, about)
    except Exception:  # noqa: BLE001 - links alone, then
        logger.info("Memory search by meaning failed; using links only", exc_info=True)
        near = []
    room = max(0, limit - len(picked))
    chosen = set(picked) | set([t for t in near if t not in picked][:room])
    return [t for t in lines if t in chosen]


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    level: str


def view(value: dict, ollama: bool) -> dict:
    return {
        "level": value.get("level") or "off",
        "status": value.get("status") or "off",
        "progress": int(value.get("progress") or 0),
        "error": value.get("error"),
        "can_download": ollama,
        "levels": [{"id": k, "size_mb": size} for k, (_, size) in LEVELS.items()],
    }


def build_memory_search_api(runtime) -> APIRouter:
    router = APIRouter()

    @router.get("/memory/search")
    async def status():
        with runtime.factory() as session:
            value = state(session)
        return view(value, await available(runtime))

    @router.put("/memory/search")
    async def pick(payload: Choice):
        if payload.level != "off" and payload.level not in LEVELS:
            raise HTTPException(400, "Choose Light, Balanced, Deep or Off.")
        ollama = await available(runtime)
        if payload.level != "off" and not ollama:
            raise HTTPException(409, "Open Ollama first: memory runs on this computer.")
        return view(choose(runtime, payload.level), ollama)

    return router
