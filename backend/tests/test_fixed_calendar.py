from datetime import datetime

from mavo.workflow import find_slots

NOW = datetime.fromisoformat("2026-11-17T08:00:00+05:30")
START = "2026-11-25T05:25:00+05:30"
END = "2026-11-25T05:40:00+05:30"
PARAMS = {"timezone": "Asia/Kolkata"}


def test_fixed_departure_preserves_early_time_and_exact_duration():
    [row] = find_slots(
        [{"kind": "fixed_event", "offered": [{"start": START, "end": END}]}], [], PARAMS, NOW
    )
    assert row["chosen"] == {"start": START, "end": END}
    assert row["alternatives"] == []


def test_flexible_alternatives_stay_on_requested_day_not_today():
    [row] = find_slots([{"offered": [{"start": START, "end": END}]}], [], PARAMS, NOW)
    assert row["chosen"] is None
    assert all(s["start"].startswith("2026-11-25") for s in row["alternatives"])


def test_fixed_event_still_rejects_conflicts_and_never_moves_departure():
    busy = [{"start": {"dateTime": START}, "end": {"dateTime": END}, "summary": "Busy"}]
    [row] = find_slots(
        [{"kind": "fixed_event", "offered": [{"start": START, "end": END}]}], busy, PARAMS, NOW
    )
    assert row["chosen"] is None and row["alternatives"] == []
    assert "busy" in row["why"]


def test_fixed_event_rejects_past_and_invalid_duration():
    for start, end in [("2026-11-16T05:25:00+05:30", END), (END, START)]:
        [row] = find_slots(
            [{"kind": "fixed_event", "offered": [{"start": start, "end": end}]}], [], PARAMS, NOW
        )
        assert row["chosen"] is None and not row["alternatives"]


def test_fixed_event_with_local_times_uses_configured_zone_and_keeps_end():
    [row] = find_slots(
        [
            {
                "kind": "fixed_event",
                "offered": [{"start": "2026-11-25T05:25:00", "end": "2026-11-25T05:40:00"}],
            }
        ],
        [],
        PARAMS,
        NOW,
    )
    assert row["chosen"] == {"start": START, "end": END}


def test_fixed_departure_through_guarded_runtime(client, auth, monkeypatch):
    from tests.test_desk import Desk, at
    from tests.test_desk_cases import done, scripted

    desk = Desk(client, auth, monkeypatch, ["calendar.create"], sources=("calendar",))
    start, end = at(5, 25), at(5, 40)
    desk.run(
        scripted(
            {
                "tool": "find_free_times",
                "args": {"kind": "fixed_event", "offered": [{"start": start, "end": end}]},
            },
            {
                "tool": "calendar.create",
                "args": {"summary": "Train to Chennai", "start": start, "end": end},
            },
            done("Train departure added at its fixed time"),
        ),
        direct="Add my train departure at its exact time.",
        adaptive=True,
    )
    assert desk.made == [
        ("calendar.create", {"summary": "Train to Chennai", "start": start, "end": end})
    ]


def test_made_up_fixed_time_cannot_bypass_availability_check(client, auth, monkeypatch):
    from tests.test_desk import Desk, at
    from tests.test_desk_cases import scripted

    desk = Desk(client, auth, monkeypatch, ["calendar.create"], sources=("calendar",))
    desk.run(
        scripted(
            {
                "tool": "calendar.create",
                "args": {
                    "summary": "Unchecked departure",
                    "start": at(5, 25),
                    "end": at(5, 40),
                    "fixed_event_checked": True,
                },
            },
            {"tool": "done", "args": {"summary": "Not booked", "status": "partial"}},
        ),
        direct="Book travel.",
        adaptive=True,
    )
    assert desk.made == []
