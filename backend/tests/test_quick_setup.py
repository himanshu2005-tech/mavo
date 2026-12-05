"""Making an agent from the desktop overlay: its setup in plain words, then Allow all."""

from mavo.database import CrewInstance
from tests.test_planner import mail_decision, planning, turn  # noqa: F401


def test_the_overlay_shows_a_drafts_setup_and_turns_it_on(planning, monkeypatch):
    client, auth, runtime, coordinator = planning
    client.post("/api/v1/routes", headers=auth, json={"name": "A", "provider": "ollama", "model": "t"})
    monkeypatch.setattr(runtime.planner.google, "status", lambda: {"capabilities": ["gmail:read", "gmail:body"]})
    coordinator.decision = mail_decision()
    draft = turn(planning, "watch my college mail")["draft"]

    summary = client.get(f"/api/v1/crew/{draft['id']}/quick-setup", headers=auth).json()
    assert summary["ready"] and summary["name"] == "Important mail"
    assert any("Gmail" in r for r in summary["reads"]) and "Send you alerts" in summary["does"]
    with runtime.factory() as session:
        assert session.get(CrewInstance, draft["id"]).status == "draft"  # nothing allowed by looking

    on = client.post(f"/api/v1/crew/{draft['id']}/quick-setup", headers=auth, json={"test": False})
    assert on.status_code == 200, on.text
    with runtime.factory() as session:
        crew = session.get(CrewInstance, draft["id"])
        assert "google:gmail:read" in crew.permissions and "google:gmail:body" in crew.permissions


def test_a_draft_with_a_question_is_not_ready(planning):
    client, auth, _, coordinator = planning
    coordinator.decision = mail_decision(questions=["Which senders?"])
    draft = turn(planning, "watch my mail")["draft"]
    summary = client.get(f"/api/v1/crew/{draft['id']}/quick-setup", headers=auth).json()
    assert not summary["ready"] and summary["questions"] == ["Which senders?"]
