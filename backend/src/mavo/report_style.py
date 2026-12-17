"""How every agent writes what the person reads: Markdown, which the app draws as a styled report
(src/lib/reportFormat.ts and Report.tsx). LaTeX a model writes anyway is turned into Markdown
here and in the app, so the person never reads a command."""

import re

# Markdown: models write it reliably, and the app draws it. The small LaTeX this used to ask for
# came back broken ("\\\\[0.5em] \\textbf{...} \\-") and showed as raw code, in the app and in a
# WhatsApp message. Any LaTeX a model still writes is turned into Markdown (to_markdown).
REPORT_STYLE = (
    "Write it in plain Markdown, never LaTeX: the answer first, on its own line, its key value "
    "in **bold** (for example 'Credits left: **$0.50**'). Then only what is worth knowing: "
    "## for a heading, - for points (1. when order matters), a Markdown table (| a | b |) for "
    "several items with the same details, [words](url) for a link, **bold** sparingly. No "
    "LaTeX commands, no HTML. Leave out how you found it, that a page loaded, that nothing "
    "needs doing, and when the next check is: Mavo shows those."
)
LATEX_STYLE = REPORT_STYLE  # the older name, still imported in places


WORD = r"\\(?:text|textrm|textnormal|mathrm|textbf|textit|mbox)\{([^{}$]*)\}"
ONLY_WORDS = re.compile(r"\$\s*((?:" + WORD + r"\s*)+)\$")


# A line break or quote a model escaped twice ("\n\nYugaYatra", "\"Friday\""): the report
# read "\nYugaYatra" as a command and dropped the words. LaTeX's own \n... commands stay.
ESCAPED_BREAK = re.compile(r"\\n(?!ewline|oindent|ewpage|obreak|eq\b|abla|ot\b)")


def unescaped(text: str) -> str:
    """Line breaks and quotes a model wrote as escapes put back as themselves."""
    return ESCAPED_BREAK.sub("\n", (text or "").replace('\\"', '"'))


def words_not_math(text: str) -> str:
    """Math that holds only words ("$\\text{I'll confirm Friday}$") is a sentence a model
    wrapped by mistake: it becomes those words. Real math ($x^2$) is left alone. A planner
    once sent a whole update as $\\text{...}$, shown raw on Telegram and the desktop."""
    text = unescaped(text)
    return ONLY_WORDS.sub(lambda m: " ".join(re.findall(WORD, m.group(1))).strip(), text)


def without_layout(text: str) -> str:
    """Plain text for where no report is drawn (Telegram, a one-line summary): LaTeX layout
    becomes a separator, a break or nothing ("Title \\hfill The Hindu" -> "Title, The Hindu"
    with a dash), and any command still left keeps its words, never its name. The same rules as
    the app's report (src/lib/reportFormat.ts). Math between $...$ is left as written."""
    import re

    dash = " \u2014 "
    parts = re.split(r"(\$[^$\n]+\$)", words_not_math(restored(text or "")))
    for n in range(0, len(parts), 2):  # outside math only
        s = parts[n]
        s = re.sub(r"[ \t]*\\\\(?:\[[^\]\n]*\])?[ \t]*", "\n", s)  # \\ and \\[0.5em]: a break
        s = re.sub(r"\\-", "-", s)  # a soft hyphen
        s = re.sub(r"[ \t]*\\hfill\b[ \t]*(?=\S)", dash, s)
        s = re.sub(r"[ \t]*\\hfill\b", "", s)
        s = re.sub(r"\\(?:hspace|vspace)\*?\{[^}\n]*\}", " ", s)
        s = re.sub(r"\\(?:newline|linebreak|newpage|clearpage|pagebreak)\b", "\n", s)
        s = re.sub(
            r"\\(?:noindent|centering|raggedright|raggedleft|medskip|smallskip|bigskip|indent"
            r"|normalsize|small|footnotesize|large|Large)\b[ \t]?",
            "",
            s,
        )
        s = re.sub(r"\\(?:quad|qquad|enspace)\b|\\[,;:!](?![a-zA-Z])", " ", s)
        s = re.sub(r"(?<!\\)\\(?:begin|end)\{[^}\n]*\}(?:\{[^}\n]*\})?", "\n", s)
        before = None
        while before != s:
            before = s
            s = re.sub(r"(?<!\\)\\[a-zA-Z]+\*?(?:\[[^\]\n]*\])?\{([^{}\n]*)\}", r"\1", s)
        parts[n] = re.sub(r"(?<!\\)\\[a-zA-Z]+\*?(?![a-zA-Z])[ \t]?", "", s)
    return "".join(parts)


def _group(text: str, start: int):
    """The {...} that opens at start (nested braces kept), and where it ends."""
    if start >= len(text) or text[start] != "{":
        return None
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "\\":
            continue
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1 : i], i + 1
    return None


