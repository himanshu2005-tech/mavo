from mavo.database import CrewInstance, ModelRoute, WorkspaceSetting


def advance(client, auth, action, revision, expected=200):
    response = client.put(
        "/api/v1/onboarding", headers=auth, json={"action": action, "revision": revision}
    )
    assert response.status_code == expected, response.text
    return response.json()


def local_route(client, auth, model="qwen-test"):
    response = client.post(
        "/api/v1/routes",
        headers=auth,
        json={"name": model, "provider": "ollama", "model": model},
    )
    assert response.status_code == 201, response.text
    return response.json()


def choose(client, auth, role, route_id):
    path = (
        "/api/v1/orchestration/planner" if role == "core" else "/api/v1/orchestration/agents-model"
    )
    response = client.put(path, headers=auth, json={"route_id": route_id})
    assert response.status_code == 200, response.text


def test_needs_only_the_local_token_and_no_account(client, auth):
    """Setup belongs to this computer: the local API token, no sign-in of any kind."""
    assert client.get("/api/v1/onboarding").status_code == 401
    state = client.get("/api/v1/onboarding", headers=auth)
    assert state.status_code == 200, state.text
    body = state.json()
    assert body["step"] == "welcome" and body["revision"] == 0  # a welcome before any model
    assert body["missing"] == ["providers", "about"]
    assert "account_key" not in body
    with client.app.state.crew_runtime.factory() as session:
        assert session.get(WorkspaceSetting, "workspace-owner") is None


def test_session_check_answers_without_an_account(client, auth):
    assert client.get("/api/v1/session").status_code == 401
    assert client.get("/api/v1/session", headers=auth).json() == {"ready": True}
    assert client.get("/api/v1/auth/firebase", headers=auth).status_code == 404


def test_models_then_questions_then_the_chat(client, auth):
    """Two models (Mavo Core, and agents), a few questions, and setup is complete."""
    models = advance(client, auth, "next", 0)  # Get started, from the welcome
    assert models["step"] == "providers"
    at = models["revision"]
    advance(client, auth, "next", at, expected=409)  # no model for Mavo Core yet
    core = local_route(client, auth, "core-model")
    advance(client, auth, "next", at, expected=409)  # a model exists but is not Mavo Core's
    agents = local_route(client, auth, "agent-model")
    choose(client, auth, "core", core["id"])
    choose(client, auth, "agents", agents["id"])
    connect = advance(client, auth, "next", at)
    assert connect["step"] == "connect"  # Google, GitHub, Mavo News: optional
    act = advance(client, auth, "next", connect["revision"])
    assert act["step"] == "act"  # how agents act, asked once accounts are connected
    about = advance(client, auth, "next", act["revision"])
    assert about["step"] == "about" and about["missing"] == ["about"]
    advance(client, auth, "next", about["revision"], expected=409)  # their name is needed
    said = client.put(
        "/api/v1/onboarding/about",
        headers=auth,
        json={"name": "Himu", "revision": about["revision"]},
    )
    assert said.status_code == 200, said.text
    done = advance(client, auth, "next", about["revision"])
    assert done["step"] == "complete" and done["completed_at"] and done["missing"] == []
    advance(client, auth, "next", done["revision"], expected=409)
    assert (
        client.get("/api/v1/orchestration/planner", headers=auth).json()["route_id"] == core["id"]
    )
    assert (
        client.get("/api/v1/orchestration/agents-model", headers=auth).json()["route_id"]
        == agents["id"]
    )


def test_one_model_can_do_both_jobs(client, auth):
    route = local_route(client, auth)
    choose(client, auth, "core", route["id"])
    at = advance(client, auth, "next", 0)["revision"]  # past the welcome
    assert advance(client, auth, "next", at)["step"] == "connect"
    assert client.get("/api/v1/orchestration/agents-model", headers=auth).json() == {
        "route_id": None
    }


def test_back_and_invalid_actions_do_not_move_progress(client, auth):
    advance(client, auth, "back", 0, expected=400)
    for body in (
        {"action": "next", "revision": -1},
        {"action": "next", "revision": "0"},
        {"action": "skip", "revision": 0},
        {"action": "complete", "revision": 0},
    ):
        assert client.put("/api/v1/onboarding", headers=auth, json=body).status_code == 422
    assert client.get("/api/v1/onboarding", headers=auth).json()["revision"] == 0
    route = local_route(client, auth)
    choose(client, auth, "core", route["id"])
    at = advance(client, auth, "next", 0)["revision"]  # past the welcome
    at_connect = advance(client, auth, "next", at)
    advance(client, auth, "next", at, expected=409)  # stale revision
    at_models = advance(client, auth, "back", at_connect["revision"])
    assert at_models["step"] == "providers"
    assert advance(client, auth, "back", at_models["revision"])["step"] == "welcome"


