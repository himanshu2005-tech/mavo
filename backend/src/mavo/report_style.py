"""How every agent writes what the person reads: a small, fixed LaTeX that the app turns into a
styled report (src/lib/reportFormat.ts and Report.tsx draw each piece). Nothing outside this set:
a model that writes it wrong still shows as clean text, never as broken markup."""

import re

LATEX_STYLE = (
    "Write it in this small LaTeX, which Mavo turns into a styled report. The answer first, on "
    "its own line: when it is one value or status, as 'Label: \\textbf{value}' (for example "
    "'Credits left: \\textbf{\\$0.50}'). Then only what is worth knowing: \\section{...} for a "
    "heading; \\begin{itemize} \\item ... \\end{itemize} for points (\\begin{enumerate} when "
    "order matters); \\begin{tabular}{ll} a & b \\\\ ... \\end{tabular} for a table; \\textbf{} "
    "and \\emph{} for emphasis; \\href{url}{words} for a link; $...$ for maths. Write money as "
    "\\$5. No \\documentclass, packages or other commands. Leave out how you found it, that a "
    "page loaded, that nothing needs doing, and when the next check is: Mavo shows those."
)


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
    parts = re.split(r"(\$[^$\n]+\$)", words_not_math(text or ""))
    for n in range(0, len(parts), 2):  # outside math only
        s = parts[n]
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