def _inline(text: str) -> str:
    out, i = [], 0
    command = re.compile(r"\\(section|subsection|subsubsection|paragraph|textbf|textit|emph"
                         r"|texttt|underline|href|url)\*?")
    while i < len(text):
        found = command.match(text, i)
        first = _group(text, found.end()) if found else None
        if found and first:
            name, (value, end) = found.group(1), first
            if name == "href":
                second = _group(text, end)
                if second:
                    out.append(f"[{_inline(second[0])}]({value})")
                    i = second[1]
                    continue
            inner = _inline(value)
            out.append(
                f"**{inner}**" if name == "textbf"
                else f"*{inner}*" if name in {"textit", "emph", "underline"}
                else f"`{inner}`" if name == "texttt"
                else f"[{inner}]({inner})" if name == "url"
                else "\n\n" + "#" * {"section": 2, "subsection": 3}.get(name, 4) + f" {inner}\n\n"
            )
            i = end
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _table(body: str) -> str:
    rows = [r.strip() for r in re.split(r"\\\\(?:\[[^\]]*\])?", body) if r.strip()]
    rows = [re.sub(r"\\(?:hline|toprule|midrule|bottomrule)\b", "", r).strip() for r in rows]
    cells = [[_inline(c.strip()) for c in re.split(r"(?<!\\)&", r)] for r in rows if r]
    if not cells:
        return ""
    width = max(len(c) for c in cells)
    cells = [c + [""] * (width - len(c)) for c in cells]
    lines = ["| " + " | ".join(cells[0]) + " |", "|" + " --- |" * width]
    lines += ["| " + " | ".join(c) + " |" for c in cells[1:]]
    return "\n\n" + "\n".join(lines) + "\n\n"


LATEX_MARK = re.compile(
    r"\\(?:textbf|textit|emph|section|subsection|href|begin|end|item|hfill|noindent|newline)\b"
    r"|\\\\\[\s*[\d.]+\s*(?:em|ex|pt)\s*\]|(?<!\\)\\-"
)


def restored(text: str) -> str:
    """A command whose backslash JSON read as an escape, given back: "\\x08egin{" (backspace)
    is \\begin{, a tab before "extbf{" is \\textbf{, a form feed before "rac{" is \\frac{. The
    same repair as the app's (src/lib/reportFormat.ts)."""
    import re

    text = re.sub(r"\t(?=ext(?:bf|it|tt|sc)?\{)", r"\\t", text)
    text = re.sub(r"\x08(?=egin\{)", r"\\b", text)
    return re.sub(r"\f(?=rac\{)", r"\\f", text)


def to_markdown(text: str) -> str:
    """Any LaTeX in what a model wrote, as Markdown: headings, bold, links, lists and tables
    kept, every other command reduced to its words. Text with no LaTeX comes back as it was.
    Math between $...$ is left for the app to draw."""
    text = restored(text or "")
    if not text or not (LATEX_MARK.search(text) or ONLY_WORDS.search(text)):
        return text  # nothing to change: exactly as written
    text = words_not_math(text)
    if not LATEX_MARK.search(text):
        return text
    text = re.sub(r"\\(?:documentclass|usepackage)(?:\[[^\]]*\])?\{[^}]*\}", "", text)
    text = re.sub(r"\\(?:begin|end)\{document\}", "\n", text)
    text = re.sub(
        r"\\begin\{tabular\}(?:\{[^}]*\})?(.*?)\\end\{tabular\}",
        lambda m: _table(m.group(1)), text, flags=re.S,
    )
    lists: list[list] = []

    def listing(m):
        kind, item = m.group(2), m.group(0).strip().startswith("\\item")
        if item:
            top = lists[-1] if lists else None
            if top and top[0]:
                top[1] += 1
                return f"\n{top[1]}. "
            return "\n- "
        if m.group(1) == "begin":
            lists.append([kind == "enumerate", 0])
        elif lists:
            lists.pop()
        return "\n"

    text = re.sub(r"[ \t]*\\(begin|end)\{(itemize|enumerate)\}|[ \t]*\\item\b", listing, text)
    text = re.sub(r"\\\\(?:\[[^\]\n]*\])?[ \t]*", "\n", text)  # line breaks, spaced or not
    text = re.sub(r"(?<!\\)\\-", "-", text)
    text = _inline(text)
    text = re.sub(r"\\([&%$#_{}])", r"\1", text)
    text = without_layout(text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def for_message(text: str, app: str = "") -> str:
    """What goes out to another app (a WhatsApp message, an email): no LaTeX, and Markdown
    only where that app reads it. WhatsApp bolds with one *, an email shows the words."""
    text = to_markdown(text)
    if app == "whatsapp":
        return re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)
    if app == "gmail":
        return re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    return text
