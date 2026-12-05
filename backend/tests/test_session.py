from fastapi.testclient import TestClient

from mavo.config import Settings
from mavo.credentials import MemoryCredentialStore
from mavo.main import create_app


def test_workspace_needs_no_account_only_the_local_token(tmp_path):
    """Mavo has no sign-in: the local API token is the only gate. An old .env that still says
    MAVO_REQUIRE_LOGIN=true is ignored rather than locking the workspace."""
    settings = Settings(
        _env_file=None,
        api_token="test-session-token-at-least-24-characters",
        data_dir=tmp_path,
        workers_enabled=False,
        require_login=True,  # an old setting: ignored
        google_client_id=None,
        google_client_secret=None,
    )
    assert not hasattr(settings, "require_login")
    app = create_app(settings, credentials=MemoryCredentialStore())
    assert not hasattr(app.state, "firebase")
    headers = {"Authorization": "Bearer " + settings.api_token}
    with TestClient(app) as client:
        for path in ("/api/v1/crew", "/api/v1/conversations", "/api/v1/onboarding"):
            assert client.get(path).status_code == 401  # no token, no workspace
            assert client.get(path, headers=headers).status_code == 200, path
        assert client.get("/api/v1/session", headers=headers).json() == {"ready": True}
        for method in ("get", "delete"):
            response = getattr(client, method)("/api/v1/auth/firebase", headers=headers)
            assert response.status_code in {404, 405}
        status = client.get("/api/v1/core/status", headers=headers).json()
        assert status["connected"] is False and "Mavo Core" in status["error"]
