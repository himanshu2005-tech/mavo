"""'When mail arrives' means mail that arrives after the agent starts watching. A new agent ran
three times on ten older emails Mavo caught up on at once. And a checker's verdict is never
in what the person reads."""

from datetime import timedelta

from mavo.database import ActionRequest, CrewInstance, GoogleAccount, ResourceEvent, utcnow
from mavo.pipelines import without_verdict
from tests.test_actions import action_env  # noqa: F401


def test_mail_already_in_the_inbox_when_it_started_watching_never_starts_it(action_env):
    import asyncio

    client, auth, _, _ = action_env
    runtime = client.app.state.crew_runtime
    with runtime.factory() as session:
        subject = session.get(GoogleAccount, "google").subject
        crew = CrewInstance(
            name="Slot keeper",
            template_id="communication",
            responsibilities="x",
            provider="ollama",
            model="m",
            status="active",
            is_running=True,
            trigger_type="gmail_message",
            resources=["google:gmail"],
            permissions=["model:invoke", "google:gmail:read"],
            configuration_plan={},
            event_cursor=0,
        )
        session.add(crew)
        session.commit()
        crew_id = crew.id
    runtime.google_pool.read = lambda resource: asyncio.sleep(0)
    started = utcnow()
    with runtime.factory() as session:
        crew = session.get(CrewInstance, crew_id)
        crew.configuration_plan = {"watching_since": started.isoformat()}
        for n, when in enumerate([started - timedelta(hours=5), started + timedelta(seconds=30)]):
            session.add(
                ResourceEvent(
                    account_subject=subject,
                    resource="gmail",
                    deduplication_key=f"m{n}",
                    payload={
                        "id": f"m{n}",
                        "subject": "Hi",
                        "sender": "a@example.com",
                        "labels": ["INBOX"],
                        "internal_date": str(int(when.timestamp() * 1000)),
                    },
                )
            )
        session.commit()
    pending = client.portal.call(runtime.prepare_event, crew_id)
    assert [e["id"] for e in pending["events"]] == ["m1"]  # only the one that arrived after


def test_an_agents_own_sent_reply_landing_in_the_inbox_never_starts_it(action_env):
    """MailFlow Steward replied to the person's own address offering three times, read that
    reply as new mail, and asked the person to pick one. Mail Core sent (a test) still counts."""
    import asyncio

    client, auth, _, _ = action_env
    runtime = client.app.state.crew_runtime
    started = utcnow()
    with runtime.factory() as session:
        subject = session.get(GoogleAccount, "google").subject
        crew = CrewInstance(
            name="Inbox keeper", template_id="communication", responsibilities="x",
            provider="ollama", model="m", status="active", is_running=True,
            trigger_type="gmail_message", resources=["google:gmail"],
            permissions=["model:invoke", "google:gmail:read"],
            configuration_plan={"watching_since": (started - timedelta(minutes=1)).isoformat()},
            event_cursor=0,
        )
        session.add(crew)
        session.flush()
        for crew_id, mid in ((crew.id, "own-reply"), (None, "core-test")):
            session.add(ActionRequest(
                crew_id=crew_id, operation="gmail.send", arguments={}, status="completed",
                account_subject="local", source="agent" if crew_id else "user",
                fingerprint=mid, policy_revision="r", result={"id": mid},
            ))
        for mid in ("own-reply", "core-test"):
            session.add(ResourceEvent(
                account_subject=subject, resource="gmail", deduplication_key=mid,
                payload={"id": mid, "subject": "Re: catch up", "sender": "me@example.com",
                         "labels": ["SENT", "INBOX"],
                         "internal_date": str(int(started.timestamp() * 1000))},
            ))
        session.commit()
        crew_id = crew.id
    runtime.google_pool.read = lambda resource: asyncio.sleep(0)
    pending = client.portal.call(runtime.prepare_event, crew_id)
    assert [e["id"] for e in pending["events"]] == ["core-test"]


def test_a_checkers_verdict_line_is_never_shown():
    report = (
        "Meeting requests found: 0\nNaukri: nothing to do.\n"
        "Verdict: pass VERDICT: pass\nVerdict:* pass --- no booking needed.\n**VERDICT: fix**"
    )
    shown = without_verdict(report)
    assert "erdict" not in shown and "VERDICT" not in shown
    assert shown == "Meeting requests found: 0\nNaukri: nothing to do."
    assert without_verdict("The verdict of the court was delayed.") == (
        "The verdict of the court was delayed."
    )