def test_a_cloud_core_model_without_its_key_is_not_ready(client, auth):
    with client.app.state.crew_runtime.factory() as session:
        route = ModelRoute(
            name="Missing key",
            provider="openai",
            model="test-model",
            credential_id="missing-credential",
        )
        session.add(route)
        session.add(WorkspaceSetting(key="planning-route", value={"route_id": route.id}))
        session.commit()
    at = advance(client, auth, "next", 0)["revision"]  # past the welcome
    advance(client, auth, "next", at, expected=409)


def test_older_setup_steps_map_onto_the_new_ones(client, auth):
    with client.app.state.crew_runtime.factory() as session:
        session.add(
            WorkspaceSetting(
                key="onboarding-local",
                value={"version": 1, "step": "resources", "revision": 4, "completed_at": None},
            )
        )
        session.commit()
    state = client.get("/api/v1/onboarding", headers=auth).json()
    assert state["step"] == "connect" and state["version"] == 2 and state["revision"] == 4


def test_setup_asks_who_they_are_and_keeps_it_for_every_agent(client, auth):
    """Their name, what they do, where, how to speak to them and their hours: kept as facts,
    so every agent and Mavo Core speak and act for this person. Changed answers replace."""
    from mavo.shared_memory import facts

    route = local_route(client, auth)
    choose(client, auth, "core", route["id"])
    state = advance(client, auth, "next", 0)  # past the welcome
    state = advance(client, auth, "next", state["revision"])  # past the models
    state = advance(client, auth, "next", state["revision"])  # past connect
    state = advance(client, auth, "next", state["revision"])  # past "how agents act"
    assert state["step"] == "about" and "about" in state["missing"]
    answers = {
        "name": "Himu",
        "role": "Student",
        "place": "Hyderabad",
        "tone": "short and direct",
        "hours": "9 to 6, Mon to Fri",
    }
    said = client.put(
        "/api/v1/onboarding/about", headers=auth, json={**answers, "revision": state["revision"]}
    )
    assert said.status_code == 200, said.text
    assert said.json()["about"]["name"] == "Himu" and "about" not in said.json()["missing"]
    with client.app.state.crew_runtime.factory() as session:
        texts = [f["text"] for f in facts(session)]
    assert texts == [
        "My name is Himu",
        "My role is Student",
        "My city is Hyderabad",
        "My preferred way to be spoken to is short and direct",
        "My working hours are 9 to 6, Mon to Fri",
    ]
    client.put(
        "/api/v1/onboarding/about",
        headers=auth,
        json={"name": "Himanshu", "revision": state["revision"]},
    )
    with client.app.state.crew_runtime.factory() as session:
        texts = [f["text"] for f in facts(session)]
    assert "My name is Himanshu" in texts and "My name is Himu" not in texts
    stale = client.put("/api/v1/onboarding/about", headers=auth, json={"name": "x", "revision": 0})
    assert stale.status_code == 409


def test_setup_shows_while_something_is_missing_and_the_chat_once_all_is_there(client, auth):
    """With a Core model and agents the person goes straight to the chat; when that model is
    gone (or everything, after Start over) they are back in setup, where it is missing."""
    assert client.get("/api/v1/onboarding", headers=auth).json()["step"] == "welcome"
    route = local_route(client, auth, "qwen2.5:32b")
    choose(client, auth, "core", route["id"])
    with client.app.state.crew_runtime.factory() as session:
        session.add(
            CrewInstance(
                name="Brief",
                template_id="research",
                responsibilities="x",
                provider="ollama",
                model="m",
                trigger_type="interval",
            )
        )
        session.commit()
    ready = client.get("/api/v1/onboarding", headers=auth).json()
    assert ready["step"] == "complete" and ready["missing"] == []
    client.delete(f"/api/v1/routes/{route['id']}", headers=auth)
    back = client.get("/api/v1/onboarding", headers=auth).json()
    assert back["step"] == "providers" and back["missing"] == ["providers"]
