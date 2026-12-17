"""The page a browser shows when a sign-in comes back to Mavo (Notion, Slack, Google...).

Kept as plain as it gets: a black page, "Mavo Connected" in white in the middle, and what it
connected to underneath. It is served by Mavo's one-shot local listener, so it is
self-contained: no scripts, fonts or images from anywhere, only inline styles."""

from __future__ import annotations

from html import escape

# Served with every page, so the browser never loads anything else from it.
CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
    "base-uri 'none'; form-action 'none'"
)

_STYLE = (
    "html,body{height:100%;margin:0}"
    "body{display:grid;place-items:center;background:#000;color:#fff;text-align:center;"
    'font-family:"Segoe UI Variable Display","Segoe UI",system-ui,-apple-system,sans-serif;'
    "-webkit-font-smoothing:antialiased}"
    "h1{margin:0;font-size:40px;font-weight:650;letter-spacing:-.03em}"
    "p{margin:10px 0 0;font-size:16px;color:rgb(255 255 255/.6)}"
)


def sign_in_page(ok: bool, app: str | None = None, detail: str | None = None) -> str:
    """The whole HTML page: "Mavo Connected" and what to, or that it didn't connect and why."""
    if ok:
        title = "Mavo Connected"
        line = escape(app) if app else "You can close this tab."
    else:
        title = "Not connected"
        line = escape(detail) if detail else "Go back to Mavo and try again."
    return (
        "<!doctype html><html lang=en><head><meta charset=utf-8>"
        '<meta name=viewport content="width=device-width,initial-scale=1">'
        f"<meta name=referrer content=no-referrer><title>{title}</title>"
        f"<style>{_STYLE}</style></head><body><main>"
        f"<h1>{title}</h1><p>{line}</p>"
        "</main></body></html>"
    )
