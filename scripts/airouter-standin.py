"""AIRouter stand-in, for testing only: speaks AIRouter's API on this computer and answers with
Claude, through the Claude Code command line you are signed in to. Mavo's own AIRouter code runs
unchanged; only the address differs, so tests spend Claude usage instead of AIRouter credit.

Start it with scripts/test-with-claude.ps1 (which also starts Mavo pointed at it), or by hand:
    backend/.venv/Scripts/python.exe scripts/airouter-standin.py [--port 8787] [--model sonnet]
then start Mavo with MAVO_AIROUTER_URL=http://127.0.0.1:8787/v1. Without that setting Mavo uses
the real AIRouter as always.

Each request is one fresh, tool-less Claude: every built-in tool off, no MCP servers, no settings,
hooks or CLAUDE.md, nothing kept afterwards, run in an empty folder. It can only write text back.
It listens on 127.0.0.1 only, and ignores the API key Mavo sends (any key works).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import tempfile
import time
import uuid
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

app = FastAPI(title="AIRouter stand-in (Claude)")
SETTINGS = {"model": "sonnet", "slots": asyncio.Semaphore(3), "calls": 0}
TIMEOUT = 90.0  # a Claude call that hangs is given up and tried once more (ask_claude)


def claude_exe() -> str:
    found = shutil.which("claude")
    if found:
        return found
    for guess in (Path.home() / ".local/bin/claude.exe", Path.home() / ".local/bin/claude"):
        if guess.exists():
            return str(guess)
    raise SystemExit("Claude Code is not installed: install it and sign in first.")


def text_of(content) -> str:
    """A message's text; a picture becomes a note (the stand-in does not pass pictures on)."""
    if isinstance(content, str):
        return content
    parts = []
    for part in content or []:
        if isinstance(part, dict) and part.get("type") in {"text", "input_text"}:
            parts.append(str(part.get("text") or ""))
        elif isinstance(part, dict):
            parts.append("[A picture was attached; this test stand-in cannot see pictures.]")
    return "\n".join(parts)


def split(messages: list[dict], json_only: bool) -> tuple[str, str]:
    system = "\n\n".join(text_of(m.get("content")) for m in messages if m.get("role") == "system")
    rest = [m for m in messages if m.get("role") != "system" and text_of(m.get("content")).strip()]
    if json_only:
        system += "\n\nReply with one JSON object only."
    if len(rest) == 1 and rest[0].get("role") == "user":
        return system, text_of(rest[0]["content"])
    lines = ["The conversation so far, oldest first. Write the assistant's next reply only.", ""]
    for m in rest:
        lines += [f"[{m.get('role', 'user')}]", text_of(m.get("content")), ""]
    return system, "\n".join(lines)


async def ask_claude(system: str, prompt: str) -> str:
    """One answer; a call that hangs or fails is tried once more. Mavo's planning turn expires
    after a few minutes, and one stuck call (300 seconds) used up all of it."""
    try:
        return await ask_claude_once(system, prompt)
    except RuntimeError as first:
        if "safeguards" in str(first):
            # Claude declined this text (sometimes a false alarm on ordinary news). Said back
            # plainly as the step's error; never re-sent to another model to get round it.
            raise
        print(f"   retrying after: {first}", flush=True)
        return await ask_claude_once(system, prompt)


async def ask_claude_once(system: str, prompt: str) -> str:
    async with SETTINGS["slots"]:
        with tempfile.TemporaryDirectory(prefix="standin-") as folder:
            system_file = Path(folder) / "system.txt"
            system_file.write_text(system or "You are a helpful assistant.", encoding="utf-8")
            process = await asyncio.create_subprocess_exec(
                claude_exe(), "-p", "--model", SETTINGS["model"], "--output-format", "json",
                "--tools", "", "--strict-mcp-config", "--setting-sources", "",
                "--no-session-persistence", "--system-prompt-file", str(system_file),
                cwd=folder,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                out, err = await asyncio.wait_for(process.communicate(prompt.encode("utf-8")), TIMEOUT)
            except TimeoutError:
                process.kill()
                raise RuntimeError("Claude took too long to answer") from None
    try:
        data = json.loads(out.decode("utf-8", "replace") or "{}")
    except ValueError:
        data = {}
    if process.returncode or data.get("is_error") or not isinstance(data.get("result"), str):
        raise RuntimeError(str(data.get("result") or err.decode("utf-8", "replace").strip() or "no reply")[:300])
    return data["result"]


@app.get("/v1/models")
async def models():
    return {"data": [{"id": f"claude-{SETTINGS['model']}", "object": "model", "tags": []}]}


@app.post("/v1/chat/completions")
async def chat(request: Request):
    body = await request.json()
    asked = str(body.get("model") or "")
    json_only = (body.get("response_format") or {}).get("type") == "json_object"
    system, prompt = split(body.get("messages") or [], json_only)
    started = time.monotonic()
    SETTINGS["calls"] += 1
    number = SETTINGS["calls"]
    try:
        text = await ask_claude(system, prompt)
    except Exception as exc:  # noqa: BLE001 - said back the way AIRouter says an error
        print(f"#{number} {asked} -> error after {time.monotonic() - started:.0f}s: {exc}", flush=True)
        return JSONResponse({"error": {"message": f"Stand-in (Claude) could not answer: {exc}"}}, 502)
    print(f"#{number} {asked} -> claude {SETTINGS['model']}: {len(prompt) + len(system)} chars in, "
          f"{len(text)} out, {time.monotonic() - started:.0f}s", flush=True)
    ident = "chatcmpl-" + uuid.uuid4().hex[:24]
    if body.get("stream"):
        async def events():
            for i in range(0, len(text), 400):
                chunk = {"id": ident, "object": "chat.completion.chunk", "model": asked,
                         "choices": [{"index": 0, "delta": {"content": text[i:i + 400]}, "finish_reason": None}]}
                yield f"data: {json.dumps(chunk)}\n\n"
            done = {"id": ident, "object": "chat.completion.chunk", "model": asked,
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
            yield f"data: {json.dumps(done)}\n\ndata: [DONE]\n\n"
        return StreamingResponse(events(), media_type="text/event-stream")
    return {
        "id": ident,
        "object": "chat.completion",
        "model": asked,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--model", default="sonnet", help="Claude model: sonnet, haiku or opus")
    args = parser.parse_args()
    SETTINGS["model"] = args.model
    claude_exe()
    print(f"AIRouter stand-in on http://127.0.0.1:{args.port}/v1, answered by Claude {args.model}.", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
