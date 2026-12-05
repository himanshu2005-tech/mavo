from mavo.agent_life import routine_titles

STEWARD = {"key": "outcome", "name": "Outcome Steward", "role": "Evidence and quality review"}
GENERIC = {"steps": [{"title": "Look at what it was given"}, {"title": "Write it up"}]}


def test_the_same_routine_kept_by_two_helpers_shows_once():
    plan = {
        "routines": {"reader": GENERIC, "outcome": GENERIC},
        "composition": {"agents": [{"key": "reader", "name": "Credit Watch", "role": "Reader"}, STEWARD]},
    }
    assert routine_titles(plan) == ["Look at what it was given", "Write it up"]


def test_the_outcome_stewards_review_is_left_out_of_a_real_routine():
    scout = {"steps": [{"title": "Open the posting"}, {"title": "Report qualifiers"}]}
    plan = {
        "routines": {"outcome": GENERIC, "scout": scout},
        "composition": {"agents": [{"key": "scout", "name": "Scout", "role": "Scout"}, STEWARD]},
    }
    assert routine_titles(plan) == ["Open the posting", "Report qualifiers"]
    only = {"routines": {"outcome": GENERIC}, "composition": {"agents": [STEWARD]}}
    assert routine_titles(only) == ["Look at what it was given", "Write it up"]
