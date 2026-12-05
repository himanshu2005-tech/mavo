"""A change waiting for the person's OK carries the answers its planner expects, as buttons."""

from mavo.three_stage import choices_of


def test_the_planners_answers_are_only_tidied_never_rewritten():
    given = {
        "choices": [
            {"say": "  Yes, book   Thu 10:00 ", "go": True},
            {"say": "Make it Friday instead", "go": "yes"},  # only true means go
            {"say": "Make it Friday instead", "go": False},  # said twice: shown once
            {"say": ""},
            "not a choice",
            {"say": "x" * 200, "go": False},
            {"say": "Fifth", "go": False},
        ]
    }
    assert choices_of(given) == [
        {"say": "Yes, book Thu 10:00", "go": True},
        {"say": "Make it Friday instead", "go": False},
        {"say": "x" * 80, "go": False},
        {"say": "Fifth", "go": False},
    ]
    assert choices_of({}) == []
