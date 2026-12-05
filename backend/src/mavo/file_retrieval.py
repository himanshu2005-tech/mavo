"""Bounded local retrieval over upload-time extracted text; no cloud embeddings."""

import hashlib
import json
import logging
import re

import httpx

from mavo import knowledge_files as files
from mavo.memory_search import LEVELS, cosine, embed, state

logger = logging.getLogger(__name__)


async def retrieve(runtime, folder, query, limit=6):
    if folder is None:
        return []
    limit = max(1, min(12, limit))
    chunks = []
    for item in files.listing(folder):
        text = files.text_of(folder, item)
        for start in range(0, len(text), 1000):
            excerpt = text[start : start + 1200]
            chunks.append(
                {
                    "id": f"{item['id']}:{start}",
                    "file_id": item["id"],
                    "name": item["name"],
                    "offset": start,
                    "text": excerpt,
                    "untrusted": True,
                    "source": "saved_file",
                }
            )
    if not chunks:
        return []
    # Lexical fallback works offline and never drops a resume merely because Ollama is off.
    words = set(re.findall(r"\w{3,}", query.casefold()))
    scores = [
        len(words & set(re.findall(r"\w{3,}", (c["name"] + " " + c["text"]).casefold())))
        for c in chunks
    ]
    with runtime.factory() as session:
        setting = state(session)
    model = LEVELS.get(setting.get("level"), (None,))[0]
    method = "lexical"
    if model and setting.get("status") == "ready":
        try:
            # Content-addressed cache: deleted/edited files cannot return old excerpts.
            # The per-workspace file directory is also the account-isolation boundary.
            candidates = sorted(range(len(chunks)), key=lambda i: scores[i], reverse=True)[:120]
            texts = [chunks[i]["text"] for i in candidates]
            key = hashlib.sha256((model + json.dumps(texts)).encode()).hexdigest()
            cache = files.folder(folder) / f"retrieval-{key}.json"
            try:
                vectors = json.loads(cache.read_text("utf-8"))
                if len(vectors) != len(texts):
                    raise ValueError("Invalid vector cache")
            except (OSError, ValueError):
                vectors = await embed(runtime, model, texts)
                # Cache is optional; failure to write it must not prevent reading a file.
                try:
                    cache.write_text(json.dumps(vectors), encoding="utf-8")
                except OSError:
                    logger.info("File vectors could not be cached", exc_info=True)
            [vector] = await embed(runtime, model, [query[:4000]])
            ranked = sorted(
                zip(candidates, vectors, strict=True),
                key=lambda pair: cosine(vector, pair[1]),
                reverse=True,
            )
            method = "local_embedding"
            selected = [i for i, _ in ranked[:limit]]
        except (httpx.HTTPError, ValueError, AttributeError, TypeError):
            logger.info("File retrieval using offline text fallback", exc_info=True)
            selected = sorted(range(len(chunks)), key=lambda i: scores[i], reverse=True)[:limit]
    else:
        selected = sorted(range(len(chunks)), key=lambda i: scores[i], reverse=True)[:limit]
    return [{**chunks[i], "retrieval": method} for i in selected]
