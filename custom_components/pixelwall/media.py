"""Now playing (the "media" page layout): what one of your media players plays, with its cover.

A media page names one or more media_player entities (Spotify, Sonos, Cast, …). The first one
that plays is shown; if none plays, the first one that is paused; otherwise the page says
"idle" and pixelwall.nl leaves it out of the rotation.

Everything goes through the screen's existing POST /api/page (firmware 0.13.2+), which passes
the page on to pixelwall.nl, where the screen is drawn. Only the screen talks to pixelwall.nl,
as for every other page. The cover is made here: Home Assistant fetches it through the player
itself (also local covers, such as a Sonos's) and sends a 30×30 PNG with few colours. So
pixelwall.nl never fetches a URL from your network. The screen accepts a page of at most
PAGE_LIMIT bytes; when the cover does not fit beside the texts, it is left out.
"""
from __future__ import annotations

import base64
import io
import json
import logging
from datetime import datetime
from typing import Any

from homeassistant.components.media_player import (
    ATTR_MEDIA_ALBUM_NAME,
    ATTR_MEDIA_ARTIST,
    ATTR_MEDIA_DURATION,
    ATTR_MEDIA_POSITION,
    ATTR_MEDIA_POSITION_UPDATED_AT,
    ATTR_MEDIA_TITLE,
)
from homeassistant.components.media_player.const import DATA_COMPONENT
from homeassistant.const import (
    ATTR_ENTITY_PICTURE,
    ATTR_FRIENDLY_NAME,
    STATE_PAUSED,
    STATE_PLAYING,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)

LAYOUT = "media"
DOMAIN_PREFIX = "media_player."

COVER_SIZE = 30
# What the screen's /api/page accepts (firmware localapi.cpp, onPage).
PAGE_LIMIT = 1600
# Room kept free below PAGE_LIMIT, so a rounding difference never costs the whole page.
MARGIN = 40
# A cover larger than this (bytes, or pixels after reading the header) is not decoded at all.
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
# Fewer colours make a smaller PNG; the first that fits is sent.
COLOUR_STEPS = (64, 32, 16, 8)
TEXT_LENGTH = 60
SHORT_TEXT_LENGTH = 24
# A position more than this many seconds off from where the last one would be now: someone seeked.
SEEK_SECONDS = 5


def is_media_entity(entity_id: str) -> bool:
    return entity_id.startswith(DOMAIN_PREFIX)


def pick_player(hass: HomeAssistant, entities: list[str]) -> State | None:
    """The player to show: the first that plays, else the first that is paused, else the first known."""
    states = [s for e in entities if (s := hass.states.get(e)) is not None]
    for wanted in (STATE_PLAYING, STATE_PAUSED):
        for state in states:
            if state.state == wanted:
                return state
    return states[0] if states else None


def position_now(state: State) -> int | None:
    """Where the player is now in seconds: its last reported position plus the time since, while playing."""
    position = state.attributes.get(ATTR_MEDIA_POSITION)
    if not isinstance(position, (int, float)) or isinstance(position, bool):
        return None
    updated = state.attributes.get(ATTR_MEDIA_POSITION_UPDATED_AT)
    if state.state == STATE_PLAYING and isinstance(updated, datetime):
        position += max(0.0, (dt_util.utcnow() - updated).total_seconds())
    duration = duration_of(state)
    return int(min(position, duration) if duration else position)


def duration_of(state: State) -> int | None:
    duration = state.attributes.get(ATTR_MEDIA_DURATION)
    if isinstance(duration, (int, float)) and not isinstance(duration, bool) and 0 < duration < 1e7:
        return int(duration)
    return None


def _text(value: Any, length: int) -> str:
    return str(value).strip()[:length] if value not in (None, "") else ""


