"""Authenticated long-poll snapshots; SQLite remains the durable alert queue.

A pending HTTP request wakes a desktop whose JavaScript interval timers were
throttled. No model/provider calls; the ordinary due endpoint remains a fallback.
"""

import asyncio
import hashlib
import json
from time import monotonic


def snapshot(items):
    data = [item.model_dump(mode="json") for item in items]
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return {"cursor": digest, "reminders": data}


async def wait_for_change(read, cursor, disconnected, *, timeout=20.0, interval=0.25):
    deadline = monotonic() + timeout
    while True:
        value = await asyncio.to_thread(read)
        if value["cursor"] != cursor or monotonic() >= deadline:
            return value
        if await disconnected():
            raise asyncio.CancelledError
        await asyncio.sleep(interval)
