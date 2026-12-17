from mavo.pipelines import REVIEWER_RULES


def test_the_reviewer_accepts_mavos_markdown_and_asks_only_for_what_the_job_needs():
    # A Placement Scout review sent a finished report back for "plain-text formatting", per-page
    # coverage notes, a comparison with the last run and the Applied Jobs view: about five
    # extra model calls for nothing the job asked for.
    assert "never ask for plain text instead" in REVIEWER_RULES
    assert "LaTeX" not in REVIEWER_RULES
    assert "a comparison with an earlier run" in REVIEWER_RULES
    assert "unless the job itself asks for it" in REVIEWER_RULES


def test_the_reviewer_asks_for_a_write_up_from_what_was_read_not_a_second_reading():
    # Run 4: "re-read the same pagination (pages 1-7)" and "every one of the 134 rows needs a
    # line", when the job asks for the pending jobs and all seven pages had been read.
    assert "never ask for them to be read again" in REVIEWER_RULES
    assert "not every row that was read" in REVIEWER_RULES
