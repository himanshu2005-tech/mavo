import asyncio

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from mavo.connectors.actions import repository_name
from mavo.connectors.catalog import ConnectorAccess
from mavo.connectors.hub import ConnectorError
from mavo.resources.feed_catalog import FEEDS


class GitHubConnect(ConnectorAccess):
    model_config = ConfigDict(extra="forbid")
    token: SecretStr = Field(min_length=10, max_length=512)
    repositories: list[str] = Field(min_length=1, max_length=10)

    @field_validator("repositories")
    @classmethod
    def repositories_valid(cls, values):
        return list(dict.fromkeys(repository_name(v.strip()) for v in values))


class FeedConnect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sources: list[str] = Field(max_length=len(FEEDS))

    @field_validator("sources")
    @classmethod
    def known_sources(cls, values):
        if any(value not in FEEDS for value in values):
            raise ValueError("Choose supported public feeds")
        return list(dict.fromkeys(values))


class GitHubSelection(ConnectorAccess):
    model_config = ConfigDict(extra="forbid")
    repositories: list[str] = Field(min_length=1, max_length=10)

    @field_validator("repositories")
    @classmethod
    def known_repositories(cls, values):
        return list(dict.fromkeys(repository_name(v) for v in values))


class GitHubStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    simple: bool = False


def build_connector_api(hub):
    router = APIRouter()

    @router.get("/connectors")
    def listing():
        from mavo.mcp_connectors import SERVERS

        return [
            hub.status(provider) for provider in ("google", "github", "feeds", *SERVERS, "whatsapp")
        ]

    # Notion, Slack (MCP): sign in with OAuth 2.0 in the browser; Connect shows progress.
    sign_ins: dict = {}

    @router.post("/connectors/mcp/{key}/connect")
    async def mcp_connect(key: str):
        from mavo.mcp_connectors import SERVERS, McpError

        if key not in SERVERS:
            raise HTTPException(404, "Unknown connector")
        server = SERVERS[key]

        if server.client_id_env and not hub.mcp.client_id(key):
            raise HTTPException(409, f"{server.name} needs a {server.name} app's client ID first.")
        running = sign_ins.get(key)
        if running and not running.done():
            return hub.status(key)

        async def sign_in():
            try:
                await hub.mcp.connect(key)
            except McpError:
                pass  # said in the status (its error), for Connect to show

        sign_ins[key] = asyncio.create_task(sign_in())
        await asyncio.sleep(0.2)
        return hub.status(key)

    class ClientId(BaseModel):
        model_config = ConfigDict(extra="forbid")
        client_id: str = Field(default="", max_length=120)

    @router.put("/connectors/mcp/{key}/client")
    def mcp_client(key: str, payload: ClientId):
        """Advanced: the client ID of a company's own app (Slack has no self-registration)."""
        from mavo.mcp_connectors import SERVERS, McpError

        if key not in SERVERS:
            raise HTTPException(404, "Unknown connector")
        try:
            hub.mcp.set_client_id(key, payload.client_id)
        except McpError as exc:
            raise HTTPException(400, str(exc)) from exc
        return hub.status(key)

    @router.delete("/connectors/mcp/{key}", status_code=204)
    async def mcp_disconnect(key: str):
        from mavo.mcp_connectors import SERVERS

        if key not in SERVERS:
            raise HTTPException(404, "Unknown connector")
        task = sign_ins.pop(key, None)
        if task and not task.done():
            task.cancel()
        hub.mcp.disconnect(key)
        if hub.on_disconnect:
            for crew_id in crews_using(key):
                hub.on_disconnect(crew_id)
        return Response(status_code=204)

    def crews_using(key):
        from mavo.database import CrewInstance

        with hub.factory() as session:
            return [
                c.id
                for c in session.query(CrewInstance).all()
                if any(p.startswith(key + ":") for p in c.permissions or [])
            ]

    # WhatsApp: Connect starts the link and shows a QR code to scan with the phone, once.
    @router.post("/connectors/whatsapp/connect")
    async def whatsapp_connect():
        from mavo.whatsapp import WhatsAppError

        try:
            await hub.whatsapp.start()
        except WhatsAppError as exc:
            raise HTTPException(409, str(exc)) from exc
        for _ in range(30):  # a moment for the QR code (or the reconnect) to arrive
            if hub.whatsapp.state != "starting":
                break
            await asyncio.sleep(0.2)
        return hub.status("whatsapp")

    @router.delete("/connectors/whatsapp", status_code=204)
    async def whatsapp_disconnect():
        await hub.whatsapp.disconnect()
        if hub.on_disconnect:
            for crew_id in crews_using("whatsapp"):
                hub.on_disconnect(crew_id)
        return Response(status_code=204)

    @router.post("/connectors/feeds/connect")
    def feeds(payload: FeedConnect):
        hub.feeds.configure(payload.sources, hub.on_disconnect)
        return hub.status("feeds")

    @router.post("/connectors/github/connect")
    async def github(payload: GitHubConnect):
        try:
            await hub.connect_github(
                payload.token.get_secret_value(),
                payload.repositories,
                payload.connector_capabilities,
            )
            return hub.status("github")
        except ConnectorError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.get("/connectors/github/auth")
    def github_auth_status():
        return hub.github_auth.status()

    @router.post("/connectors/github/start")
    async def github_start(payload: GitHubStart | None = None):
        try:
            return await hub.github_auth.start(simple=payload.simple if payload else False)
        except ConnectorError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post("/connectors/github/revoke")
    async def github_revoke():
        return await hub.revoke_github()

    @router.post("/connectors/github/revocation/confirm")
    def github_revoke_confirm():
        from mavo.connection_revocation import save_receipt

        if hub.status("github")["connected"]:
            raise HTTPException(409, "GitHub is connected; revoke access first")
        return save_receipt(
            hub.factory,
            "github",
            False,
            "Disconnected. You confirmed that Mavo's GitHub authorization was revoked.",
            False,
        )

    @router.post("/connectors/github/cancel")
    async def github_cancel():
        await hub.github_auth.close()
        return hub.github_auth.status()

    @router.post("/connectors/github/review")
    async def github_review():
        try:
            return await hub.github_auth.review()
        except ConnectorError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post("/connectors/github/repositories")
    async def github_repositories():
        try:
            return await hub.github_auth.reload()
        except ConnectorError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post("/connectors/github/authorize")
    async def github_authorize(payload: GitHubSelection):
        try:
            return await hub.github_auth.finish(
                payload.repositories, payload.connector_capabilities
            )
        except ConnectorError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.delete("/connectors/{provider}", status_code=204)
    async def disconnect(provider: str):
        if provider not in {"github", "feeds"}:
            raise HTTPException(404, "Unknown connector")
        await hub.disconnect(provider)

    @router.get("/connectors/{provider}/{resource}")
    async def read(provider: str, resource: str):
        if provider not in {"github", "feeds"}:
            raise HTTPException(404, "Unknown connector")
        try:
            return await hub.read(provider, resource)
        except ConnectorError as exc:
            raise HTTPException(409, str(exc)) from exc

    return router
