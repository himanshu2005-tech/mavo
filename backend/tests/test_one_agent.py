"""An agent that runs in three stages (gather, a planner and its checker, do) is one agent. The
model drew Interview Flow as four cards ("Slot Scout", "Conflict Guard", "Confirmation
Dispatcher", "Reply Checker") that never ran on their own, each with a model that was never used,
and the person was surprised to learn it."""

import pytest

from mavo.crew_composition import CrewComposition, as_one
from mavo.first_run import safe_sample, sample_line, sample_sources
from mavo.schemas import CrewDraft
from tests.test_actions import action_env  # noqa: F401


@pytest.fixture(autouse=True)
def three_stages(monkeypatch):
    import mavo.three_stage as three_stage

    monkeypatch.setattr(three_stage, "ENABLED", True)


def member(key, name, **extra):
    return {
        "key": key,
        "name": name,
        "role": f"{name} role",
        "instructions": f"{name} does its part.",
        "completion_criteria": f"{name} is done.",
        **extra,
    }


TEAM = {
    "agents": [
        member("scout", "Slot Scout", capabilities=["google:gmail:read"], route_id="fast"),
        member(
            "guard",
            "Conflict Guard",
            capabilities=["google:calendar:read"],
            depends_on=["scout"],
            route_id="strong",
        ),
        member(
            "dispatch",
            "Confirmation Dispatcher",
            capabilities=["google:gmail:send", "google:calendar:write"],
            actions=["gmail.send", "calendar.create"],
            depends_on=["guard"],
        ),
        member(
            "check",
            "Reply Checker",
            capabilities=["google:gmail:read"],
            depends_on=["dispatch"],
            reviews="dispatch",
        ),
    ]
}


def test_a_team_becomes_the_one_agent_it_really_is_keeping_every_role():
    one = as_one(CrewComposition.model_validate(TEAM)).agents
    assert len(one) == 1
    agent = one[0]
    for name in ("Slot Scout", "Conflict Guard", "Confirmation Dispatcher", "Reply Checker"):
        assert f"{name} does its part." in agent.instructions
    assert sorted(agent.actions) == ["calendar.create", "gmail.send"]
    assert {"google:gmail:read", "google:calendar:read", "google:gmail:send"} <= set(
        agent.capabilities
    )
    assert agent.route_id == "fast"  # the model the planner already used: the first chosen
    assert not agent.depends_on and not agent.reviews
    single = CrewComposition.model_validate({"agents": [member("solo", "Solo")]})
    assert as_one(single) == single


def test_a_mail_agent_is_proposed_as_one_agent_with_no_added_reviewer():
    from mavo.coordinator_contract import quality_gate

    draft = CrewDraft.model_validate(
        {
            "template_id": "communication",
            "name": "Interview Flow",
            "responsibilities": "Answer interview requests and book the slot they choose.",
            "trigger_type": "gmail_message",
            "requested_actions": [{"operation": "gmail.send", "reason": "Replies"}],
            "composition": TEAM,
        }
    )
    assert draft.runs_in_three_stages()
    quality_gate(draft)  # its own checker reviews every change: no Reply Checker card
    assert len(draft.composition.agents) == 1


def test_a_browsing_agent_keeps_its_team():
    draft = CrewDraft.model_validate(
        {
            "template_id": "research",
            "name": "Job Scout",
            "responsibilities": "Search job sites and save the new openings to my notes.",
            "trigger_type": "interval",
            "composition": {
                "agents": [member("scout", "Scout", actions=["browser.search", "notes.write"])]
            },
        }
    )
    assert not draft.runs_in_three_stages()
    assert len(draft.composition.agents) >= 2  # reader and writer, as before


def test_existing_agents_show_as_one_at_start(action_env):
    from mavo.crew_composition import set_composition
    from mavo.database import CrewInstance
    from mavo.three_stage import as_one_agent

    client, _, _, _ = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        crew = CrewInstance(
            name="Interview Flow",
            template_id="communication",
            responsibilities="Book interviews",
            provider="ollama",
            model="m",
            trigger_type="gmail_message",
        )
        session.add(crew)
        session.flush()
        team = {**TEAM, "agents": [{**a, "route_id": None} for a in TEAM["agents"]]}
        set_composition(session, crew, team)
        crew.configuration_plan = {
            **crew.configuration_plan,
            "pipeline": "three_stage",
            "draft": {"composition": team},
        }
        session.commit()
        assert as_one_agent(session) == 1
        session.refresh(crew)
        assert len(crew.configuration_plan["composition"]["agents"]) == 1
        assert len(crew.configuration_plan["draft"]["composition"]["agents"]) == 1
        live = [a for a in crew.agents if a.status == "active"]
        retired = [a for a in crew.agents if a.status == "retired"]
        assert len(live) == 1 and len(retired) == 3  # their history is kept
        assert as_one_agent(session) == 0  # once


def test_a_whatsapp_agent_is_tested_with_a_whatsapp_sample():
    """Its sample was written as calendar events, its WhatsApp read found nothing and its test
    passed on "Nothing new." having tested nothing."""
    from types import SimpleNamespace

    agent = SimpleNamespace(
        configuration_plan={"draft": {"requested_connector_capabilities": ["whatsapp:read"]}},
        permissions=[],
        trigger_type="whatsapp_message",
    )
    assert "whatsapp" in sample_sources(agent)
    sample = safe_sample(
        {
            "whatsapp": [
                {"name": "Riya", "text": "be at the station by 18:00", "chat": "919812345678"}
            ],
            "calendar": [],
        },
        ["whatsapp"],
    )
    message = sample["whatsapp"][0]
    assert message["chat"].startswith("1555") and message["at"] > 0  # nobody's number, just now
    assert message["id"] == "sample-whatsapp-1" and message["group"] is False
    assert sample_line(sample) == "a sample WhatsApp message from Riya: be at the station by 18:00"


def test_run_the_earlier_way_its_team_stays(monkeypatch):
    import mavo.three_stage as three_stage

    monkeypatch.setattr(three_stage, "ENABLED", False)
    draft = CrewDraft.model_validate(
        {
            "template_id": "communication",
            "name": "Interview Flow",
            "responsibilities": "Answer interview requests and book the slot they choose.",
            "trigger_type": "gmail_message",
            "composition": TEAM,
        }
    )
    assert not draft.runs_in_three_stages() and len(draft.composition.agents) >= 4
