import asyncio
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from mavo.gather_limits import SlackLimits, check
from mavo.google_lookups import Events
from mavo.schemas import CrewDraft
from mavo.tasks import Blocked, TaskRunner
from mavo.three_stage import WOKE, plan_for


def test_setup_limits_are_checked_and_kept_without_defaults():
    limits = check(
        {
            "calendar": {"past_days": 1, "next_days": 7},
            "gmail": {"from_address": "boss@example.com", "last_hours": 12},
            "whatsapp": {"last_hours": 6, "groups": False},
            "slack": {"channel": "#general"},
            "notion": {"query": "Roadmap"},
        }
    )
    assert limits["calendar"] == {"past_days": 1, "next_days": 7}
    assert limits["whatsapp"] == {"last_hours": 6.0, "groups": False}
    assert limits["slack"] == {"channel": "#general"}


@pytest.mark.parametrize(
    "gather",
    [
        {"drive": {}},  # not a source Gather reads
        {"calendar": {"next_days": 7, "everything": True}},  # unknown field
        {"calendar": {"next_days": 7, "day": "today"}},  # two windows at once
        {"calendar": {"next_days": 400}},
        {"slack": {}},  # Slack cannot be read "all at once"
        {"notion": {"query": ""}},
        {"gmail": {"page_token": "abc"}},
    ],
)
def test_limits_that_would_read_more_or_nothing_are_refused(gather):
    with pytest.raises(ValueError):
        check(gather)


def test_the_setup_draft_carries_its_limits():
    draft = CrewDraft.model_validate(
        {
            "name": "Pulse Relay",
            "template_id": "communication",
            "responsibilities": "Sort WhatsApp messages",
            "trigger_type": "whatsapp_message",
            "gather": {"calendar": {"next_days": 1}},
        }
    )
    assert draft.gather == {"calendar": {"next_days": 1}}


def test_a_moving_window_is_local_days_around_today():
    window = Events(past_days=1, next_days=7, timezone="Asia/Kolkata")
    window._now = datetime(2026, 12, 6, 6, 0, tzinfo=UTC)  # 11:30 in Kolkata
    start, end = window.bounds()
    assert (start.date(), end.date()) == (date(2026, 12, 5), date(2026, 12, 14))  # end: exclusive


def test_slack_limits_become_slacks_own_search_words():
    text = SlackLimits(query="deploy", channel="#eng", past_days=2).search_text(date(2026, 12, 6))
    assert text == "deploy in:#eng after:2026-12-03"


def crew(permissions, gather=None, trigger="interval"):
    return SimpleNamespace(
        name="Agent",
        responsibilities="Do the job",
        trigger_type=trigger,
        permissions=permissions,
        configuration_plan={"draft": {"gather": gather or {}}},
    )


def reads_of(agent):
    return {s.id: s for s in plan_for(agent, None, None).steps if s.kind == "read"}


def test_gather_reads_only_what_it_may_and_keeps_each_to_its_limits():
    reads = reads_of(
        crew(
            ["google:calendar:read", "whatsapp:read", "slack:read", "notion:read"],
            {"calendar": {"next_days": 7}, "slack": {"channel": "general"}},
        )
    )
    assert reads["get_calendar"].params == {"limits": {"next_days": 7}}
    assert reads["get_slack"].params == {"limits": {"channel": "general"}}
    assert reads["get_whatsapp"].new_only
    assert "get_notion" not in reads  # allowed, but setup said nothing to look for
    assert "get_gmail" not in reads  # not allowed


def test_woken_by_whatsapp_it_reads_the_messages_that_woke_it_not_all_of_whatsapp():
    reads = reads_of(crew(["whatsapp:read"], trigger="whatsapp_message"))
    assert "get_whatsapp" not in reads
    assert WOKE["whatsapp_message"][0] == "new_whatsapp_messages_that_woke_it"


class FakeWhatsApp:
    def __init__(self, messages):
        self.messages = messages

    def linked(self):
        return True

    def recent(self, chat="", limit=20):
        return [m for m in self.messages if not chat or chat in m["name"]][:limit]


def runner_with(whatsapp):
    return SimpleNamespace(runtime=SimpleNamespace(connectors=SimpleNamespace(whatsapp=whatsapp)))


def test_whatsapp_is_gathered_within_its_hours_chats_and_groups():
    now = datetime.now().timestamp() * 1000
    hour = 3600 * 1000
    messages = [
        {"id": "1", "name": "Mom", "group": False, "at": now - hour, "text": "come down"},
        {"id": "2", "name": "Mom", "group": False, "at": now - 30 * hour, "text": "old"},
        {"id": "3", "name": "Family", "group": True, "at": now - hour, "text": "group"},
        {"id": "4", "name": "Ravi", "group": False, "at": now - hour, "text": "hi"},
    ]
    owner = SimpleNamespace(id="c1", permissions=["whatsapp:read"])
    runner = runner_with(FakeWhatsApp(messages))
    got = asyncio.run(
        TaskRunner.app_within(runner, "r1", "whatsapp", {"last_hours": 24, "groups": False}, owner)
    )
    assert [m["id"] for m in got] == ["1", "4"]
    only_mom = asyncio.run(
        TaskRunner.app_within(runner, "r1", "whatsapp", {"chats": ["Mom"]}, owner)
    )
    assert [m["id"] for m in only_mom] == ["1"]


def test_an_app_it_may_not_read_is_never_gathered():
    owner = SimpleNamespace(id="c1", permissions=[])
    with pytest.raises(Blocked):
        asyncio.run(
            TaskRunner.app_within(runner_with(FakeWhatsApp([])), "r1", "whatsapp", {}, owner)
        )
