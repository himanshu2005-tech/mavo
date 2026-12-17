"""No LaTeX reaches the person: reports, messages and stored results become Markdown."""

from mavo.report_style import for_message, to_markdown, without_layout

SCREENSHOT = (
    r"Here are your recent emails:\\[0.5em] \textbf{1. AIRouter Team} \- Your credits are low."
    r"\\[0.5em] \textbf{2. NxtWave} \- Lokal job closes on 11 Dec."
)


def test_the_screenshot_has_no_latex_left():
    text = to_markdown(SCREENSHOT)
    assert "\\" not in text
    assert "**1. AIRouter Team** - Your credits are low." in text
    assert "**2. NxtWave**" in text


def test_plain_text_is_left_exactly_as_it_was():
    for text in ["Booked it.", "A path C:/Users/me", "Price: 5 * 3 = 15", "Line one\nLine two"]:
        assert to_markdown(text) == text


def test_lists_tables_and_links_become_markdown():
    text = to_markdown(
        r"\section{Jobs}\begin{itemize}\item \emph{One} \item \href{https://x.com}{Two}"
        r"\end{itemize}\begin{tabular}{ll}Role & Link \\ Dev & here \\\end{tabular}"
    )
    assert "\\" not in text
    assert "## Jobs" in text and "*One*" in text and "[Two](https://x.com)" in text
    assert "| Role | Link |" in text


def test_messages_use_each_apps_own_marks():
    assert for_message(r"\textbf{Hi} there", "whatsapp") == "*Hi* there"
    assert "**" not in for_message(r"\textbf{Hi} there", "gmail")


def test_plain_lines_have_no_breaks_or_soft_hyphens():
    assert "\\" not in without_layout(SCREENSHOT)


def test_a_command_json_broke_is_repaired_first():
    # JSON read "\b" of \begin as a backspace and "\t" of \textbf as a tab.
    text = "Sent.\n\n\x08egin{itemize} \\item One \\end{itemize} and \textbf{two}"
    for cleaned in (to_markdown(text), without_layout(text)):
        assert "\x08" not in cleaned and "egin{" not in cleaned and "\t" not in cleaned
    assert "**two**" in to_markdown(text)


def test_a_step_log_reads_in_words_where_there_is_no_step_view():
    from mavo.reminders import log_in_words

    log = (
        'windows.clean_temp {"older_than_days": 1, "empty_recycle_bin": false}\n'
        "→ deleted 756 files · freed 0.03 GB\n"
        'device.storage {"drive": "C:"}\n'
        "→ 10.28 GB free of 230.9 GB · 96% used\n"
        "finish\n"
        "Freed a little space."
    )
    said = log_in_words(log)
    assert said == (
        "• Delete old temp files — deleted 756 files · freed 0.03 GB\n"
        "• Check disk space — 10.28 GB free of 230.9 GB · 96% used\n"
        "Freed a little space."
    )
    assert "{" not in said and "windows." not in said
    assert log_in_words("Just a sentence.") is None