def describe(state: State | None, length: int = TEXT_LENGTH) -> dict[str, Any]:
    """What the screen shows about a player, without the cover."""
    if state is None or state.state not in (STATE_PLAYING, STATE_PAUSED) or not state.attributes.get(ATTR_MEDIA_TITLE):
        return {"state": "idle"}
    attrs = state.attributes
    media: dict[str, Any] = {
        "state": state.state,
        "title": _text(attrs.get(ATTR_MEDIA_TITLE), length),
        "artist": _text(attrs.get(ATTR_MEDIA_ARTIST), length),
        "album": _text(attrs.get(ATTR_MEDIA_ALBUM_NAME), length),
        "player": _text(attrs.get(ATTR_FRIENDLY_NAME) or state.entity_id, SHORT_TEXT_LENGTH),
    }
    if (duration := duration_of(state)) is not None:
        media["duration"] = duration
    if (position := position_now(state)) is not None:
        media["position"] = position
    return {k: v for k, v in media.items() if v != ""}


def signature(state: State | None) -> tuple:
    """What, when it changes, is worth a new page (the position only counts when someone seeks)."""
    if state is None:
        return ("none",)
    attrs = state.attributes
    return (
        state.entity_id, state.state, attrs.get(ATTR_MEDIA_TITLE), attrs.get(ATTR_MEDIA_ARTIST),
        attrs.get(ATTR_MEDIA_ALBUM_NAME), duration_of(state), attrs.get(ATTR_ENTITY_PICTURE),
    )


def page_size(payload: dict[str, Any]) -> int:
    """Bytes of the body as aiohttp sends it (json.dumps with its defaults)."""
    return len(json.dumps(payload).encode())


def fit_payload(base: dict[str, Any], state: State | None, cover: bytes | None) -> dict[str, Any]:
    """The page {page, title, layout, items, media} within PAGE_LIMIT.

    In order: full texts with the cover, shortened texts with the cover, shortened texts alone.
    Long (or non-Latin, escaped as \\uXXXX) texts would otherwise crowd out the cover.
    """
    full = {**base, "media": describe(state)}
    short = {**base, "media": describe(state, SHORT_TEXT_LENGTH)}
    if full["media"]["state"] == "idle":
        return full
    if cover is not None:
        for payload in (full, short):
            room = PAGE_LIMIT - MARGIN - page_size(payload) - len(', "cover": ""')
            if (encoded := shrink_cover(cover, room)) is not None:
                payload["media"]["cover"] = encoded
                return payload
    return full if page_size(full) <= PAGE_LIMIT - MARGIN else short


def shrink_cover(data: bytes, budget: int) -> str | None:
    """A cover image as a base64 PNG of COVER_SIZE² pixels in at most budget characters, or None.

    Runs in the executor: decoding a large JPEG takes a moment.
    """
    if budget <= 0 or not data or len(data) > MAX_IMAGE_BYTES:
        return None
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                return None
            image.draft("RGB", (COVER_SIZE * 2, COVER_SIZE * 2))   # JPEG: decode at a fraction of the size
            small = ImageOps.fit(image.convert("RGB"), (COVER_SIZE, COVER_SIZE), Image.Resampling.LANCZOS)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as err:
        _LOGGER.debug("Pixelwall cover: %s", err)
        return None
    for colours in COLOUR_STEPS:
        out = io.BytesIO()
        small.quantize(colours, dither=Image.Dither.FLOYDSTEINBERG).save(out, "PNG", optimize=True)
        encoded = base64.b64encode(out.getvalue()).decode()
        if len(encoded) <= budget:
            return encoded
    return None


async def fetch_cover(hass: HomeAssistant, state: State) -> bytes | None:
    """The player's cover as the player itself provides it (the same as HA's own media proxy)."""
    component = hass.data.get(DATA_COMPONENT)
    entity = component.get_entity(state.entity_id) if component is not None else None
    if entity is None or not state.attributes.get(ATTR_ENTITY_PICTURE):
        return None
    try:
        data, _content_type = await entity.async_get_media_image()
    except Exception as err:  # noqa: BLE001 - any player integration may fail its own way
        _LOGGER.debug("Pixelwall cover of %s: %s", state.entity_id, err)
        return None
    return data if isinstance(data, bytes) else None
