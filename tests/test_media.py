"""Now playing (layout "media"): follows media players and sends the page with a small cover."""
from __future__ import annotations

import base64
import io
import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
from PIL import Image
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.pixelwall import media
from custom_components.pixelwall.const import DOMAIN

from .test_init import calls, setup

SPOTIFY = "media_player.spotify_robin"
SONOS = "media_player.woonkamer"


def jpeg(size: int = 640, colour: tuple[int, int, int] = (200, 40, 40)) -> bytes:
    """A noisy cover, so the PNG does not compress to nothing."""
    image = Image.effect_noise((size, size), 64).convert("RGB")
    image = Image.blend(image, Image.new("RGB", (size, size), colour), 0.5)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def playing(title: str = "Bohemian Rhapsody", artist: str = "Queen", **extra) -> dict:
    return {
        "friendly_name": "Spotify Robin", "media_title": title, "media_artist": artist,
        "media_album_name": "A Night at the Opera", "media_duration": 355, "media_position": 60,
        "media_position_updated_at": dt_util.utcnow(), "entity_picture": f"/api/media_player_proxy/{SPOTIFY}?cache={title}",
        **extra,
    }


async def device_id(hass: HomeAssistant, entry) -> str:
    return dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)[0].id


async def set_media_page(hass: HomeAssistant, entry, entities: list[str]) -> None:
    await hass.services.async_call(DOMAIN, "set_page", {
        "device_id": await device_id(hass, entry), "page": "Nu speelt", "layout": "media",
        "items": [{"entity": e} for e in entities],
    }, blocking=True)


async def test_media_page_with_cover(hass: HomeAssistant, aioclient_mock, entry) -> None:
    hass.states.async_set(SPOTIFY, "playing", playing())
    await setup(hass, aioclient_mock, entry)
    with patch.object(media, "fetch_cover", return_value=jpeg()) as fetch:
        await set_media_page(hass, entry, [SPOTIFY])

    body = calls(aioclient_mock, "page")[-1][2]
    assert {k: body[k] for k in ("page", "title", "layout", "items")} == {"page": "nu_speelt", "title": "", "layout": "media", "items": []}
    cover = body["media"].pop("cover")
    assert body["media"] == {
        "state": "playing", "title": "Bohemian Rhapsody", "artist": "Queen", "album": "A Night at the Opera",
        "player": "Spotify Robin", "duration": 355, "position": 60,
    }
    with Image.open(io.BytesIO(base64.b64decode(cover))) as image:
        assert (image.format, image.size) == ("PNG", (30, 30))
    assert len(json.dumps({**body, "media": {**body["media"], "cover": cover}})) <= media.PAGE_LIMIT
    assert fetch.call_count == 1


async def test_media_page_follows_the_player(hass: HomeAssistant, aioclient_mock, entry) -> None:
    hass.states.async_set(SPOTIFY, "playing", playing())
    await setup(hass, aioclient_mock, entry)
    with patch.object(media, "fetch_cover", return_value=jpeg()) as fetch:
        await set_media_page(hass, entry, [SPOTIFY])
        sent = len(calls(aioclient_mock, "page"))

        # The position moving along as expected (or a volume change) is not worth a new page.
        hass.states.async_set(SPOTIFY, "playing", playing(volume_level=0.4))
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
        await hass.async_block_till_done()
        assert len(calls(aioclient_mock, "page")) == sent

        # A new song: the page again, with its own cover.
        hass.states.async_set(SPOTIFY, "playing", playing("Under Pressure", "Queen & David Bowie", media_position=0))
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=4))
        await hass.async_block_till_done()
        assert calls(aioclient_mock, "page")[-1][2]["media"]["title"] == "Under Pressure"
        assert fetch.call_count == 2

        # Paused: shown as paused, the cover is not fetched again.
        hass.states.async_set(SPOTIFY, "paused", playing("Under Pressure", "Queen & David Bowie", media_position=12))
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=6))
        await hass.async_block_till_done()
        body = calls(aioclient_mock, "page")[-1][2]
        assert (body["media"]["state"], body["media"]["position"]) == ("paused", 12)
        assert "cover" in body["media"] and fetch.call_count == 2

        # Seeking while paused: a new position.
        hass.states.async_set(SPOTIFY, "paused", playing("Under Pressure", "Queen & David Bowie", media_position=120))
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=8))
        await hass.async_block_till_done()
        assert calls(aioclient_mock, "page")[-1][2]["media"]["position"] == 120

        # Stopped: idle, without texts or cover; pixelwall.nl takes it out of the rotation.
        hass.states.async_set(SPOTIFY, "idle", {"friendly_name": "Spotify Robin"})
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=10))
        await hass.async_block_till_done()
        assert calls(aioclient_mock, "page")[-1][2]["media"] == {"state": "idle"}


