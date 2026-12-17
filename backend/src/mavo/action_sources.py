"""Reads the action loop gets beyond Google lookups and actions: the weather, Mavo's free public
data, the news feeds the person turned on, and the Google services without a filtered lookup
(Drive, Contacts, YouTube). Each runs in Mavo's own code, reads only, and keeps the switches the
person set in Resources. Without them a weekend-weather question had no action to answer it."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from mavo.resources.feed_catalog import FEEDS
from mavo.resources.open_data import SOURCES


class Forecast(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    place: str | None = Field(
        default=None,
        min_length=2,
        max_length=160,
        description="A city and country, such as 'Chennai, India'. Leave out for the person's "
        "own place, saved in Mavo.",
    )


class PublicData(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source: Literal[tuple(SOURCES)] = Field(  # type: ignore[valid-type]
        description="Which source; see the list above."
    )
    query: str = Field(min_length=1, max_length=300, description="What to look up.")
    to: str | None = Field(
        default=None, max_length=200, description="The second value some sources take."
    )


class Feed(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    feed: Literal[tuple(FEEDS)] = Field(  # type: ignore[valid-type]
        description="Which feed. Only the ones turned on in Mavo can be read."
    )
    words: str | None = Field(
        default=None, max_length=200, description="Keep only items with these words."
    )


class Listing(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    words: str | None = Field(
        default=None, max_length=200, description="Keep only items with these words."
    )


class Remind(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=4000, description="What the reminder says.")
    picture: str | None = Field(
        default=None,
        max_length=400,
        description="A picture to show with it: the path of a PNG or JPG in Mavo's workplace, "
        "such as a browser.screenshot. On Telegram it arrives as a photo.",
    )
    at: datetime | None = Field(
        default=None,
        description="When, in the person's local time, such as '2026-12-10T19:00'. Leave out "
        "to remind them now.",
    )


@dataclass(frozen=True)
class SourceRead:
    model: type[BaseModel]
    description: str
    run: Callable[..., Awaitable[object]]
    changes: bool = False  # Mavo's own change (a reminder): no account, no approval


class Unavailable(Exception):
    """A plain reason the read gave nothing (switched off, not connected): the model is told."""


def _kept(items: list, words: str | None, room: int = 40) -> list:
    if words:
        wanted = [w for w in words.lower().split() if w]
        items = [i for i in items if all(w in str(i).lower() for w in wanted)]
    return items[:room]


# The forecast's weather codes (WMO), in words: "weather_code": 45 told a model nothing.
SKY = {
    0: "clear", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle",
    57: "freezing drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
    66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow",
    77: "snow grains", 80: "light showers", 81: "showers", 82: "violent showers",
    85: "snow showers", 86: "heavy snow showers", 95: "thunderstorm",
    96: "thunderstorm with hail", 99: "thunderstorm with hail",
}
POSITION = {"latitude", "longitude", "accuracy_m", "id", "cached", "fetched_at", "provider"}


def in_words(value):
    """A forecast with its sky in words, and without where the person is."""
    if isinstance(value, dict):
        return {
            ("sky" if k == "weather_code" else k): (
                SKY.get(v, f"code {v}") if k == "weather_code" else in_words(v)
            )
            for k, v in value.items()
            if k not in POSITION
        }
    if isinstance(value, list):
        return [in_words(v) for v in value]
    return value


async def forecast(runner, args: Forecast):
    from mavo.resource_access import read_access

    with runner.factory() as session:
        allowed = read_access(session).weather
    adapter = getattr(runner.runtime, "weather", None)
    if not allowed or adapter is None:
        raise Unavailable("Weather is off in Mavo's Resources. Search the web for a forecast.")
    if not args.place:
        return await runner.local_weather()
    places = await adapter.search(args.place, None)
    if len(places) != 1:
        return {
            "status": "ambiguous" if places else "not_found",
            "matches": [p.model_dump(mode="json") for p in places[:5]],
            "said": "Give the place more exactly (city, state, country).",
        }
    snapshot = await adapter.read_location(places[0])
    return {"forecast": in_words(snapshot.model_dump(mode="json")), "source": "Open-Meteo"}


async def public_data(runner, args: PublicData):
    from mavo.resource_pool import level
    from mavo.resources.open_data import Lookup, look_up

    with runner.factory() as session:
        if level(session, "open_data") == "off":
            raise Unavailable("Open data is off in Mavo's Resources. Search the web instead.")
    found = await look_up(Lookup(source=args.source, query=args.query, to=args.to))
    return {k: v for k, v in found.items() if k != "untrusted"}


async def news_feed(runner, args: Feed):
    feeds = getattr(getattr(runner.runtime, "connectors", None), "feeds", None)
    if feeds is None or args.feed not in feeds.selected():
        on = ", ".join(feeds.selected()) if feeds else ""
        raise Unavailable(
            "That feed is not turned on in Mavo's Resources."
            + (f" Turned on: {on}." if on else " None is turned on: search the web instead.")
        )
    items = (await feeds.read(args.feed)).get("items") or []
    return {"feed": FEEDS[args.feed][0], "items": _kept(items, args.words)}


def google_listing(service: str, name: str):
    async def run(runner, args: Listing):
        if service not in runner.google_readable():
            raise Unavailable(f"Connect Google in Mavo's Resources and allow reading {name}.")
        items = (await runner.runtime.google_pool.read(service)).get("items") or []
        return {"items": _kept(items, args.words)}

    return run


async def remind(runner, args: Remind):
    """A desktop reminder from Mavo, now or at a time: the person's alerts list shows it then.
    The action for agents only sent one at once, and a task asked to remind someone at 7 pm
    had no way to."""
    from mavo.database import ReminderEvent

    at = args.at or datetime.now().astimezone()
    if at.tzinfo is None:
        at = at.astimezone()  # the person's local time
    if (at - datetime.now().astimezone()).total_seconds() < -60:
        raise Unavailable(
            f"{at:%a %d %b %Y %H:%M} has already passed: give a time still to come."
        )
    message = args.message[:4000]
    if args.picture:
        from mavo.reminders import PICTURE_LINE, picture_path

        with runner.factory() as session:
            found = picture_path(session, args.picture)
        if found is None:
            raise Unavailable(
                "picture must be a PNG or JPG inside Mavo's workplace folder, such as the path "
                "browser.screenshot gave back."
            )
        message = f"{message[:3500]}\n\n{PICTURE_LINE}{found}"
    with runner.factory() as session:
        owner = runner.owner(session)
        session.add(
            ReminderEvent(
                crew_id=owner.id,
                crew_name="Mavo",
                kind="crew_update",
                message=message,
                scheduled_for=at.astimezone(UTC),
                local_date=at.date().isoformat(),
                deduplication_key=f"remind:{uuid4()}",
                status="pending",
            )
        )
        session.commit()
    when = "now" if args.at is None else f"for {at:%a %d %b %Y, %I:%M %p}"
    shown = " with the picture" if args.picture else ""
    return f"Reminder set {when} on the person's desktop{shown}: {args.message[:200]}"


def _data_description() -> str:
    said = "; ".join(f"{s.id}: {s.gives} ({s.usage})" for s in SOURCES.values())
    return "Look up free public data without the browser. Sources: " + said


SOURCE_READS: dict[str, SourceRead] = {
    "user.remind": SourceRead(
        Remind,
        "Remind the person on their desktop, now or at a time later (a one-time alert).",
        remind,
        changes=True,
    ),
    "weather.forecast": SourceRead(
        Forecast,
        "The weather forecast for the next days (rain, temperature, wind) for a place, or for "
        "the person's own place.",
        forecast,
    ),
    "data.lookup": SourceRead(PublicData, _data_description(), public_data),
    "news.feed": SourceRead(
        Feed,
        "The latest headlines from a news or research feed the person turned on in Mavo ("
        + "; ".join(f"{key}: {label}" for key, (label, *_rest) in FEEDS.items())
        + ").",
        news_feed,
    ),
    "drive.list": SourceRead(
        Listing,
        "The person's recent Google Drive files: names, kinds, dates and links.",
        google_listing("drive", "Drive"),
    ),
    "contacts.list": SourceRead(
        Listing,
        "The person's Google contacts: names, email addresses and phone numbers.",
        google_listing("contacts", "Contacts"),
    ),
    "youtube.list": SourceRead(
        Listing,
        "The newest videos from the YouTube channels the person subscribes to.",
        google_listing("youtube", "YouTube"),
    ),
}
