from __future__ import annotations

import os
from collections.abc import Iterator

# Mavo's own browser is visible so a person can watch it; a test run must never open windows on
# their screen (a test page linking to evil.test once did), so tests run it hidden.
os.environ["MAVO_BROWSER_HIDDEN"] = "1"

import httpx
import pytest
from fastapi.testclient import TestClient

from mavo.config import Settings
from mavo.credentials import MemoryCredentialStore
from mavo.main import create_app
from mavo.ollama import OllamaClient

TOKEN = "test-token-with-at-least-24-characters"


@pytest.fixture(autouse=True)
def searches_stay_offline(monkeypatch):
    """A search is read without the browser in the app (a real web request). Tests never reach
    the web: searches go through the browser path, which each test stubs. test_web_fetch tests
    the browserless search itself, against a fake site."""
    from mavo.desktop_actions import DesktopActions

    async def offline(self, args, rule=None, **_):
        return None

    # The real one stays reachable for the tests of searching itself (against a fake site).
    monkeypatch.setattr(
        DesktopActions, "real_search_plainly", DesktopActions.search_plainly, raising=False
    )
    monkeypatch.setattr(DesktopActions, "search_plainly", offline)


@pytest.fixture(autouse=True)
def agents_made_the_earlier_way(monkeypatch):
    """As the test app's settings say (three_stage=False): a drafted team stays a team. A test
    that makes an app with three stages on turns it on again."""
    import mavo.three_stage as three_stage

    monkeypatch.setattr(three_stage, "ENABLED", False)


@pytest.fixture(autouse=True)
def agents_think_in_three_stages(monkeypatch):
    """The tests of three stages test them: an agent's think and do stay two stages. The tests
    of the action loop for agents (test_action_loop) turn it on again."""
    import mavo.action_loop as action_loop

    monkeypatch.setattr(action_loop, "AGENT_LOOP", False)


@pytest.fixture
def client(tmp_path) -> Iterator[TestClient]:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "geocoding-api.open-meteo.com":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "name": "New Delhi",
                            "admin1": "Delhi",
                            "country": "India",
                            "latitude": 28.61,
                            "longitude": 77.21,
                        }
                    ]
                },
            )
        if request.url.host == "api.open-meteo.com":
            return httpx.Response(
                200,
                json={
                    "timezone": "Asia/Kolkata",
                    "current": {
                        "temperature_2m": 28.0,
                        "apparent_temperature": 29.0,
                        "precipitation": 0.0,
                        "weather_code": 1,
                        "wind_speed_10m": 8.0,
                        "is_day": 1,
                    },
                    "daily": {
                        "time": ["2026-10-15"],
                        "weather_code": [1],
                        "temperature_2m_max": [31.0],
                        "temperature_2m_min": [20.0],
                        "precipitation_probability_max": [10],
                        "sunrise": ["2026-10-15T06:20"],
                        "sunset": ["2026-10-15T17:50"],
                    },
                },
            )
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen-test:latest", "size": 42}]})
        if request.url.path == "/api/chat":
            if b"qwen-fail:latest" in request.content:
                return httpx.Response(500, json={"error": "simulated failure"})
            return httpx.Response(
                200, json={"message": {"role": "assistant", "content": "A real model response."}}
            )
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "gpt-test"}]})
        if request.url.path == "/v1/responses":
            return httpx.Response(
                200,
                json={
                    "output": [
                        {
                            "type": "message",
                            "content": [{"type": "output_text", "text": "Cloud response."}],
                        }
                    ]
                },
            )
        return httpx.Response(404)

    settings = Settings(
        _env_file=None,
        google_client_id=None,
        google_client_secret=None,
        api_token=TOKEN,
        data_dir=tmp_path,
        ollama_url="http://127.0.0.1:11434",
        workers_enabled=False,
        allow_google_developer_setup=True,
        recipes=False,  # the agent-per-run path; recipe tests turn it on
        three_stage=False,  # agents made the earlier way; test_three_stage.py turns it on
        first_run_in_background=False,  # a test reads the setup test's result at once
    )
    ollama = OllamaClient(settings.ollama_url, transport=httpx.MockTransport(handler))
    credentials = MemoryCredentialStore()
    with TestClient(
        create_app(settings, ollama, credentials, httpx.MockTransport(handler))
    ) as test_client:
        yield test_client


@pytest.fixture
def auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def sample_mail(monkeypatch):
    """A mail crew's setup test runs on a sample only: this one, in place of the sample a model
    would write, so a test controls what the agents are given."""

    def use(items, calendar=None):
        sample = {"gmail": [{**item, "sample": True} for item in items]}
        if calendar is not None:
            sample["calendar"] = calendar

        async def write(runtime, crew_id):
            return sample

        monkeypatch.setattr("mavo.first_run.write_sample", write)
        return sample

    return use
