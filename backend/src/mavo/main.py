from __future__ import annotations

import argparse
import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import uvicorn
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from mavo import __version__
from mavo.action_rules import ActionRules, build_policy_api
from mavo.api import build_api
from mavo.config import Settings
from mavo.coordinator_client import LocalCore
from mavo.credentials import CredentialStore, DpapiCredentialStore
from mavo.crew_engine import recover_interrupted_runs
from mavo.crew_planner import CrewPlanner, build_planner_api
from mavo.crew_workers import CrewWorkerRuntime
from mavo.database import (
    build_session_factory,
    ensure_data_dir,
    session_dependency,
)
from mavo.desktop_actions import DesktopActions
from mavo.google_actions import GoogleActions, build_actions_api
from mavo.google_api import build_google_api
from mavo.google_auth import GoogleAuth
from mavo.migrations import run_migrations
from mavo.model_router import ModelRouter
from mavo.model_routes import import_legacy_provider_routes
from mavo.ollama import OllamaClient
from mavo.publisher import publisher_github_config, publisher_google_config
from mavo.reminders import backfill_daily_schedules
from mavo.resources.google import GoogleResourcePool
from mavo.resources.weather import OpenMeteoWeatherAdapter
from mavo.security import token_guard
from mavo.site_logins import SiteLogins

logger = logging.getLogger("mavo")


