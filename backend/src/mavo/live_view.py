"""See what Mavo's browser is doing, from inside the app.

The browser streams its own page as pictures (Chrome's screencast), so watching costs nothing
while nobody looks: the stream starts when the app asks for a picture and stops on its own a
little after the last look. Each picture comes with the address and what Mavo is doing right now
("Clicking "Page 3""); the element it is about to use is outlined on the page itself (see
DesktopActions.point_at), so the picture shows it too.

Read-only by design: nothing here can click or type. Pictures stay on this computer, served only
to the app with its per-launch token."""

from __future__ import annotations

import asyncio
import contextlib
import time

IDLE = 15.0  # seconds after the last look before the stream stops
FIRST_FRAME = 1.5  # seconds to wait for the stream before taking one picture instead


class LiveView:
    def __init__(self, desktop):
        self.desktop = desktop
        self.page = None
        self.cdp = None
        self.frame: str | None = None  # base64 JPEG, as Chrome sends it
        self.seq = 0
        self.viewed_at = 0.0
        self.watcher: asyncio.Task | None = None
        self.lock = asyncio.Lock()

    @property
    def watched(self) -> bool:
        """Someone is looking right now (the app asked for a picture a moment ago)."""
        return time.monotonic() - self.viewed_at < 4

    def _frame(self, params):
        self.frame = params.get("data")
        self.seq += 1
        cdp = self.cdp
        if cdp is not None:
            asyncio.ensure_future(self._ack(cdp, params.get("sessionId")))

    @staticmethod
    async def _ack(cdp, session_id):
        with contextlib.suppress(Exception):
            await cdp.send("Page.screencastFrameAck", {"sessionId": session_id})

    async def attach(self) -> bool:
        """Stream the page the agent is working on; follow it when that page changes (a new
        tab it moved to). False when Mavo's browser has no page open."""
        page = self.desktop.page
        if page is None or page.is_closed():
            await self.detach()
            return False
        if self.page is page and self.cdp is not None:
            return True
        await self.detach()
        cdp = await page.context.new_cdp_session(page)
        cdp.on("Page.screencastFrame", self._frame)
        await cdp.send(
            "Page.startScreencast",
            {"format": "jpeg", "quality": 60, "maxWidth": 1280, "maxHeight": 900},
        )
        self.page, self.cdp, self.frame = page, cdp, None
        if self.watcher is None or self.watcher.done():
            self.watcher = asyncio.create_task(self._stop_when_unwatched())
        return True

    async def detach(self):
        cdp, self.cdp, self.page = self.cdp, None, None
        if cdp is not None:
            with contextlib.suppress(Exception):
                await cdp.send("Page.stopScreencast")
            with contextlib.suppress(Exception):
                await cdp.detach()

    async def _stop_when_unwatched(self):
        while self.cdp is not None and time.monotonic() - self.viewed_at < IDLE:
            await asyncio.sleep(1)
        async with self.lock:
            if time.monotonic() - self.viewed_at >= IDLE:
                await self.detach()
                self.frame = None

    async def look(self, since: int = 0) -> dict:
        """The latest picture (only if newer than `since`), the address and what is being done."""
        self.viewed_at = time.monotonic()
        async with self.lock:
            try:
                attached = await self.attach()
            except Exception:  # noqa: BLE001 - a page mid-close: nothing to show this time
                attached = False
            if not attached:
                self.frame = None
                return {"open": False}
            page = self.page
            if self.frame is None:
                # A page that is not repainting sends no picture: wait briefly, then take one.
                waited = time.monotonic()
                while self.frame is None and time.monotonic() - waited < FIRST_FRAME:
                    await asyncio.sleep(0.1)
                if self.frame is None:
                    with contextlib.suppress(Exception):
                        import base64

                        shot = await page.screenshot(type="jpeg", quality=60, timeout=4000)
                        self.frame = base64.b64encode(shot).decode()
                        self.seq += 1
        title = ""
        with contextlib.suppress(Exception):
            title = await asyncio.wait_for(page.title(), 2)
        doing = dict(getattr(self.desktop, "doing", None) or {})
        if doing.get("finished") and time.time() - doing["finished"] > 4:
            doing = {}
        return {
            "open": True,
            "url": page.url,
            "title": title,
            "doing": doing.get("text") or None,
            "busy": bool(doing) and not doing.get("finished"),
            "seq": self.seq,
            **({"frame": self.frame} if self.frame and self.seq != since else {}),
        }
