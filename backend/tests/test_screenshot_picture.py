# ruff: noqa: E501
"""browser.screenshot saves a picture in the workplace; user.remind {picture} shows it on the
desktop and sends it to Telegram as a photo (a payment QR code to scan from the phone)."""

import asyncio
from pathlib import Path

import pytest

from mavo.database import ReminderEvent, WorkspaceSetting
from mavo.desktop_actions import DESKTOP_MODELS, DesktopActions

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def test_a_screenshot_is_saved_in_the_workplace_screenshots_folder(tmp_path):
    desktop = DesktopActions(tmp_path / "automation")
    desktop.projects.default_root = tmp_path / "work"
    taken = {}

    class Page:
        async def screenshot(self, path, full_page, timeout):
            taken["whole"] = full_page
            Path(path).write_bytes(PNG)

    desktop.page = Page()
    args = DESKTOP_MODELS["browser.screenshot"](name="upi qr / pay!", whole=True).model_dump()
    said = asyncio.run(desktop.screenshot(args))
    path = Path(said["screenshot"])
    assert path.parent == tmp_path / "work" / "Screenshots" and path.suffix == ".png"
    assert path.name.startswith("upi qr pay ") and taken["whole"] is True  # no / or ! kept
    assert "user.remind" in said["to_send"]


def workplace(runtime, folder):
    from mavo.workplace import KEY

    with runtime.factory() as session:
        session.merge(WorkspaceSetting(key=KEY, value={"folder": str(folder)}))
        session.commit()


def test_a_reminder_carries_a_picture_from_the_workplace_only(client, auth, tmp_path):
    from mavo.action_sources import Remind, Unavailable, remind

    runtime = client.app.state.crew_runtime
    runner = runtime.task_runner
    workplace(runtime, tmp_path / "work")
    shot = tmp_path / "work" / "Screenshots" / "upi-qr.png"
    shot.parent.mkdir(parents=True)
    shot.write_bytes(PNG)
    outside = tmp_path / "secret.png"
    outside.write_bytes(PNG)

    said = asyncio.run(remind(runner, Remind(message="Scan to pay", picture=str(shot))))
    assert "with the picture" in said
    with runtime.factory() as session:
        event = session.query(ReminderEvent).filter(ReminderEvent.message.like("Scan%")).one()
        assert event.message.endswith(f"Picture: {shot.resolve()}")
    got = client.get(f"/api/v1/reminders/{event.id}/picture", headers=auth)
    assert got.status_code == 200 and got.content == PNG and got.headers["content-type"] == "image/png"

    for bad in (str(outside), str(tmp_path / "work" / "nope.png")):
        with pytest.raises(Unavailable):
            asyncio.run(remind(runner, Remind(message="x", picture=bad)))


def test_telegram_sends_the_picture_as_a_photo(client, auth, tmp_path):
    from mavo.database import utcnow
    from tests.test_telegram import add_crew, linked

    runtime, bridge, tg = linked(client, auth)
    workplace(runtime, tmp_path / "work")
    shot = tmp_path / "work" / "Screenshots" / "upi-qr.png"
    shot.parent.mkdir(parents=True)
    shot.write_bytes(PNG)
    crew_id = add_crew(runtime, name="Pay AIRouter")
    uploads = []
    inner = bridge.transport.handler

    async def handler(request):
        if request.url.path.endswith("/sendPhoto"):
            uploads.append(request.content)
            import httpx

            return httpx.Response(200, json={"ok": True, "result": {"message_id": 9}})
        return await inner(request)

    import httpx

    bridge.transport = httpx.MockTransport(handler)
    now = utcnow()
    with runtime.factory() as session:
        session.add(
            ReminderEvent(
                crew_id=crew_id,
                crew_name="Pay AIRouter",
                kind="crew_update",
                message=f"Scan this UPI code to pay.\n\nPicture: {shot.resolve()}",
                scheduled_for=now,
                local_date=now.date().isoformat(),
                deduplication_key="pic-test",
                status="pending",
            )
        )
        session.commit()
    asyncio.run(bridge.tick(0))
    assert len(uploads) == 1
    body = uploads[0]
    assert PNG in body and b"Scan this UPI code to pay." in body
    assert b"Picture:" not in body  # the path stays on the computer


def test_in_a_real_browser_one_element_is_pictured_by_its_ref(tmp_path):
    """The payment QR code alone, by the ref the page read gave it, not the whole page."""

    from tests.test_multi_agent import SITE_RULE, with_page

    page_html = """<html><body style="margin:0"><h1>Pay with UPI</h1>
      <img id="qr" alt="UPI QR code" width="120" height="120"
        src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='120' height='120'%3E%3Crect width='120' height='120' fill='black'/%3E%3C/svg%3E">
      <p>Scan to pay Rs 500</p></body></html>"""

    async def work(desktop, page):
        desktop.projects.default_root = tmp_path / "work"
        shot = await desktop.browser(
            "browser.screenshot", {"of": "QR code", "name": "upi-qr"}, SITE_RULE, "t"
        )
        assert shot["found_by"] == "its own label"
        path = Path(shot["screenshot"])
        assert path.is_file() and path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
        whole = await desktop.browser("browser.screenshot", {"whole": True}, SITE_RULE, "t")
        assert Path(whole["screenshot"]).stat().st_size > 0
        assert path.stat().st_size < Path(whole["screenshot"]).stat().st_size  # just the code

    with_page(page_html, work)
