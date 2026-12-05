"""A reviewer's correction is checked against the pages read for the whole step, and a report
only partly checked still hands on the rows that were read."""

from datetime import timedelta
from types import SimpleNamespace

from mavo.database import utcnow
from mavo.tasks import checked_since, partial_result


def test_a_correction_is_checked_against_the_pages_read_since_the_step_began():
    began = utcnow() - timedelta(minutes=7)
    now = utcnow()
    run = SimpleNamespace(steps=[{"id": "scout", "started_at": began.isoformat()}])
    assert checked_since(run, "scout", {"review_notes": "Write it from the rows."}, now) == began
    # A first attempt, or a step that has not recorded its start, is checked from now.
    assert checked_since(run, "scout", {}, now) == now
    assert (
        checked_since(SimpleNamespace(steps=[{"id": "scout"}]), "scout", {"review_notes": "x"}, now)
        == now
    )
    assert checked_since(None, "scout", {"review_notes": "x"}, now) == now


def test_a_partly_checked_report_hands_on_the_rows_read_as_well_as_its_quotes():
    evidence = [
        {"quote": "HyperVerge | In Progress", "url": "https://portal.example.com/jobs?page=4"}
    ]
    rows = "https://portal.example.com/jobs?page=1\nColumns: Company | Status\n- EPAM | In Progress"
    result = partial_result(evidence, rows)
    assert result.startswith("Partial source results")
    assert "HyperVerge | In Progress · [Source](https://portal.example.com/jobs?page=4)" in result
    assert "ROWS READ" in result and "- EPAM | In Progress" in result
    assert "ROWS READ" not in partial_result(evidence, "")
