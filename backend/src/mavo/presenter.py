"""The Presenter: one agent that writes what the person reads, from what their agents found.

The agents that do the work write for each other: rows read off a page, notes for a reviewer,
"Done:" lines. Shown as they were, a placement portal's jobs arrived as a wall of raw rows. The
Presenter turns that into a short, professional report in Markdown (a headline, a
table, a few sections, links), which the app and the desktop alert draw as a styled report.

It is one model call, only when the result needs it (long or unstructured, or a raw fallback),
never for a short line like "Nothing new.". It may only rearrange, group and leave out: what
it writes is checked against what it was given (every link and every figure must be there, and
every "Not done" and "Waiting for your OK" kept), and when it fails the check, or the call
fails, the original is shown instead. It never blocks a run."""

from __future__ import annotations

import asyncio
import logging
import re

logger = logging.getLogger("mavo.presenter")

PRESENTER = r"""You are the PRESENTER in Mavo, the person's assistant. Their agents finished a job
and wrote down what they found for each other. You write what the person reads: a short, neat,
professional report, like a good analyst's note. You add nothing: every fact comes from below.

THE JOB: {job}

Write it in Markdown (never LaTeX), which Mavo draws as a styled report:
- First line: the answer in one sentence, its key figure in **bold** (for example
  "**6 open roles** on your placement portal close in the next 3 days.").
- ## for at most three short headings.
- A Markdown table for several items with the same details: | Header | Header | ... |, one row
  per item. Short cells; at most 12 rows; most important first (for openings: open ones first,
  soonest deadline first).
- - for a few points; [short words](url) for a link.
- **bold** for what matters most, sparingly.

Rules:
- Keep every name, number, amount, date and status exactly as written below. Never invent a
  link, a figure or a detail; leave out what is not there rather than guess.
- You may leave out items that clearly do not matter for the job (for openings: ones closed for
  applications), and say how many you left out in one line.
- Only when what they found has lines starting "Done", "Not done" or "Waiting for your OK":
  keep each of them, in a short list under ## What happened. Otherwise write no such
  section and no "Done" lines of your own: reading and reporting are not actions.
- Keep cells short: a company's name once, the role in a few words.
- Leave out the workers' notes to each other ("ROWS READ", "THE AGENT SAID", "could not be
  checked", "EVIDENCE", "VERDICT", how pages were read), and never name a section after them.
- When the agent's own answer (after "THE AGENT SAID") already answers the job, give that
  answer, in a line or two, and leave the rows out: a balance check is the balance, not the
  page's purchase history. Use the rows only when the job is to list such things.
- No emoji, no exclamation marks, no closing pleasantries. Reply with the report only."""

URL = re.compile(r"https?://[^\s)}\]>\"']+")
FIGURE = re.compile(r"\d[\d,.]*\d|\d")
RAW = ("ROWS READ", "FOUND ", "Partial source results", "UNCHECKED LEADS", "THE AGENT SAID")
STRUCTURED = re.compile(
    r"\\(?:section|begin\{(?:tabular|itemize|enumerate)\})|^#{1,3} |^\|.*\|\s*$", re.M
)


def needs_presenting(text: str) -> bool:
    """Only what would read badly as it is: a raw fallback, or a long, unstructured result."""
    text = (text or "").strip()
    if not text or len(text) < 280:
        return False
    if text.startswith(RAW):
        return True
    lines = [x for x in text.splitlines() if x.strip()]
    rows = sum(1 for x in lines if x.lstrip().startswith(("-", "•", "*")) or x.count("|") >= 3)
    return not STRUCTURED.search(text) and (len(text) > 900 or rows >= 5)


def _clean_url(url: str) -> str:
    return url.rstrip(".,;:").split("#", 1)[0]


def faithful(original: str, written: str) -> bool:
    """The Presenter only rearranged: no link and no figure that was not in what it was given,
    and every action outcome kept. Small counts it worked out ("6 open roles") are allowed."""
    if not written or len(written.strip()) < 30:
        return False
    given_urls = {_clean_url(u) for u in URL.findall(original)}
    if any(_clean_url(u) not in given_urls for u in URL.findall(written)):
        return False
    source = original.replace(",", "")
    for figure in FIGURE.findall(URL.sub(" ", written)):
        plain_figure = figure.replace(",", "")
        if plain_figure.isdigit() and int(plain_figure) <= 60:
            continue  # a count, a day of the month: checked by the words around it
        if plain_figure not in source:
            return False
    for kept in ("not done", "waiting for your ok"):
        if kept in original.casefold() and kept not in written.casefold():
            return False
    return True


async def present(chat, route, job: str, text: str, timeout: float = 90) -> str:
    """The report as the person reads it, or the original when it needs no presenting or the
    Presenter's version does not hold up."""
    if not needs_presenting(text):
        return text
    try:
        written = await asyncio.wait_for(
            chat(
                route.provider,
                route.model,
                [{"role": "user", "content": "WHAT THE AGENTS FOUND:\n" + text[:24000]}],
                PRESENTER.replace("{job}", " ".join(str(job or "").split())[:600] or "a job"),
                route.credential_id,
            ),
            timeout=timeout,
        )
    except Exception:  # noqa: BLE001 - presenting is a nicety: the original still goes out
        logger.warning("Presenter call failed; showing the agents' own result", exc_info=True)
        return text
    written = re.sub(r"<think>.*?</think>", "", str(written or ""), flags=re.S).strip()
    written = re.sub(r"^```(?:latex|tex|markdown|md)?\s*|\s*```$", "", written).strip()
    if faithful(text, written):
        return written
    logger.info("Presenter's report did not match its source; showing the original")
    return text
