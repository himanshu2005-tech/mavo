from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass

import httpx

from mavo.credentials import CredentialStore
from mavo.ollama import OllamaClient, OllamaUnavailable
from mavo.runtime_activity import ActivityFeed
from mavo.schemas import ModelInfo, ProviderId, ProviderStatus

logger = logging.getLogger(__name__)


def too_slow(name: str) -> str:
    """A reply that took longer than Mavo waits: the service was reached, so not "not reachable"
    (a long Notion step was reported that way, and the person thought AIRouter was down)."""
    return f"{name} took too long to answer. Try again, or choose a faster model for this step."


class ModelProviderError(RuntimeError):
    pass


class ReplyCutOff(ModelProviderError):
    """The answer ran past the output limit: retried once with more room."""


# Room for one reply. A short answer needs little; a whole file written by the build team does
# not fit in 4096 tokens: a Pomodoro timer's index.html was cut off mid-line at 14,000 characters.
# Set for the duration of a call that writes files (team_build), and read here.
LONG_REPLY: ContextVar[bool] = ContextVar("long_reply", default=False)
BEFORE_DISPATCH: ContextVar[Callable[[], None] | None] = ContextVar(
    "model_dispatch_guard", default=None
)
OUTPUT_CEILING: ContextVar[int] = ContextVar("model_output_ceiling", default=16000)
WORKER_SCHEMA: ContextVar[dict | None] = ContextVar("worker_checkpoint_schema", default=None)


def reply_tokens() -> int:
    return min(16000 if LONG_REPLY.get() else 4096, OUTPUT_CEILING.get())


def reply_seconds() -> float:
    return 300.0 if LONG_REPLY.get() else 120.0


# A provider's answer that its account has run out of credit (AIRouter: 402, "Insufficient
# credits"); such a model is set aside for SPENT_FOR seconds while another can do the work.
OUT_OF_CREDIT = re.compile(r"\(402\)|insufficient credit|out of credit|credit balance is too low", re.I)
SPENT_FOR = 1800.0


@dataclass(frozen=True)
class ProviderDefinition:
    id: ProviderId
    name: str
    base_url: str


def airouter_url() -> str:
    """AIRouter's address. For testing only, MAVO_AIROUTER_URL points it at the AIRouter stand-in
    on this computer (scripts/airouter-standin.py: answered by Claude, so tests spend no AIRouter
    credit). Only an address on this computer is taken; anything else is ignored."""
    import os

    url = os.environ.get("MAVO_AIROUTER_URL", "").strip().rstrip("/")
    if re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):\d{2,5}(?:/[\w/-]*)?", url):
        logging.getLogger(__name__).warning("Test mode: AIRouter calls go to the stand-in at %s", url)
        return url
    return "https://api.airouter.in/v1"


# OpenAI model ids that are not for conversation, left out of the list to pick from.
NOT_CHAT = re.compile(
    r"embedding|whisper|tts|dall-e|gpt-image|image|audio|realtime|transcribe|moderation"
    r"|davinci|babbage|^sora|search-preview|computer-use",
    re.IGNORECASE,
)

PROVIDERS: dict[ProviderId, ProviderDefinition] = {
    "openai": ProviderDefinition("openai", "OpenAI", "https://api.openai.com/v1"),
    "anthropic": ProviderDefinition("anthropic", "Anthropic", "https://api.anthropic.com/v1"),
    "openrouter": ProviderDefinition("openrouter", "OpenRouter", "https://openrouter.ai/api/v1"),
    "airouter": ProviderDefinition("airouter", "AIRouter", airouter_url()),
}


def provider_error(data: object, name: str, credential: str) -> None:
    """An error the provider sent in place of a reply (a 200 with {"error": ...}, or inside a
    stream when credits run out mid-reply), raised in its own words: it was read as "returned
    no text", which said nothing of why."""
    error = data.get("error") if isinstance(data, dict) else None
    if not error:
        return
    message = error.get("message") if isinstance(error, dict) else error
    said = str(message or "an error").replace(credential, "[redacted]")[:300]
    raise ModelProviderError(f"{name} could not answer: {said}")


