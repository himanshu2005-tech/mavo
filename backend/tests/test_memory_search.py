"""Memory by meaning: the person picks an effort, its model downloads, and facts are found by
what they mean as well as by shared names; if anything fails, links alone still work."""

import asyncio
import json
import time

import httpx

from mavo import memory_search
from mavo.memory_search import by_meaning, recall

# A fake Ollama: each text becomes a vector by the topic it is about.
TOPICS = {"manager": [1, 0, 0], "boss": [0.95, 0.05, 0], "gym": [0, 1, 0], "pune": [0, 0, 1]}


def vector(text):
    for word, v in TOPICS.items():
        if word in text.lower():
            return v
    return [0.1, 0.1, 0.1]


def fake_ollama(client, *, broken=False):
    runtime = client.app.state.crew_runtime
    calls = {"embed": 0, "pull": 0}

    async def handler(request):
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "test"})
        if request.url.path == "/api/pull":
            calls["pull"] += 1
            lines = [
                {"status": "pulling", "total": 100, "completed": 40},
                {"status": "pulling", "total": 100, "completed": 100},
                {"status": "success"},
            ]
            return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines))
        if request.url.path == "/api/embed":
            calls["embed"] += 1
            if broken:
                return httpx.Response(500)
            texts = json.loads(request.content)["input"]
            return httpx.Response(200, json={"embeddings": [vector(t) for t in texts]})
        return httpx.Response(404)

    runtime.router.ollama.transport = httpx.MockTransport(handler)
    return runtime, calls


def wait_ready(client, auth):
    for _ in range(100):
        now = client.get("/api/v1/memory/search", headers=auth).json()
        if now["status"] != "downloading":
            return now
        time.sleep(0.05)
    raise AssertionError("never finished downloading")


def test_an_effort_is_picked_downloaded_and_finds_facts_by_meaning(client, auth, tmp_path):
    memory_search.VECTORS = tmp_path / "vectors.json"
    runtime, calls = fake_ollama(client)
    first = client.get("/api/v1/memory/search", headers=auth).json()
    assert first["level"] == "off" and first["can_download"]
    assert [x["id"] for x in first["levels"]] == ["light", "balanced", "deep"]
    assert "model" not in json.dumps(first)  # efforts, never a model's name
    picked = client.put("/api/v1/memory/search", headers=auth, json={"level": "light"}).json()
    assert picked["status"] == "downloading"
    assert wait_ready(client, auth)["status"] == "ready" and calls["pull"] == 1

    lines = ["Priya is their manager", "Their gym is Cult Fit", "They live in Pune"]
    found = asyncio.run(by_meaning(runtime, lines, "My boss asked for the report"))
    assert found == ["Priya is their manager"]  # no shared word: found by meaning
    # Kept: the facts are not turned into vectors again.
    before = calls["embed"]
    asyncio.run(by_meaning(runtime, lines, "my boss"))
    assert calls["embed"] == before + 1  # only the question
    both = asyncio.run(recall(runtime, lines, "my boss is at the gym today"))
    assert both == ["Priya is their manager", "Their gym is Cult Fit"]

    off = client.put("/api/v1/memory/search", headers=auth, json={"level": "off"}).json()
    assert off["status"] == "off"
    assert asyncio.run(by_meaning(runtime, lines, "my boss")) == []
    assert (
        client.put("/api/v1/memory/search", headers=auth, json={"level": "huge"}).status_code == 400
    )


def test_when_the_memory_model_fails_links_still_work(client, auth, tmp_path):
    memory_search.VECTORS = tmp_path / "vectors.json"
    runtime, _ = fake_ollama(client, broken=True)
    client.put("/api/v1/memory/search", headers=auth, json={"level": "light"})
    wait_ready(client, auth)
    lines = ["Rahul Mehta is their mentor", "Their gym is Cult Fit"]
    assert asyncio.run(recall(runtime, lines, "Mail from Rahul")) == lines[:1]


def test_without_ollama_it_says_so_plainly(client, auth):
    runtime = client.app.state.crew_runtime

    async def down(request):
        raise httpx.ConnectError("closed")

    runtime.router.ollama.transport = httpx.MockTransport(down)
    assert client.get("/api/v1/memory/search", headers=auth).json()["can_download"] is False
    said = client.put("/api/v1/memory/search", headers=auth, json={"level": "light"})
    assert said.status_code == 409 and "Ollama" in said.text
