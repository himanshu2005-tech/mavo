"""Two models: a strong one for Mavo Core, a cheaper one for agents. Agents never spend Core's
model unless it is the only one there is."""

from mavo.crew_planner import agent_order, main_route
from mavo.database import ModelRoute, WorkspaceSetting


def routes(session, *names):
    made = {}
    for name in names:
        r = ModelRoute(name=name, provider="openai", model=name)
        session.add(r)
        session.flush()
        made[r.id] = r
    return made


def test_agents_use_their_own_model_and_never_cores_unless_it_is_the_only_one(client, auth):
    with client.app.state.crew_runtime.factory() as session:
        found = routes(session, "core-big", "agent-small", "other")
        core, small, other = list(found)
        session.add(WorkspaceSetting(key="planning-route", value={"route_id": core}))
        session.add(WorkspaceSetting(key="agent-route", value={"route_id": small}))
        session.flush()
        order = agent_order(session, found)
        assert order == [small, other]  # Core's model is not in the agents' rotation
        assert main_route(found, None, order) == small
        only = {core: found[core]}
        assert agent_order(session, only) == [core]  # nothing else: it is used


def test_both_choices_are_saved_from_setup(client, auth):
    one = client.post(
        "/api/v1/routes", headers=auth, json={"name": "Local", "provider": "ollama", "model": "m"}
    ).json()
    assert client.get("/api/v1/orchestration/agents-model", headers=auth).json() == {
        "route_id": None
    }
    saved = client.put(
        "/api/v1/orchestration/agents-model", headers=auth, json={"route_id": one["id"]}
    )
    assert saved.status_code == 200 and saved.json()["route_id"] == one["id"]
    assert (
        client.put(
            "/api/v1/orchestration/agents-model", headers=auth, json={"route_id": "nope"}
        ).status_code
        == 409
    )


def test_any_model_can_be_mavo_core(client, auth):
    small = client.post(
        "/api/v1/routes",
        headers=auth,
        json={"name": "Local", "provider": "ollama", "model": "qwen2.5:3b"},
    ).json()
    chosen = client.put(
        "/api/v1/orchestration/planner", headers=auth, json={"route_id": small["id"]}
    )
    assert chosen.status_code == 200 and chosen.json()["route_id"] == small["id"]


def test_mavo_core_is_never_left_without_a_working_model(client, auth):
    """Settings' picker offered "Choose a model" for Mavo Core; picking it cleared Core, and the
    next check took the person back into setup. Clearing a working Core is refused; changing it
    to another model is not."""
    one, two = (
        client.post(
            "/api/v1/routes", headers=auth, json={"name": n, "provider": "ollama", "model": n}
        ).json()
        for n in ("first", "second")
    )
    planner = "/api/v1/orchestration/planner"
    assert client.put(planner, headers=auth, json={"route_id": one["id"]}).status_code == 200
    cleared = client.put(planner, headers=auth, json={"route_id": None})
    assert cleared.status_code == 409 and "needs a model" in cleared.json()["detail"]
    assert client.get(planner, headers=auth).json()["route_id"] == one["id"]
    assert client.put(planner, headers=auth, json={"route_id": two["id"]}).status_code == 200


def test_every_open_data_source_says_where_it_calls(client, auth):
    """Resources shows each look-up's real address, so the person sees where a question goes."""
    from mavo.resources.open_data import ENDPOINTS, SOURCES

    assert set(ENDPOINTS) == set(SOURCES)
    assert all(url.startswith("https://") for urls in ENDPOINTS.values() for url in urls)
    import inspect

    from mavo.resources import open_data

    code = inspect.getsource(open_data)
    for urls in ENDPOINTS.values():
        for url in urls:
            # Once in ENDPOINTS, and at least once in the look-up that calls it.
            assert code.count(url.rstrip("/")) >= 2, url


def test_an_agent_that_only_sends_mail_is_not_given_mail_reading():
    """A poem-mailer kept "Read inbox headers" through every fix: Gmail listed as a resource
    (because it sends mail) meant reading it. Fix it could never remove it."""
    from mavo.schemas import CrewDraft

    base = {
        "name": "Poem",
        "template_id": "communication",
        "responsibilities": "Email a poem",
        "trigger_type": "interval",
        "review_interval_minutes": 5,
    }
    sender = CrewDraft.model_validate(
        {
            **base,
            "requested_google_resources": ["gmail"],
            "requested_actions": [{"operation": "gmail.send"}],
        }
    )
    assert sender.requested_google_resources == []
    assert sender.requested_google_capabilities == ["gmail:send"]
    reader = CrewDraft.model_validate(
        {
            **base,
            "requested_google_resources": ["gmail"],
            "requested_google_capabilities": ["gmail:read"],
            "requested_actions": [{"operation": "gmail.send"}],
        }
    )
    assert reader.requested_google_resources == ["gmail"]  # it asked to read: it reads
    woken = CrewDraft.model_validate(
        {
            **base,
            "trigger_type": "gmail_message",
            "requested_google_resources": ["gmail"],
            "requested_actions": [{"operation": "gmail.send"}],
        }
    )
    assert woken.requested_google_resources == ["gmail"]  # new mail wakes it: it reads


def test_an_alert_from_mavo_itself_says_so_so_a_reply_goes_to_its_chat(client, auth):
    from mavo.database import CrewInstance, ReminderEvent, utcnow

    with client.app.state.crew_runtime.factory() as session:
        owner = CrewInstance(
            name="Mavo",
            template_id="research",
            responsibilities="x",
            provider="ollama",
            model="m",
            trigger_type="interval",
            hidden=True,
        )
        session.add(owner)
        session.flush()
        now = utcnow()
        session.add(
            ReminderEvent(
                crew_id=owner.id,
                crew_name="Mavo",
                kind="crew_update",
                message="Digest",
                scheduled_for=now,
                local_date=now.date().isoformat(),
                status="pending",
                deduplication_key="mavo-own",
            )
        )
        session.commit()
    shown = client.get("/api/v1/reminders", headers=auth).json()
    assert [r["from_mavo"] for r in shown if r["crew_name"] == "Mavo"] == [True]
