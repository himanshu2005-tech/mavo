"""A question comes with answers to tap: typing an answer is the hard part for most people."""

from mavo.crew_planner import tap_choices
from mavo.schemas import CoordinatorDecision


def test_the_first_questions_answers_are_kept_short_as_buttons():
    asked = CoordinatorDecision(
        reply="Sure.",
        questions=["When a job email comes, what should I do?"],
        question_choices=["Just tell me", "  ", "Tell me and add a to-do", "x" * 90],
    )
    assert tap_choices(asked) == ["Just tell me", "Tell me and add a to-do", "x" * 60]
    assert tap_choices(CoordinatorDecision(reply="Done.", question_choices=["Yes"])) == []
