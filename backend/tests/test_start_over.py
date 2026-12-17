"""Start over: agents stopped, access revoked, every permission, model and setting deleted."""

import asyncio
from types import SimpleNamespace

import httpx
from sqlalchemy import func, select

from mavo.database import ActionRequest, CrewInstance, ModelRoute, WorkspaceSetting
from mavo.shared_memory import add_fact, facts
from tests.test_actions import action_env  # noqa: F401
from tests.test_crew_v2 import seed


def test_start_over_revokes_access_and_deletes_everything(action_env):
    client, auth, engine, _ = action_env
    runtime = client.app.state.crew_runtime
    credentials = engine.auth.credentials
    with runtime.factory() as session:
        crew = seed(session)
        route = session.get(ModelRoute, crew.route_id)
        route.credential_id = "route-key-1"
        credentials.set("route-key-1", "sk-test")
        add_fact(session, "They live in Pune")
        session.add(
            ActionRequest(
                crew_id=crew.id,
                operation="gmail.send",
                arguments={},
                status="pending",
                account_subject="local",
                source="agent",
                fingerprint="f",
                policy_revision="r",
            )
        )
        session.add(WorkspaceSetting(key="telegram", value={"chat_id": 1}))
        session.add(WorkspaceSetting(key="memory-search", value={"level": "light"}))
        session.add(WorkspaceSetting(key="voice", value={"voice": "Aria", "auto": True}))
        session.commit()
    assert credentials.get("google-tokens")

    refused = client.post("/api/v1/start-over", headers=auth, json={"confirm": "yes"})
    assert refused.status_code == 400 and "start over" in refused.text
    with runtime.factory() as session:
        assert session.scalar(select(func.count()).select_from(CrewInstance)) == 1  # untouched

    done = client.post("/api/v1/start-over", headers=auth, json={"confirm": "Start over"})
    assert done.status_code == 200, done.text
    assert not any("Google" in line or "GitHub" in line for line in done.json()["left"])
    assert not credentials.get("google-tokens") and not credentials.get("route-key-1")
    with runtime.factory() as session:
        for table in (CrewInstance, ActionRequest, ModelRoute):
            assert session.scalar(select(func.count()).select_from(table)) == 0
        kept = [k for (k,) in session.execute(select(WorkspaceSetting.key))]
        assert facts(session) == []
    assert kept == []  # action permissions, memory model choice, voice: all gone
    assert (
        client.get("/api/v1/onboarding", headers=auth).json()["step"] == "welcome"
    )  # back to the very start, the welcome
    assert client.get("/api/v1/voice", headers=auth).json()["voice"] == ""


def test_start_over_deletes_every_memory_model_mavo_downloaded():
    from mavo.memory_search import LEVELS
    from mavo.start_over import delete_models

    deleted = []

    def ollama(request):
        assert request.method == "DELETE" and request.url.path == "/api/delete"
        model = __import__("json").loads(request.content)["model"]
        deleted.append(model)
        return httpx.Response(200 if model == "all-minilm" else 404)  # 404: never downloaded

    runtime = SimpleNamespace(
        router=SimpleNamespace(
            ollama=SimpleNamespace(base_url="http://ollama", transport=httpx.MockTransport(ollama))
        )
    )
    assert asyncio.run(delete_models(runtime)) is True
    assert deleted == [model for model, _ in LEVELS.values()]

    def closed(request):
        raise httpx.ConnectError("Ollama is closed")

    runtime.router.ollama.transport = httpx.MockTransport(closed)
    assert asyncio.run(delete_models(runtime)) is False  # reported as left to do


def test_start_over_also_signs_out_of_notion_slack_and_whatsapp(action_env):
    """Their sign-ins live outside the database: left behind, Connect in setup reused them
    without opening any page, and WhatsApp looked unlinked while its link still ran."""
    client, auth, engine, _ = action_env
    hub = client.app.state.crew_runtime.connectors
    credentials = engine.auth.credentials
    for key in ("notion", "slack"):
        credentials.set(f"mcp-{key}-tokens", '{"access_token": "t", "token_type": "Bearer"}')
        hub.mcp._save_account(key, {"connected": True, "workspace": key, "tools": []})
    wa = hub.whatsapp
    wa.folder.mkdir(parents=True, exist_ok=True)
    (wa.folder / "creds.json").write_text("{}")
    wa._save(me="15550001111@s.whatsapp.net", name="Me", connected=True)
    assert wa.linked() and hub.status("notion")["connected"]

    done = client.post("/api/v1/start-over", headers=auth, json={"confirm": "start over"})
    assert done.status_code == 200, done.text
    for key in ("notion", "slack"):
        assert not credentials.get(f"mcp-{key}-tokens")
        assert not hub.status(key)["connected"]
    assert not wa.linked() and not (wa.folder / "creds.json").exists()
