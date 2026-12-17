"""Fixes found by running real prompts (easy, medium and hard; one-time, solo and team) and by
the person's own runs: each a general rule, tested here without a model."""

import os
from datetime import timedelta

import pytest

from mavo.database import Base, Conversation, Message, build_session_factory, utcnow


@pytest.fixture
def factory(tmp_path):
    made = build_session_factory(f"sqlite:///{(tmp_path / 't.db').as_posix()}")
    Base.metadata.create_all(made.kw["bind"])
    return made


def chat(factory, *pairs):
    with factory() as session:
        conversation = Conversation()
        session.add(conversation)
        session.flush()
        at = utcnow()
        for n, (role, content) in enumerate(pairs):
            session.add(
                Message(
                    conversation_id=conversation.id,
                    role=role,
                    content=content,
                    created_at=at + timedelta(seconds=n),
                )
            )
        session.commit()
        return conversation.id


def test_an_answer_to_mavos_question_carries_the_request_it_answers(factory):
    from mavo.crew_planner import with_question

    cid = chat(
        factory,
        ("user", "Message Mummy  as test message"),
        ("assistant", "How should I message Mummy?"),
        ("user", "whatsapp"),
        ("assistant", "I'll find Mummy in your WhatsApp chats and send it."),
    )
    with factory() as session:
        request = with_question(session, session.get(Conversation, cid), "whatsapp")
    assert request.startswith("Message Mummy  as test message")
    assert "How should I message Mummy?" in request and request.endswith("whatsapp)")


def test_a_new_request_after_a_plain_reply_stays_as_it_is(factory):
    from mavo.crew_planner import with_question

    cid = chat(
        factory,
        ("user", "list all the apps on this device"),
        ("assistant", "I'll check this computer and list the apps."),
        ("user", "uninstall blender"),
        ("assistant", "I'll uninstall Blender."),
    )
    with factory() as session:
        assert with_question(session, session.get(Conversation, cid), "uninstall blender") == (
            "uninstall blender"
        )


@pytest.mark.skipif(os.name != "nt", reason="Windows file names")
def test_a_file_name_windows_cannot_hold_is_refused(tmp_path):
    from mavo.local_files import inside

    rule = {"folders": [str(tmp_path)]}
    with pytest.raises(ValueError, match="use a dash"):
        inside("WhatsApp Draft: Message to Mummy.md", rule, must_exist=False)
    assert inside("WhatsApp Draft - Message to Mummy.md", rule, must_exist=False).parent == (
        tmp_path.resolve()
    )
    assert inside(str(tmp_path / "ok.md"), rule, must_exist=False).name == "ok.md"


def test_agents_are_told_the_persons_own_addresses(factory):
    from mavo.database import GoogleAccount, WorkspaceSetting
    from mavo.shared_memory import own_accounts

    with factory() as session:
        assert own_accounts(session) == ""
        session.add(GoogleAccount(subject="s", email="person@example.com", name="P"))
        linked = {"me": "919800000000:4@s.whatsapp.net"}
        session.add(WorkspaceSetting(key="connector-whatsapp", value=linked))
        session.commit()
        told = own_accounts(session)
    assert "person@example.com" in told and "919800000000" in told and ":4" not in told


def test_a_made_up_agent_type_is_read_from_what_it_does():
    from mavo.schemas import CrewDraft

    assert "computer" in CrewDraft.model_json_schema()["properties"]["template_id"]["enum"]


def test_read_actions_a_design_lists_become_capabilities():
    from mavo.crew_composition import read_capability

    assert read_capability("weather.forecast") == "weather:read"
    assert read_capability("data.lookup") == ""
    assert read_capability("gmail.send") is None


def test_usual_names_in_a_design_are_understood():
    from mavo.schemas import SuggestedAction

    action = SuggestedAction.model_validate(
        {"action": "gmail.send", "ask_first": True, "to": ["a@b.co"], "why": "replies"}
    )
    assert action.operation == "gmail.send" and action.ask is True
    assert action.recipients == ["a@b.co"]


def test_a_plan_whose_final_names_no_step_uses_its_last_step():
    from mavo.task_plan import TaskPlan

    plan = TaskPlan.model_validate(
        {
            "title": "t",
            "deliver": "d",
            "steps": [{"id": "a", "kind": "agent", "title": "A", "instructions": "do it"}],
            "final": "work",
        }
    )
    assert plan.final == "a"


def test_a_page_token_with_a_day_window_turns_into_its_dates():
    from mavo.google_lookups import Window

    window = Window.model_validate({"page_token": "abc", "past_days": 3})
    assert window.after and window.before and not window.past_days


def test_joined_words_match_a_file_named_without_the_space():
    from mavo.knowledge_files import stems

    assert "marksheet" in stems("mark sheet semester")


def test_the_safety_review_sees_the_script_a_command_runs(tmp_path):
    from mavo.terminal_safety import scripts_run

    (tmp_path / "plot.py").write_text("import os\nos.remove('x')\n", encoding="utf-8")
    seen = scripts_run("python plot.py", str(tmp_path))
    assert "os.remove" in str(seen)
