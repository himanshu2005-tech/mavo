"""Manual bounded live diagnostic. No models, applications, CAPTCHA solving or PNR submits.

Run from backend: python -m tests.browser_agent.live_read_diagnostic
Uses an isolated copy of Mavo's automation profile; never opens the live profile for writing.
"""

import argparse
import asyncio
import json
import shutil
import tempfile
from pathlib import Path

from mavo.config import Settings
from mavo.desktop_actions import DesktopActions


async def inspect(root, domain, url, *, pnr=False, numbered=False):
    desktop = DesktopActions(root)
    desktop.guard = lambda: True
    rule = {"enabled": True, "mode": "restricted", "domains": [domain], "revision": "diagnostic"}

    async def action(operation, **arguments):
        return await desktop.browser(operation, arguments, rule, "read-diagnostic", limit=45)

    report = {"requested_url": url, "model_calls": 0, "submitted": False}
    try:
        report["open"] = await action("browser.open", url=url)
        read = await action("browser.read")
        report.update(
            url=read.get("url"),
            title=read.get("title"),
            returned_keys=sorted(read),
            text_preview=read.get("text", "")[:600],
            tables=[
                {
                    **{k: t.get(k) for k in ("ref", "headers", "coverage")},
                    "row_count": len(t.get("rows", [])),
                    "sample_rows": t.get("rows", [])[:2],
                }
                for t in read.get("tables", [])
            ],
            controls=[
                {k: e.get(k) for k in ("ref", "role", "name", "disabled")}
                for e in read.get("elements", [])[:35]
            ],
            coverage=read.get("coverage"),
            dialogs=read.get("dialogs"),
        )
        if numbered:
            result = await action("browser.navigate", goal="Jobs page 2")
            after = await action("browser.read")
            report["numbered_navigation"] = {
                "navigation": result.get("navigation"),
                "before_url": read.get("url"),
                "after_url": after.get("url"),
                "content_changed": read.get("content_hash") != after.get("content_hash"),
                "after_tables": [
                    {"headers": t.get("headers"), "rows": t.get("rows", [])[:1]}
                    for t in after.get("tables", [])
                ],
            }
        elif pnr:
            candidates = [
                e
                for e in read.get("elements", [])
                if "pnr" in str(e.get("name", "")).lower()
                and e.get("role") in {"textbox", "spinbutton"}
            ]
            report["pnr_input_candidates"] = candidates
            if len(candidates) == 1:
                report["fill"] = await action(
                    "browser.fill", ref=candidates[0]["ref"], text="0000000000"
                )
                after = await action("browser.read")
                filled = [
                    e.get("value")
                    for e in after.get("elements", [])
                    if e.get("role") == "textbox" and "pnr" in e.get("name", "").lower()
                ]
                report["typing_verified"] = filled == ["0000000000"]
                clear = [
                    e
                    for e in after.get("elements", [])
                    if e.get("role") == "button" and e.get("name") == "Clear"
                ]
                if len(clear) == 1:
                    await action("browser.click", ref=clear[0]["ref"])
                    cleared = await action("browser.read")
                    report["clear_verified"] = [
                        e.get("value")
                        for e in cleared.get("elements", [])
                        if e.get("role") == "textbox" and "pnr" in e.get("name", "").lower()
                    ] == [""]
            else:
                report["fill_blocker"] = "No uniquely identified PNR input; no typing or submit."
        else:
            pages, count, open_rows, fingerprints = 0, 0, [], set()
            while pages < 10:
                fingerprint = read.get("content_hash")
                if fingerprint in fingerprints:
                    report["paging_blocker"] = "The next-page action did not change the snapshot."
                    break
                fingerprints.add(fingerprint)
                pages += 1
                for table in read.get("tables", []):
                    headers = table.get("headers", [])
                    if "Status" not in headers:
                        continue
                    index = headers.index("Status")
                    rows = table.get("rows", [])
                    count += len(rows)
                    open_rows.extend(
                        row
                        for row in rows
                        if len(row) > index
                        and row[index].strip().lower() == "open for applications"
                    )
                next_buttons = [
                    e
                    for e in read.get("elements", [])
                    if e.get("role") == "button" and e.get("name", "").lower() == "next page"
                ]
                if len(next_buttons) != 1 or next_buttons[0].get("disabled"):
                    report["end_of_pages"] = bool(next_buttons and next_buttons[0].get("disabled"))
                    break
                await action("browser.click", ref=next_buttons[0]["ref"])
                read = await action("browser.read")
            report.update(pages_read=pages, rows_read=count, open_rows=open_rows)
    except Exception as exc:
        report["error"] = {"type": type(exc).__name__, "message": str(exc)[:700]}
    finally:
        await desktop.close()
    print(json.dumps(report, ensure_ascii=True, default=str), flush=True)


async def main(numbered=False):
    settings = Settings()
    source = (settings.automation_dir or settings.data_dir / "automation") / "browser"
    workspace = Path(__file__).resolve().parents[3]
    temp_base = workspace / ".test-tmp"
    temp_base.mkdir(exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="live-read-diagnostic-", dir=temp_base)).resolve()
    try:
        if source.is_dir():
            shutil.copytree(
                source,
                root / "portal" / "browser",
                ignore=shutil.ignore_patterns(
                    "Singleton*",
                    "lockfile",
                    "LOCK",
                    "Cache",
                    "Code Cache",
                    "GPUCache",
                    "Crashpad",
                    "component_crx_cache",
                ),
            )
        await inspect(
            root / "portal",
            "placements.haveloc.com",
            "https://placements.haveloc.com/jobs",
            numbered=numbered,
        )
        if not numbered:
            await inspect(
                root / "pnr",
                "www.indianrail.gov.in",
                "https://www.indianrail.gov.in/enquiry/PNR/PnrEnquiry.html?locale=en",
                pnr=True,
            )
    finally:
        # Only the exact random diagnostic directory, never the user's source profile.
        if root.parent == temp_base.resolve() and root.name.startswith("live-read-diagnostic-"):
            shutil.rmtree(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--numbered", action="store_true", help="Only check numbered portal pagination"
    )
    asyncio.run(main(numbered=parser.parse_args().numbered))
