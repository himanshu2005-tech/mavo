"""A model's LaTeX in a JSON reply keeps its backslashes: "\textbf" is not a tab and "extbf"."""

import json

from mavo.crew_workers import latex_kept, parse_checkpoint

B = "\\"


def test_single_backslash_latex_survives_json():
    raw = json.dumps({"x": 0}).replace(
        '"x": 0',
        f'"summary": "{B}textbf{{Hi}} {B}begin{{itemize}} {B}item a '
        f'{B}end{{itemize}} {B}frac{{1}}{{2}}"',
    )
    assert json.loads(latex_kept(raw))["summary"] == (
        f"{B}textbf{{Hi}} {B}begin{{itemize}} {B}item a {B}end{{itemize}} {B}frac{{1}}{{2}}"
    )


def test_properly_escaped_json_and_ordinary_escapes_are_untouched():
    proper = json.dumps({"summary": f"{B}textbf{{Hi}}\nline two\tcol"})
    assert latex_kept(proper) == proper
    assert json.loads(latex_kept(proper))["summary"] == f"{B}textbf{{Hi}}\nline two\tcol"


def test_a_reply_with_latex_parses_into_a_clean_summary():
    raw = '{"state": "wait_for_next_review", "summary": "' + B + 'textbf{Note:} all good"}'
    assert parse_checkpoint(raw).summary.startswith(B + "textbf{Note:}")


def test_any_latex_escape_in_a_reply_is_kept_not_a_broken_reply():
    """A day planner's reply failed twice as "json_invalid": a budget written as \$5."""
    for latex in ("$5", "&", "%", "_", "#", "(x^2" + B + ")", "underline{Key}"):
        raw = '{"state": "wait_for_next_review", "summary": "a ' + B + latex + ' b"}'
        assert parse_checkpoint(raw).summary == "a " + B + latex + " b"


def test_real_json_escapes_still_mean_what_they_say():
    raw = json.dumps({"state": "wait_for_next_review", "summary": 'line\none "quoted" café\ttab'})
    assert parse_checkpoint(raw).summary == 'line\none "quoted" café\ttab'


def test_a_long_or_empty_notification_id_never_fails_the_work():
    """A news brief's test failed: "invalid work checkpoint (notification_ids: value_error)"
    for one article link longer than 160 characters."""
    from mavo.crew_workers import WorkCheckpoint

    link = "https://www.nytimes.com/2026/11/18/technology/ai.html?" + "utm_source=feed&" * 12
    done = WorkCheckpoint.model_validate(
        {"state": "wait_for_next_review", "summary": "Brief", "notification_ids": [link, "", link]}
    )
    assert len(done.notification_ids) == 1
    assert done.notification_ids[0].startswith("id:") and len(done.notification_ids[0]) <= 160
    again = WorkCheckpoint.model_validate(
        {"state": "wait_for_next_review", "summary": "Brief", "notification_ids": [link]}
    )
    assert again.notification_ids == done.notification_ids  # the same story is still "told"


def test_slips_of_form_are_tidied_not_a_failed_answer():
    from mavo.crew_workers import WorkCheckpoint

    done = WorkCheckpoint.model_validate(
        {
            "state": "wait_for_next_review",
            "summary": "x" * 12500,
            "notification": "Brief ready. " * 120,
            "choices": ["a", "", "b", "c", "d", "e", "f", "g"],
            "strategy": {
                "reason": "Plan",
                "steps": [
                    {"id": "Step-1", "title": "Read feeds", "tool": "observe"},
                    {
                        "id": "Step-1",
                        "title": "Write",
                        "tool": "report",
                        "depends_on": ["Step-1", "ghost"],
                    },
                ],
            },
        }
    )
    assert len(done.summary) <= 12000 and len(done.notification) <= 1000
    assert done.choices == ["a", "b", "c", "d", "e", "f"]
    ids = [s.id for s in done.strategy.steps]
    assert ids[0] == "step_1" and len(set(ids)) == 2
    assert done.strategy.steps[1].depends_on in ([], ["step_1"])
    # What decides what happens is still checked strictly.
    import pytest

    with pytest.raises(ValueError):
        WorkCheckpoint.model_validate({"state": "nonsense-state-xyz", "summary": "s"})


def test_layout_commands_never_reach_telegram_or_a_summary_by_name():
    """A news brief reached the person with "\hfill" between each headline and its source."""
    from mavo.reminders import plain_line
    from mavo.telegram import plain

    b = chr(92)
    brief = (
        f"Kerala team patents a material {b}hfill The Hindu\n"
        f"{b}noindent Java flaw {b}hfill BBC {b}textsc{{Note}} {b}quad end"
    )
    for shown in (plain(brief), plain_line(brief, 400)):
        assert b not in shown
        assert "material — The Hindu" in shown and "Java flaw — BBC" in shown
        assert "Note" in shown
    assert f"${b}alpha$" in plain(f"growth ${b}alpha$ {b}hfill x")  # math left as written


def test_a_sentence_wrapped_as_math_reaches_telegram_and_alerts_as_words():
    """A planner sent its whole update as $\text{...}$; Telegram and the desktop showed it raw."""
    from mavo.report_style import without_layout, words_not_math

    wrapped = r"$\text{I'll confirm Friday, 4:45 PM IST and reply to Rahul.}$"
    assert words_not_math(wrapped) == "I'll confirm Friday, 4:45 PM IST and reply to Rahul."
    assert without_layout(wrapped) == "I'll confirm Friday, 4:45 PM IST and reply to Rahul."
    assert words_not_math(r"Area $x^2 + y^2$") == r"Area $x^2 + y^2$"  # real math stays


def test_breaks_and_quotes_a_model_escaped_twice_keep_their_words():
    """ "\n\nYugaYatra Retail ..." showed as "Retail ...": the report read "\nYugaYatra" as a
    command and dropped it. Escaped breaks and quotes are put back; LaTeX's \newline stays."""
    from mavo.report_style import unescaped, without_layout

    garbled = r"Hold off.\n\nYugaYatra Retail: shortlisted. It says \"Friday\".\n\nNothing else."
    assert unescaped(garbled) == (
        'Hold off.\n\nYugaYatra Retail: shortlisted. It says "Friday".\n\nNothing else.'
    )
    assert "YugaYatra Retail" in without_layout(unescaped(garbled))
    assert unescaped(r"one \newline two") == r"one \newline two"


def test_a_list_line_keeps_an_action_name_whole_and_prefers_the_answer():
    from mavo.reminders import plain_line

    log = (
        'windows.clean_temp {"older_than_days": 1}\n→ deleted 27 files\n'
        'device.storage {"drive": "C:"}\n→ 18 GB free'
    )
    assert plain_line(log) == "Delete old temp files · deleted 27 files"  # in words, never the tag
    answered = 'gmail.search {"q": "x"}\n→ 3 emails\nfinish\n**Two** emails need you.'
    assert plain_line(answered) == "Two emails need you."