class ModelRouter:
    def __init__(
        self,
        ollama: OllamaClient,
        credentials: CredentialStore,
        transport: httpx.AsyncBaseTransport | None = None,
        *,
        max_concurrent_calls: int = 4,
        max_output_tokens: int = 16000,
    ) -> None:
        self.ollama = ollama
        self.credentials = credentials
        self.transport = transport
        self.activity = ActivityFeed()
        self.slots = asyncio.Semaphore(max(1, min(16, max_concurrent_calls)))
        self.max_output_tokens = max(256, min(16000, max_output_tokens))
        self.spent: dict[str, float] = {}

    async def statuses(self, defaults: dict[str, str]) -> list[ProviderStatus]:
        ollama_status = await self.ollama.status()
        cloud_statuses = await asyncio.gather(
            *(self.cloud_status(provider, defaults.get(provider)) for provider in PROVIDERS)
        )
        return [ollama_status, *cloud_statuses]

    async def cloud_status(self, provider: ProviderId, default_model: str | None) -> ProviderStatus:
        definition = PROVIDERS[provider]
        credential = self.credentials.get(provider)
        if not credential:
            return ProviderStatus(
                id=provider,
                name=definition.name,
                configured=False,
                connected=False,
                url=definition.base_url,
                default_model=default_model,
            )
        try:
            models = await self._cloud_models(provider, credential)
            return ProviderStatus(
                id=provider,
                name=definition.name,
                configured=True,
                connected=True,
                url=definition.base_url,
                models=models,
                default_model=default_model,
            )
        except ModelProviderError as exc:
            return ProviderStatus(
                id=provider,
                name=definition.name,
                configured=True,
                connected=False,
                url=definition.base_url,
                default_model=default_model,
                error=str(exc),
            )

    async def chat(
        self,
        provider: ProviderId,
        model: str,
        messages: list[dict[str, str]],
        system: str,
        credential_id: str | None = None,
    ) -> str:
        async with self.slots:
            # Waiting for capacity is not permission to send a now-revoked prompt later.
            if guard := BEFORE_DISPATCH.get():
                guard()
            token = OUTPUT_CEILING.set(self.max_output_tokens)
            try:
                with self.activity.model_call(provider, model, credential_id):
                    for wait in (2.0, 6.0, None):
                        try:
                            return await self._chat(
                                provider, model, messages, system, credential_id
                            )
                        except ModelProviderError as exc:
                            cause = exc.__cause__
                            # A dropped or refused connection (never a slow reply, a refusal or
                            # an answer): one lost connection failed a whole GATE task's Notion
                            # step. Tried again shortly, twice, then reported as before.
                            if wait is None or not str(exc).endswith("is not reachable"):
                                raise
                            logger.warning(
                                "%s connection failed (%s: %s); trying again in %.0fs",
                                provider,
                                type(cause).__name__,
                                str(cause)[:160],
                                wait,
                            )
                            await asyncio.sleep(wait)
            except ModelProviderError as exc:
                if OUT_OF_CREDIT.search(str(exc)):
                    self.spent[credential_id or provider] = time.monotonic()
                raise
            finally:
                OUTPUT_CEILING.reset(token)

    def out_of_credit(self, provider: str, credential_id: str | None) -> bool:
        """This model's account said it is out of credit in the last half hour: work is given
        to another model meanwhile (planner.working_routes), and tried here again after."""
        at = self.spent.get(credential_id or provider)
        return at is not None and time.monotonic() - at < SPENT_FOR

    async def _chat(
        self,
        provider: ProviderId,
        model: str,
        messages: list[dict[str, str]],
        system: str,
        credential_id: str | None = None,
    ) -> str:
        if provider == "ollama":
            try:
                return await self.ollama.chat(
                    model, [{"role": "system", "content": system}, *messages]
                )
            except OllamaUnavailable as exc:
                raise ModelProviderError(str(exc)) from exc

        credential = self.credentials.get(credential_id or provider)
        if not credential:
            raise ModelProviderError(f"Configure {PROVIDERS[provider].name} before using it")
        try:
            if provider == "openai":
                return await self._openai_chat(credential, model, messages, system)
            if provider == "anthropic":
                return await self._anthropic_chat(credential, model, messages, system)
            return await self._compatible_chat(provider, credential, model, messages, system)
        except (AttributeError, IndexError, TypeError) as exc:
            raise ModelProviderError(f"{PROVIDERS[provider].name} returned invalid data") from exc

    async def can_see(
        self, provider: ProviderId, model: str, credential_id: str | None = None
    ) -> bool:
        """Does this model take pictures? From the provider's own model list (AIRouter tags a
        model "vision", OpenRouter lists "image" among its inputs), asked once a day. OpenAI and
        Anthropic chat models all do; a local Ollama model is not sent pictures."""
        if provider in {"openai", "anthropic"}:
            return True
        if provider not in {"airouter", "openrouter"}:
            return False
        import time

        cache = self.__dict__.setdefault("_sight", {})
        held = cache.get(provider)
        if not held or time.monotonic() - held[0] > 86400:
            credential = self.credentials.get(credential_id or provider)
            if not credential:
                return False
            try:
                async with httpx.AsyncClient(
                    base_url=PROVIDERS[provider].base_url,
                    headers=self._headers(provider, credential),
                    timeout=10.0,
                    transport=self.transport,
                ) as client:
                    response = await client.get("/models")
                    response.raise_for_status()
                    items = response.json().get("data", [])
            except (httpx.HTTPError, ValueError, AttributeError):
                # Unreachable: no, and asked again in five minutes, not on every read.
                cache[provider] = (time.monotonic() - 86400 + 300, set())
                return False
            seeing = {
                item["id"]
                for item in items
                if isinstance(item, dict)
                and isinstance(item.get("id"), str)
                and (
                    "vision" in (item.get("tags") or [])
                    or "image" in ((item.get("architecture") or {}).get("input_modalities") or [])
                )
            }
            held = cache[provider] = (time.monotonic(), seeing)
        return model in held[1]

    async def see(
        self,
        provider: ProviderId,
        model: str,
        picture: bytes,
        question: str,
        system: str,
        credential_id: str | None = None,
    ) -> str:
        """One picture (a JPEG) and one question, one short answer in words. The conversation
        that asked stays text: the picture is sent once, here, and never again."""
        import base64

        data = base64.b64encode(picture).decode("ascii")
        async with self.slots:
            if guard := BEFORE_DISPATCH.get():
                guard()
            credential = self.credentials.get(credential_id or provider)
            if provider == "ollama" or not credential:
                raise ModelProviderError("This agent's model cannot be sent pictures")
            name = PROVIDERS[provider].name
            with self.activity.model_call(provider, model, credential_id):
                try:
                    if provider == "openai":
                        reply = await self._post(
                            "openai",
                            credential,
                            "/responses",
                            {
                                "model": model,
                                "instructions": system,
                                "store": False,
                                "max_output_tokens": 1500,
                                "input": [
                                    {
                                        "role": "user",
                                        "content": [
                                            {"type": "input_text", "text": question},
                                            {
                                                "type": "input_image",
                                                "image_url": f"data:image/jpeg;base64,{data}",
                                            },
                                        ],
                                    }
                                ],
                            },
                        )
                        text = "".join(
                            c.get("text", "")
                            for o in reply.get("output", [])
                            if isinstance(o, dict) and o.get("type") == "message"
                            for c in o.get("content", [])
                            if isinstance(c, dict) and c.get("type") == "output_text"
                        )
                    elif provider == "anthropic":
                        reply = await self._post(
                            "anthropic",
                            credential,
                            "/messages",
                            {
                                "model": model,
                                "system": system,
                                "max_tokens": 1500,
                                "messages": [
                                    {
                                        "role": "user",
                                        "content": [
                                            {
                                                "type": "image",
                                                "source": {
                                                    "type": "base64",
                                                    "media_type": "image/jpeg",
                                                    "data": data,
                                                },
                                            },
                                            {"type": "text", "text": question},
                                        ],
                                    }
                                ],
                            },
                        )
                        text = "".join(
                            i.get("text", "")
                            for i in reply.get("content", [])
                            if isinstance(i, dict) and i.get("type") == "text"
                        )
                    else:
                        payload = {
                            "model": model,
                            "max_tokens": 1500,
                            "reasoning": {"effort": "low"},
                            "messages": [
                                {"role": "system", "content": system},
                                {
                                    "role": "user",
                                    "content": [
                                        {"type": "text", "text": question},
                                        {
                                            "type": "image_url",
                                            "image_url": {"url": f"data:image/jpeg;base64,{data}"},
                                        },
                                    ],
                                },
                            ],
                        }
                        reply = await self._post(provider, credential, "/chat/completions", payload)
                        provider_error(reply, name, credential)
                        choices = reply.get("choices") or [{}]
                        text = (choices[0].get("message") or {}).get("content") or ""
                except (AttributeError, IndexError, TypeError) as exc:
                    raise ModelProviderError(f"{name} returned invalid data") from exc
            return self._require_text(text, name)

    async def models_for(self, provider: ProviderId, credential: str) -> list[ModelInfo]:
        """The models a person can pick for chat with this key: the service's whole list, less
        what can't hold a conversation (OpenAI also lists embedding, image, audio and moderation
        models), newest names first within each family by plain sort."""
        models = await self._cloud_models(provider, credential)
        if provider == "openai":
            models = [m for m in models if not NOT_CHAT.search(m.name)]
        return models

    async def _cloud_models(self, provider: ProviderId, credential: str) -> list[ModelInfo]:
        definition = PROVIDERS[provider]
        headers = self._headers(provider, credential)
        try:
            async with httpx.AsyncClient(
                base_url=definition.base_url,
                headers=headers,
                timeout=10.0,
                transport=self.transport,
            ) as client:
                # Anthropic pages its list (20 by default); one page of all of them.
                response = await client.get(
                    "/models", params={"limit": 1000} if provider == "anthropic" else None
                )
                response.raise_for_status()
                items = response.json().get("data", [])
                models = [
                    ModelInfo(name=item["id"])
                    for item in items
                    if isinstance(item, dict) and isinstance(item.get("id"), str)
                ]
                return sorted(models, key=lambda item: item.name)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in {401, 403}:
                raise ModelProviderError("The saved API key was rejected") from exc
            raise ModelProviderError(f"{definition.name} model discovery failed") from exc
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise ModelProviderError(f"{definition.name} is not reachable") from exc

    @staticmethod
    def _headers(provider: ProviderId, credential: str) -> dict[str, str]:
        if provider == "anthropic":
            return {"x-api-key": credential, "anthropic-version": "2023-06-01"}
        return {"Authorization": f"Bearer {credential}"}

    async def _openai_chat(
        self, credential: str, model: str, messages: list[dict[str, str]], system: str
    ) -> str:
        payload = {
            "model": model,
            "instructions": system,
            "input": messages,
            "store": False,
            "max_output_tokens": reply_tokens(),
        }
        data = await self._post("openai", credential, "/responses", payload)
        text_parts = [
            content.get("text", "")
            for output in data.get("output", [])
            if isinstance(output, dict) and output.get("type") == "message"
            for content in output.get("content", [])
            if isinstance(content, dict) and content.get("type") == "output_text"
        ]
        return self._require_text("".join(text_parts), "OpenAI")

    async def _anthropic_chat(
        self, credential: str, model: str, messages: list[dict[str, str]], system: str
    ) -> str:
        payload = {
            "model": model,
            "system": system,
            "messages": messages,
            "max_tokens": reply_tokens(),
        }
        data = await self._post("anthropic", credential, "/messages", payload)
        text_parts = [
            item.get("text", "")
            for item in data.get("content", [])
            if isinstance(item, dict) and item.get("type") == "text"
        ]
        return self._require_text("".join(text_parts), "Anthropic")

    async def _compatible_chat(
        self,
        provider: ProviderId,
        credential: str,
        model: str,
        messages: list[dict[str, str]],
        system: str,
    ) -> str:
        payload = {
            "model": model,
            "max_tokens": reply_tokens(),
            "messages": [{"role": "system", "content": system}, *messages],
        }
        if WORKER_SCHEMA.get() is not None:
            payload["response_format"] = {"type": "json_object"}
        if provider in {"airouter", "openrouter"}:
            # Thinking models (DeepSeek V4 Flash) spent all 16,000 tokens of a Coder's reply
            # thinking and wrote nothing. Low effort: 1,024 tokens of thought, then the answer.
            payload["reasoning"] = {"effort": "low"}
        try:
            text = await self._compatible_reply(provider, credential, payload)
            if text is not None and not str(text).strip():
                # A blank reply with no thinking either: a provider hiccup. Once more before
                # it fails a step ("AIRouter returned no text" stopped a whole build).
                text = await self._compatible_reply(provider, credential, payload)
                if text is not None and not str(text).strip():
                    raise ModelProviderError(
                        f"{PROVIDERS[provider].name} sent an empty reply twice. Try again; if it "
                        f"keeps happening, check your {PROVIDERS[provider].name} balance."
                    )
        except ReplyCutOff:
            text = None  # retried below with the room of a long reply
        if text is None:
            if WORKER_SCHEMA.get() is not None:
                # A thinking model spent its reply thinking, or the answer was cut off: once
                # more, with room and a nudge to think briefly, before anything is reported.
                again = {
                    **payload,
                    "max_tokens": max(reply_tokens(), 16000),
                    "messages": [
                        {
                            "role": "system",
                            "content": system + "\n\nThink briefly, then write the JSON answer.",
                        },
                        *messages,
                    ],
                }
                room = LONG_REPLY.set(True)
                try:
                    text = await self._compatible_reply(provider, credential, again)
                except ReplyCutOff:
                    text = None
                finally:
                    LONG_REPLY.reset(room)
                if text is None:
                    raise ModelProviderError(
                        "The model wrote no answer twice (it used its reply thinking). Try a "
                        "model that is not a thinking model."
                    )
                return self._require_text(text, PROVIDERS[provider].name)
            # It thought until the reply ran out (a writer given three research sources) and the
            # task step failed. Once more, with the room and time of a long reply and a nudge to
            # think briefly.
            again = {
                **payload,
                "max_tokens": max(reply_tokens(), 16000),
                "messages": [
                    {
                        "role": "system",
                        "content": system + "\n\nThink briefly, then write the complete answer: "
                        "the answer is what counts.",
                    },
                    *messages,
                ],
            }
            room = LONG_REPLY.set(True)
            try:
                text = await self._compatible_reply(provider, credential, again)
            finally:
                LONG_REPLY.reset(room)
            if text is None:
                raise ModelProviderError(
                    f"The model on {PROVIDERS[provider].name} used its whole reply thinking and "
                    "wrote no answer, twice. Try again, or choose a model that is not a thinking "
                    "model."
                )
        return self._require_text(text, PROVIDERS[provider].name)

    async def _compatible_reply(self, provider, credential, payload) -> str | None:
        """The reply's text; None when the model wrote only thinking."""
        from mavo.reply_stream import LIVE

        emit = LIVE.get()
        if emit and WORKER_SCHEMA.get() is None:
            return await self._compatible_stream(provider, credential, payload, emit)
        data = await self._post(provider, credential, "/chat/completions", payload)
        provider_error(data, PROVIDERS[provider].name, credential)
        choices = data.get("choices", [])
        if choices and str(choices[0].get("finish_reason") or "").replace("_", "-") == (
            "content-filter"
        ):
            # The provider's own filter stopped the reply part-way: on AIRouter, Claude Haiku's
            # was cut in the middle of plain CSS, again and again, so asking again only spends.
            raise ModelProviderError(
                f"{PROVIDERS[provider].name}'s content filter stopped {payload.get('model')} "
                "part-way through its answer (a false alarm on ordinary work). Choose another "
                "model for this in Settings, Models, then press Try again."
            )
        if (
            WORKER_SCHEMA.get() is not None
            and choices
            and choices[0].get("finish_reason") == "length"
        ):
            raise ReplyCutOff(
                "The work checkpoint was cut off at the output token limit. "
                "Use a shorter digest or refine the task."
            )
        message = choices[0].get("message", {}) if choices else {}
        text = message.get("content") or ""
        if not str(text).strip():
            # What came back instead of words, so an empty reply can be explained afterwards
            # (one stopped a build, and nothing said why). Never the text or the key.
            logger.warning(
                "Empty reply from %s: finish=%s fields=%s usage=%s",
                PROVIDERS[provider].name,
                choices[0].get("finish_reason") if choices else "no choices",
                sorted(message) if isinstance(message, dict) else type(message).__name__,
                data.get("usage"),
            )
        if not str(text).strip() and (message.get("reasoning") or message.get("reasoning_content")):
            return None
        return text

    async def _compatible_stream(self, provider, credential, payload, emit) -> str | None:
        """The chat's planning reply, streamed: its "reply" text goes to the chat as it is
        written (reply_stream). Same result and errors as the plain request."""
        from mavo.reply_stream import Relay

        definition = PROVIDERS[provider]
        relay, thought = Relay(emit), False
        try:
            async with httpx.AsyncClient(
                base_url=definition.base_url,
                headers=self._headers(provider, credential),
                timeout=reply_seconds(),
                transport=self.transport,
            ) as client:
                async with client.stream(
                    "POST", "/chat/completions", json={**payload, "stream": True}
                ) as response:
                    if response.status_code >= 400:
                        await response.aread()
                        response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except ValueError:
                            continue
                        provider_error(chunk, definition.name, credential)
                        try:
                            choice = (chunk.get("choices") or [{}])[0]
                        except (AttributeError, IndexError):
                            continue
                        delta = choice.get("delta") or {}
                        thought |= bool(delta.get("reasoning") or delta.get("reasoning_content"))
                        if delta.get("content"):
                            relay.feed(delta["content"])
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in {401, 403}:
                raise ModelProviderError("The provider rejected the saved API key") from exc
            raise ModelProviderError(
                f"{definition.name} could not complete the request ({exc.response.status_code})"
            ) from exc
        except httpx.TimeoutException as exc:
            raise ModelProviderError(too_slow(definition.name)) from exc
        except httpx.HTTPError as exc:
            raise ModelProviderError(f"{definition.name} is not reachable") from exc
        if not relay.raw.strip() and thought:
            return None
        return relay.raw

    async def _post(
        self, provider: ProviderId, credential: str, path: str, payload: dict[str, object]
    ) -> dict[str, object]:
        definition = PROVIDERS[provider]
        try:
            async with httpx.AsyncClient(
                base_url=definition.base_url,
                headers=self._headers(provider, credential),
                timeout=reply_seconds(),
                transport=self.transport,
            ) as client:
                response = await client.post(path, json=payload)
                response.raise_for_status()
                result = response.json()
                if not isinstance(result, dict):
                    raise ModelProviderError(f"{definition.name} returned an invalid response")
                return result
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in {401, 403}:
                raise ModelProviderError("The provider rejected the saved API key") from exc
            detail = ""
            try:
                error = exc.response.json().get("error", {})
                message = error.get("message", "") if isinstance(error, dict) else ""
                if isinstance(message, str):
                    detail = ": " + message.replace(credential, "[redacted]")[:300]
            except (ValueError, AttributeError):
                pass
            raise ModelProviderError(
                f"{definition.name} could not complete the request "
                f"({exc.response.status_code}){detail}"
            ) from exc
        except httpx.TimeoutException as exc:
            raise ModelProviderError(too_slow(definition.name)) from exc
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise ModelProviderError(f"{definition.name} is not reachable") from exc

    @staticmethod
    def _require_text(value: object, provider_name: str) -> str:
        from mavo.thinking import without_thinking

        # Every provider, not only Ollama: a cloud thinking model leaked "</think>" into a plan.
        text = without_thinking(value) if isinstance(value, str) else ""
        if not text:
            raise ModelProviderError(f"{provider_name} returned no text")
        return text