def create_app(
    settings: Settings | None = None,
    ollama: OllamaClient | None = None,
    credentials: CredentialStore | None = None,
    cloud_transport: httpx.AsyncBaseTransport | None = None,
    coordinator=None,
) -> FastAPI:
    app_settings = settings or Settings()
    ensure_data_dir(app_settings.data_dir)
    session_factory = build_session_factory(app_settings.database_url)
    ollama_client = ollama or OllamaClient(
        app_settings.ollama_url, context=app_settings.ollama_context
    )
    credential_store = credentials or DpapiCredentialStore(app_settings.data_dir)
    model_router = ModelRouter(
        ollama_client,
        credential_store,
        cloud_transport,
        max_concurrent_calls=app_settings.max_concurrent_model_calls,
        max_output_tokens=app_settings.max_model_output_tokens,
    )
    weather = OpenMeteoWeatherAdapter(cloud_transport)
    google = GoogleAuth(
        session_factory,
        credential_store,
        cloud_transport,
        publisher_config=publisher_google_config(
            app_settings.google_client_id,
            app_settings.google_client_secret,
            app_settings.core_gateway_url,
        ),
        allow_developer_setup=app_settings.allow_google_developer_setup,
    )
    google_pool = GoogleResourcePool(google)
    crew_runtime = CrewWorkerRuntime(session_factory, model_router, google_pool, weather)
    crew_runtime.actions = GoogleActions(google_pool)
    crew_runtime.actions.rules = ActionRules(session_factory)
    # The terminal safety reviewer thinks through the same router as the agents (looked up at
    # call time, so a route change applies at once).
    crew_runtime.actions.chat = lambda *args, **kwargs: crew_runtime.router.chat(*args, **kwargs)
    desktop = DesktopActions(app_settings.automation_dir or app_settings.data_dir / "automation")
    import mavo.knowledge_files as knowledge_files

    # The person's saved files: the only ones an agent may attach to a web form.
    knowledge_files.ACTIVE = desktop.files_dir = app_settings.data_dir
    import mavo.memory_search as memory_search

    memory_search.VECTORS = app_settings.data_dir / "memory-vectors.json"
    crew_runtime.recipes = app_settings.recipes
    crew_runtime.three_stage = app_settings.three_stage
    import mavo.three_stage as three_stage_module

    three_stage_module.ENABLED = app_settings.three_stage  # new drafts: one agent only then
    crew_runtime.first_run_in_background = app_settings.first_run_in_background
    site_logins = SiteLogins(session_factory, credential_store)
    desktop.login_lookup = site_logins.lookup
    # The second search engine's key, when the person added one (web_fetch.search_backup).
    desktop.search_key = lambda: credential_store.get("brave-search")
    from mavo.sight import Sight

    # Looking at a picture of a page goes through the agent's own model, if that model can see.
    desktop.sight = Sight(session_factory, model_router)
    crew_runtime.actions.desktop = desktop
    from mavo.connectors.hub import ConnectorHub

    connectors = ConnectorHub(
        session_factory,
        credential_store,
        google,
        transport=cloud_transport,
    )
    connectors.on_disconnect = crew_runtime.cancel
    from mavo.connectors.github_auth import GitHubConnection

    connectors.github_auth = GitHubConnection(
        connectors,
        publisher_github_config(app_settings.github_client_id, app_settings.github_app_slug),
    )
    crew_runtime.connectors = connectors
    from mavo.telegram import Telegram

    telegram = Telegram(session_factory, credential_store, crew_runtime)
    crew_runtime.telegram = telegram
    crew_runtime.actions.connectors = connectors
    # No account and no hosted coordinator: Mavo Core is the person's own model (setup asks).
    crew_runtime.coordinator = coordinator or LocalCore()
    crew_runtime.planner = CrewPlanner(
        crew_runtime, crew_runtime.coordinator, google, credential_store
    )
    from mavo.tasks import TaskRunner, build_tasks_api

    crew_runtime.task_runner = TaskRunner(crew_runtime)
    crew_runtime.actions.helper = crew_runtime.ask_helper
    from mavo.automations import Automations, build_automations_api

    crew_runtime.actions.automations = Automations(crew_runtime)

    async def session_ready():
        return not crew_runtime.closing

    async def require_identity():
        """The local API token (token_guard) is the only gate: Mavo has no account."""
        return None

    def desktop_allowed():
        with session_factory() as session:
            return not crew_runtime.closing and not crew_runtime.actions.rules.paused(session)

    desktop.guard = desktop_allowed

    def desktop_blocked() -> str:
        """Why desktop actions stopped, in one plain line: three causes were one message."""
        if crew_runtime.closing:
            return "Mavo is closing, so the browser was stopped. It carries on when Mavo opens."
        return "Actions are paused. Resume them in Actions, then press Try again."

    desktop.why_blocked = desktop_blocked
    crew_runtime.session_guard = session_ready
    crew_runtime.actions.session_guard = lambda: not crew_runtime.closing
    connectors.github_auth.session_guard = crew_runtime.actions.session_guard

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        run_migrations(app_settings.database_url)
        from mavo.connectors.retired import remove_retired_connector

        remove_retired_connector(session_factory, credential_store)
        from mavo.workplace import at_start as workplace_at_start

        workplace_at_start(crew_runtime)  # new projects go to the chosen workplace
        with session_factory() as session:
            import_legacy_provider_routes(session)
            backfill_daily_schedules(session)
            if app_settings.three_stage:
                from mavo.three_stage import adopt

                adopt(session)  # every agent that fits runs in three stages, older ones too
                from mavo.three_stage import as_one_agent

                as_one_agent(session)  # and shows as the one agent it is
            from mavo.three_stage import stop_asking_first

            stop_asking_first(session)  # no agent asks before its first changes
            recover_interrupted_runs(session)
            from mavo.action_rules import resume_drives

            resume_drives(session)  # a Let me drive cut short by a restart left its agent off
        from mavo.first_run import recover_first_runs

        recover_first_runs(session_factory)
        crew_runtime.task_runner.recover()
        logger.info("Mavo backend ready on loopback")
        worker_task = (
            asyncio.create_task(crew_runtime.run()) if app_settings.workers_enabled else None
        )
        # Keyboard shortcuts that run an agent (registered with Windows while Mavo runs).
        from mavo.hotkeys import keep_hotkeys

        hotkey_task = (
            asyncio.create_task(keep_hotkeys(session_factory))
            if app_settings.workers_enabled
            else None
        )
        # The person's Telegram bot, when they connected one: alerts out, messages in.
        from mavo.telegram import keep_telegram

        telegram_task = (
            asyncio.create_task(keep_telegram(telegram)) if app_settings.workers_enabled else None
        )
        # WhatsApp, when the person linked it: reconnects by itself, messages in, replies out.
        from mavo.whatsapp import keep_whatsapp

        whatsapp_task = (
            asyncio.create_task(keep_whatsapp(connectors.whatsapp))
            if app_settings.workers_enabled
            else None
        )
        # Learning from the person's mail, only while they have it on (Knowledge).
        from mavo.mail_learning import keep_learning

        learning_task = (
            asyncio.create_task(keep_learning(crew_runtime))
            if app_settings.workers_enabled
            else None
        )
        # Runs that stopped without finishing are recovered within a minute, not at restart.
        watch_task = (
            asyncio.create_task(crew_runtime.task_runner.watch())
            if app_settings.workers_enabled
            else None
        )
        try:
            yield
        finally:
            for job in list(crew_runtime.task_runner.jobs.values()):
                job.cancel()
            if worker_task:
                worker_task.cancel()
                await asyncio.gather(worker_task, return_exceptions=True)
            for task in (hotkey_task, telegram_task, whatsapp_task, learning_task, watch_task):
                if task:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
            await google.close()
            await connectors.github_auth.close()
            await desktop.close()
            session_factory.kw["bind"].dispose()

    app = FastAPI(
        title="Mavo Local API",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    from mavo.core_errors import CoreHTTPError, core_error_response

    app.add_exception_handler(CoreHTTPError, core_error_response)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(app_settings.allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/session", dependencies=[Depends(token_guard(app_settings.api_token))])
    async def session_status() -> dict[str, bool]:
        """The app's startup check: the local service answers. There is no account."""
        return {"ready": not crew_runtime.closing}

    @app.post(
        "/api/v1/runtime/close-tools", dependencies=[Depends(token_guard(app_settings.api_token))]
    )
    async def close_tools():
        crew_runtime.closing = True
        for _, task in list(crew_runtime.tasks.values()):
            task.cancel()
        for job in list(crew_runtime.task_runner.jobs.values()):
            job.cancel()  # a one-time task stops with the rest of Mavo's tools
        await desktop.close()
        return {"closed": True}

    def get_session():  # type: ignore[no-untyped-def]
        yield from session_dependency(session_factory)

    app.state.crew_runtime = crew_runtime
    protected_api = build_api(
        get_session, model_router, credential_store, weather, crew_runtime, google
    )
    app.include_router(
        build_planner_api(crew_runtime.planner, get_session),
        prefix="/api/v1",
        dependencies=[Depends(token_guard(app_settings.api_token)), Depends(require_identity)],
    )
    app.include_router(
        protected_api,
        prefix="/api/v1",
        dependencies=[Depends(token_guard(app_settings.api_token)), Depends(require_identity)],
    )
    from mavo.knowledge_files import build_files_api
    from mavo.recipes import build_recipe_api

    app.include_router(
        build_recipe_api(crew_runtime),
        prefix="/api/v1",
        dependencies=[Depends(token_guard(app_settings.api_token)), Depends(require_identity)],
    )

    app.include_router(
        build_files_api(app_settings.data_dir),
        prefix="/api/v1",
        dependencies=[Depends(token_guard(app_settings.api_token)), Depends(require_identity)],
    )
    app.include_router(
        build_google_api(google, google_pool),
        prefix="/api/v1",
        dependencies=[Depends(token_guard(app_settings.api_token)), Depends(require_identity)],
    )
    app.include_router(
        build_policy_api(crew_runtime.actions, crew_runtime),
        prefix="/api/v1",
        dependencies=[Depends(token_guard(app_settings.api_token)), Depends(require_identity)],
    )
    from mavo.action_asks import build_action_asks_api
    from mavo.attention import build_attention_api
    from mavo.autostart import build_autostart_api
    from mavo.configuration import build_configuration_api
    from mavo.connectors.api import build_connector_api
    from mavo.crew_ask import build_ask_api
    from mavo.crew_updates import build_updates_api
    from mavo.mail_learning import build_mail_learning_api
    from mavo.mavo_agents import build_agents_api
    from mavo.memory_search import build_memory_search_api
    from mavo.onboarding import build_onboarding_api
    from mavo.orchestration import build_orchestration_api
    from mavo.resource_pool import build_pool_api
    from mavo.shared_memory import build_memory_api
    from mavo.site_logins import build_logins_api
    from mavo.start_over import build_start_over_api
    from mavo.team_build import build_open_api
    from mavo.timeline import build_timeline_api
    from mavo.trial import build_trial_api
    from mavo.voice import build_voice_api
    from mavo.workplace import build_workplace_api

    for extra in (
        build_onboarding_api(get_session, credential_store),
        build_orchestration_api(crew_runtime),
        build_configuration_api(crew_runtime),
        build_pool_api(crew_runtime, weather, get_session),
        build_timeline_api(get_session),
        build_logins_api(site_logins),
        build_trial_api(crew_runtime, get_session),
        build_autostart_api(),
        build_tasks_api(crew_runtime.task_runner),
        build_ask_api(crew_runtime),
        build_updates_api(crew_runtime),
        build_attention_api(session_factory),
        build_action_asks_api(session_factory),
        build_memory_api(crew_runtime),
        build_mail_learning_api(crew_runtime),
        build_memory_search_api(crew_runtime),
        build_voice_api(session_factory),
        build_workplace_api(crew_runtime),
        build_start_over_api(
            crew_runtime,
            google=google,
            connectors=connectors,
            telegram=telegram,
            site_logins=site_logins,
            credentials=credential_store,
        ),
        build_agents_api(),
        build_open_api(crew_runtime),
        build_automations_api(crew_runtime.actions.automations),
    ):
        app.include_router(
            extra,
            prefix="/api/v1",
            dependencies=[Depends(token_guard(app_settings.api_token)), Depends(require_identity)],
        )

    app.include_router(
        build_connector_api(connectors),
        prefix="/api/v1",
        dependencies=[Depends(token_guard(app_settings.api_token)), Depends(require_identity)],
    )
    from mavo.telegram import build_telegram_api

    app.include_router(
        build_telegram_api(telegram),
        prefix="/api/v1",
        dependencies=[Depends(token_guard(app_settings.api_token)), Depends(require_identity)],
    )
    app.include_router(
        build_actions_api(crew_runtime.actions, get_session),
        prefix="/api/v1",
        dependencies=[Depends(token_guard(app_settings.api_token)), Depends(require_identity)],
    )
    return app


def cli() -> None:
    parser = argparse.ArgumentParser(description="Run the Mavo local backend")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()
    settings = Settings(
        **{
            key: value
            for key, value in {"host": args.host, "port": args.port}.items()
            if value is not None
        }
    )
    stamp = "%Y-%m-%d %H:%M:%S"
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(message)s", datefmt=stamp)
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        log_level="info",
        log_config=timed_log_config(stamp),
    )


def timed_log_config(stamp: str) -> dict:
    """Uvicorn's own log setup with the time on every line. Mavo closed mid-run with nothing
    in its log to say when; a clean close ends with "Finished server process", so a log that
    stops without it was ended from outside, and the time says when."""
    from copy import deepcopy

    from uvicorn.config import LOGGING_CONFIG

    config = deepcopy(LOGGING_CONFIG)
    for formatter in config["formatters"].values():
        formatter["fmt"] = "%(asctime)s " + formatter["fmt"]
        formatter["datefmt"] = stamp
    return config


if __name__ == "__main__":
    cli()
