"""find_documents: the person's documents found by words, for an agent that would otherwise
guess. The chat told the person twice that it "can't read PDF marksheets" while Mavo held their
text: an agent can now look before it says a file is missing or unreadable.

Two places, both already open to agents: the files the person saved in Mavo (Knowledge), by
name, by what the person said each one is, and by their text; and the workplace folder, by file
name and the text of plain text files. Each match is one line that says how to read it.
"""

from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import mavo.knowledge_files as knowledge_files
from mavo.knowledge_files import stems

FOUND = 10  # lines one search gives back
SCAN = 4000  # workplace files looked at, at most
TEXT_BYTES = 200_000  # a workplace text file larger than this is matched by its name only
NOISE = {"the", "and", "for", "file", "files", "document", "documents", "pdf", "docx", "txt", "my"}
# Short words that still say which one: "Semester IV" is not "Semester V".
ROMAN = {"ii", "iii", "iv", "vi", "vii", "viii", "ix", "xi", "xii"}


def _words(text: str) -> set[str]:
    """A text's words (Roman numerals too), and each pair of neighbours as one word:
    "marksheets" is a "Mark sheet"."""
    plain = re.findall(r"[a-z0-9]+", (text or "").casefold())
    pairs = " ".join(a + b for a, b in zip(plain, plain[1:], strict=False))
    return stems(text) | stems(pairs) | (set(plain) & ROMAN)


@dataclass
class Match:
    score: int
    head: str  # SAVED FILE "name" (what it is) / WORKPLACE FILE "path" (size, date)
    path: str  # what files.read takes
    text: str
    in_text: set[str]


def _snippet(text: str, word: str, room: int = 180) -> str:
    """The text around the first place the word starts a word."""
    found = re.search(r"\b" + re.escape(word), text, re.IGNORECASE)
    if not found:
        return ""
    start = max(0, found.start() - room // 3)
    piece = " ".join(text[start : start + room].split())
    return ("…" if start else "") + piece + "…"


def _saved(words: set[str], data_dir: Path) -> list[Match]:
    found = []
    for item in knowledge_files.listing(data_dir)[-60:]:
        about = str(item.get("about") or "")
        text = knowledge_files.text_of(data_dir, item)
        in_text = words & _words(text[:60000])
        # What the person said a file is counts most, then its name, then its text.
        score = 3 * len(words & _words(about)) + 2 * len(words & _words(item["name"]))
        score += len(in_text)
        if score:
            head = f'SAVED FILE "{item["name"]}"' + (f" ({about})" if about else "")
            found.append(Match(score, head, item["name"], text, in_text))
    return found


def _workplace(words: set[str], folder: Path) -> list[Match]:
    from mavo.local_files import SKIP_DIRS, TEXT_SUFFIXES

    found, seen = [], 0
    for here, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for name in names:
            seen += 1
            if seen > SCAN:
                return found
            path = Path(here) / name
            score = 2 * len(words & _words(path.relative_to(folder).as_posix()))
            text = ""
            if path.suffix.lower() in TEXT_SUFFIXES:
                try:
                    if path.stat().st_size <= TEXT_BYTES:
                        text = path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    text = ""
            in_text = words & _words(text)
            score += len(in_text)
            if not score:
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            changed = datetime.fromtimestamp(stat.st_mtime).strftime("%d %b %Y")
            head = f'WORKPLACE FILE "{path}" ({stat.st_size:,} bytes, changed {changed})'
            found.append(Match(score, head, str(path), text, in_text))
    return found


def find_documents(query: str, data_dir: Path | None, workplace: Path | None) -> str:
    """What the model is told: the best matches, one per line, or what to do when none."""
    words = _words(query) - NOISE
    if not words:
        return 'find_documents needs words to look for, such as {"query": "mark sheet"}.'
    found = _saved(words, data_dir) if data_dir else []
    if workplace and workplace.is_dir():
        found += _workplace(words, workplace)
    if not found:
        places = "the saved files" + (" and the workplace" if workplace else "")
        saved = knowledge_files.listing(data_dir)[-15:] if data_dir else []
        named = "; ".join(
            f'"{i["name"]}"' + (f" ({i['about']})" if i.get("about") else "") for i in saved
        )
        return (
            f"Nothing in {places} matches {query!r}. Try other words (what the file is about, "
            "or a word in its name)."
            + (f" The saved files are: {named}." if named else " The person has saved no files.")
        )
    # Far weaker matches only crowd the list: a paper that says "2025" is not a mark sheet.
    best = max(m.score for m in found)
    found = sorted((m for m in found if m.score * 3 >= best), key=lambda m: -m.score)[:FOUND]
    # Each snippet shows the matched word the fewest files share, so six mark sheets are told
    # apart by their semester, not all shown by the same heading.
    shared = Counter(w for m in found for w in m.in_text)
    lines = []
    for m in found:
        line = m.head
        if m.path.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
            line += ": a picture"
        elif not m.text.strip():
            line += ": no text (a picture or scan)" if m.head.startswith("SAVED") else ""
        elif m.in_text:
            # A joined pair ("ivsemester") is not written that way: the next word is tried.
            for word in sorted(m.in_text, key=lambda w: (shared[w], -len(w), w)):
                if snippet := _snippet(m.text, word):
                    line += f': "{snippet}"'
                    break
        if not m.path.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
            line += f'. Read it: files.read {{"path": "{m.path}"}}'
        lines.append(line)
    return "\n".join(lines)
