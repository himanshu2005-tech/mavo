"""Plans whose JSON has a typing slip are mended, not refused (coordinator_contract.mend_json)."""

import json

import pytest

from mavo.coordinator_contract import mend_json


@pytest.mark.parametrize(
    "raw,expected",
    [
        ('{"reply": "ok", "message": "Say "hi" now", "n": 1}', {"reply": "ok", "message": 'Say "hi" now', "n": 1}),
        ('{"a": 1 "b": 2}', {"a": 1, "b": 2}),
        ('{"a": [1, 2,], "b": {"c": 3,}}', {"a": [1, 2], "b": {"c": 3}}),
        ('{"a": "line one\nline two"}', {"a": "line one\nline two"}),
        ('{"a": 1} and some words after', {"a": 1}),
        ('```json\n{"a": 1}\n```', None),
    ],
)
def test_common_slips_are_mended(raw, expected):
    if expected is None:
        from mavo.coordinator_contract import _decision_object

        assert _decision_object(raw) == {"a": 1}
    else:
        assert mend_json(raw) == expected


def test_a_cut_off_plan_is_still_refused():
    with pytest.raises(json.JSONDecodeError):
        mend_json('{"reply": "I set up", "crew_proposal": {"name": ')


def test_a_sentence_before_the_plan_is_read_past():
    """Claude often says what it will do, then gives the JSON: the first, right answer was
    refused and a retry drifted from what the person had accepted."""
    from mavo.coordinator_contract import _decision_object

    assert _decision_object('I\'ll watch it.\n\n```json\n{"reply": "ok"}\n```') == {"reply": "ok"}
    assert _decision_object('Here it is: {"reply": "hi"} done') == {"reply": "hi"}
    with pytest.raises(json.JSONDecodeError):
        _decision_object("Just words, no plan.")