async def test_the_playing_player_wins(hass: HomeAssistant, aioclient_mock, entry) -> None:
    hass.states.async_set(SPOTIFY, "paused", playing("Gepauzeerd"))
    hass.states.async_set(SONOS, "playing", {**playing("Op de Sonos"), "friendly_name": "Woonkamer"})
    await setup(hass, aioclient_mock, entry)
    with patch.object(media, "fetch_cover", return_value=None):
        await set_media_page(hass, entry, [SPOTIFY, SONOS])
    assert calls(aioclient_mock, "page")[-1][2]["media"]["player"] == "Woonkamer"
    assert "cover" not in calls(aioclient_mock, "page")[-1][2]["media"]


async def test_media_page_survives_a_restart(hass: HomeAssistant, aioclient_mock, entry, hass_storage) -> None:
    hass_storage[f"pixelwall.pages.{entry.entry_id}"] = {
        "version": 1, "key": f"pixelwall.pages.{entry.entry_id}",
        "data": {"pages": {"nu_speelt": {"layout": "media", "title": None, "items": [{"key": "spotify_robin", "entity": SPOTIFY}]}}},
    }
    hass.states.async_set(SPOTIFY, "playing", playing())
    with patch.object(media, "fetch_cover", return_value=None):
        await setup(hass, aioclient_mock, entry)
    assert calls(aioclient_mock, "page")[-1][2]["media"]["title"] == "Bohemian Rhapsody"
    assert calls(aioclient_mock, "values") == []


async def test_media_page_only_takes_media_players(hass: HomeAssistant, aioclient_mock, entry) -> None:
    await setup(hass, aioclient_mock, entry)
    with pytest.raises(ServiceValidationError):
        await set_media_page(hass, entry, ["sensor.binnen"])
    assert calls(aioclient_mock, "page") == []


def test_long_texts_still_fit() -> None:
    """Long or escaped (non-Latin) texts are cut shorter; the cover only comes along if there is room."""
    from homeassistant.core import State

    state = State(SPOTIFY, "playing", playing("ж" * 60, "ж" * 60, media_album_name="ж" * 60, friendly_name="ж" * 24))
    payload = media.fit_payload({"page": "nu_speelt", "title": "", "layout": "media", "items": []}, state, jpeg())
    assert media.page_size(payload) <= media.PAGE_LIMIT - media.MARGIN
    assert len(payload["media"]["title"]) == media.SHORT_TEXT_LENGTH
    assert "cover" in payload["media"], "shorter texts make room for the cover"

    # Without a cover the full texts stay, as long as they fit.
    payload = media.fit_payload({"page": "nu_speelt", "title": "", "layout": "media", "items": []}, state, None)
    assert len(payload["media"]["title"]) == 60 and media.page_size(payload) <= media.PAGE_LIMIT - media.MARGIN


@pytest.mark.parametrize("data", [b"", b"not an image", b"\x89PNG\r\n\x1a\n" + b"\x00" * 50, b"x" * (media.MAX_IMAGE_BYTES + 1)])
def test_bad_covers_are_left_out(data: bytes) -> None:
    assert media.shrink_cover(data, 1000) is None


def test_huge_cover_is_not_decoded() -> None:
    """A PNG claiming 20000×20000 pixels (a decompression bomb) is refused from its header."""
    out = io.BytesIO()
    Image.new("1", (20000, 20000)).save(out, "PNG")
    assert media.shrink_cover(out.getvalue(), 1000) is None


def test_cover_respects_the_budget() -> None:
    assert media.shrink_cover(jpeg(), 10) is None
    encoded = media.shrink_cover(jpeg(), 1100)
    assert encoded is not None and len(encoded) <= 1100
