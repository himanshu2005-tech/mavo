from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from mavo import knowledge_files as files
from mavo.desktop_actions import verify_typed_field
from mavo.file_retrieval import retrieve


@pytest.mark.asyncio
async def test_retrieval_finds_resume_details_past_old_cutoff_with_provenance(
    tmp_path, monkeypatch
):
    from contextlib import nullcontext

    import mavo.file_retrieval as retrieval

    runtime = SimpleNamespace(factory=lambda: nullcontext(None))
    monkeypatch.setattr(retrieval, "state", lambda _: {})
    files.add(
        tmp_path,
        "Resume.txt",
        (
            "Earlier experience. " * 300
            + "Expertise in PyTorch transformers embeddings and robotics."
        ).encode(),
    )
    rows = await retrieve(runtime, tmp_path, "PyTorch robotics")
    assert "PyTorch" in rows[0]["text"]
    assert rows[0]["offset"] > 4000
    assert rows[0]["name"] == "Resume.txt" and rows[0]["file_id"]
    assert rows[0]["untrusted"] and rows[0]["retrieval"] == "lexical"
    assert await retrieve(runtime, None, "resume") == []


@pytest.mark.asyncio
async def test_local_vectors_are_cached_but_query_is_fresh(tmp_path, monkeypatch):
    from contextlib import nullcontext

    import mavo.file_retrieval as retrieval

    runtime = SimpleNamespace(factory=lambda: nullcontext(None))
    monkeypatch.setattr(retrieval, "state", lambda _: {"level": "light", "status": "ready"})
    embedding = AsyncMock(side_effect=lambda _, model, texts: [[1.0, 0.0] for _ in texts])
    monkeypatch.setattr(retrieval, "embed", embedding)
    files.add(tmp_path, "Resume.txt", b"Python React software engineer")
    first = await retrieve(runtime, tmp_path, "software")
    assert first[0]["retrieval"] == "local_embedding"
    await retrieve(runtime, tmp_path, "React")
    assert embedding.await_count == 3  # chunks once, each query once


@pytest.mark.asyncio
async def test_typing_retries_once_without_submitting():
    element = SimpleNamespace(
        evaluate=AsyncMock(side_effect=["", "1234567890"]),
        press=AsyncMock(),
        press_sequentially=AsyncMock(),
    )
    await verify_typed_field(element, "1234567890")
    element.press.assert_awaited_once_with("ControlOrMeta+A", timeout=5000)
    element.press_sequentially.assert_awaited_once()


@pytest.mark.asyncio
async def test_rejected_form_value_is_not_reported_as_success():
    element = SimpleNamespace(
        evaluate=AsyncMock(return_value=""), press=AsyncMock(), press_sequentially=AsyncMock()
    )
    with pytest.raises(ValueError, match="Nothing was submitted"):
        await verify_typed_field(element, "1234567890")
