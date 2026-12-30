"""Sensors, the download schedule, and what happens when the API is away."""

import json
from datetime import timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant.common import async_fire_time_changed

from .conftest import HALF_CYCLE, NOW, FakeApi, height, place, set_up


@pytest.fixture(autouse=True)
def clock(freezer: FrozenDateTimeFactory) -> FrozenDateTimeFactory:
    freezer.move_to(NOW)
    return freezer


async def forward(hass: HomeAssistant, clock: FrozenDateTimeFactory, **step) -> None:
    clock.tick(timedelta(**step))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


def value(hass: HomeAssistant, key: str, where: str = "beach") -> str:
    return hass.states.get(f"sensor.{where}_{key}").state


async def test_values(hass: HomeAssistant, api: FakeApi) -> None:
    await set_up(hass, place("Beach", 48.4))
    now = NOW.timestamp()
    n = int(now // HALF_CYCLE) + 1
    tides = {k % 2: dt_util.utc_from_timestamp(k * HALF_CYCLE) for k in (n, n + 1)}
    assert value(hass, "next_high_tide") == tides[0].isoformat()
    assert value(hass, "next_low_tide") == tides[1].isoformat()
    assert value(hass, "next_high_tide_height") == "2.0"
    assert value(hass, "next_low_tide_height") == "-2.0"
    assert float(value(hass, "tide_height")) == pytest.approx(height(now), abs=0.006)
    assert value(hass, "tide") == ("falling" if n % 2 else "rising")
    state = hass.states.get("sensor.beach_tide_height")
    assert state.attributes["unit_of_measurement"] == "m"
    assert "AVISO" in state.attributes["attribution"]


async def test_values_follow_the_tide_without_calls(
    hass: HomeAssistant, api: FakeApi, clock: FrozenDateTimeFactory
) -> None:
    await set_up(hass, place("Beach", 48.4))
    for _ in range(20):
        await forward(hass, clock, minutes=2)
    calls, first = len(api.calls), value(hass, "next_high_tide")
    trends = set()
    for _ in range(26):
        await forward(hass, clock, minutes=30)
        now = dt_util.utcnow().timestamp()
        assert float(value(hass, "tide_height")) == pytest.approx(
            height(now), abs=0.006
        )
        trends.add(value(hass, "tide"))
        assert dt_util.parse_datetime(value(hass, "next_high_tide")) > dt_util.utcnow()
    assert trends == {"rising", "falling"}
    assert value(hass, "next_high_tide") != first
    assert len(api.calls) == calls


async def test_height_offset_moves_every_height(
    hass: HomeAssistant, api: FakeApi
) -> None:
    await set_up(hass, place("Beach", 48.4, offset=2.5))
    assert value(hass, "next_low_tide_height") == "0.5"
    assert value(hass, "next_high_tide_height") == "4.5"
    assert float(value(hass, "tide_height")) == pytest.approx(
        height(NOW.timestamp()) + 2.5, abs=0.006
    )


async def test_feet_where_home_assistant_uses_them(
    hass: HomeAssistant, api: FakeApi
) -> None:
    hass.config.units = US_CUSTOMARY_SYSTEM
    await set_up(hass, place("Beach", 48.4))
    state = hass.states.get("sensor.beach_next_high_tide_height")
    assert state.attributes["unit_of_measurement"] == "ft"
    assert float(state.state) == pytest.approx(6.56, abs=0.01)


async def test_two_weeks_fill_slowly_then_two_calls_every_other_day(
    hass: HomeAssistant, api: FakeApi, clock: FrozenDateTimeFactory
) -> None:
    """Free plan: 10 calls a minute and 100 a day, for all places together."""
    entry = await set_up(hass, *(place(f"P{n}", 48 + n) for n in range(4)))
    assert len(api.calls) == 8
    per_minute = [len(api.calls)]
    for _ in range(60):
        before = len(api.calls)
        await forward(hass, clock, minutes=1)
        per_minute.append(len(api.calls) - before)
    assert max(per_minute) <= 8
    assert len(api.calls) == 4 * 14, "two weeks for each of four places"
    for coordinator in entry.runtime_data.values():
        assert coordinator.data.until == NOW.date() + timedelta(days=14)

    before = len(api.calls)
    for _ in range(10 * 24):
        await forward(hass, clock, hours=1)
    assert 4 * 2 * 4 <= len(api.calls) - before <= 4 * 2 * 6
    held = entry.runtime_data["p0"].data
    assert held.until >= dt_util.utcnow().date() + timedelta(days=12)
    assert len(held.heights) < 17 * 48, "old days are dropped"


async def test_restart_uses_the_tides_on_disk(
    hass: HomeAssistant,
    api: FakeApi,
    clock: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    entry = await set_up(hass, place("Beach", 48.4))
    for _ in range(20):
        await forward(hass, clock, minutes=2)
    assert "thirdtrail.beach" in hass_storage
    before = len(api.calls)
    height_before = value(hass, "tide_height")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(api.calls) == before
    assert value(hass, "tide_height") == height_before


async def test_outage_is_covered_for_days(
    hass: HomeAssistant,
    api: FakeApi,
    clock: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await set_up(hass, place("Beach", 48.4))
    for _ in range(20):
        await forward(hass, clock, minutes=2)
    api.fail(503)
    for _ in range(13 * 12):
        await forward(hass, clock, hours=2)
        assert value(hass, "tide_height") not in ("unavailable", "unknown")
    assert caplog.text.count("Could not refresh tides") == 1
    for _ in range(24):
        await forward(hass, clock, hours=2)
    assert value(hass, "tide_height") == "unavailable"
    api.error = None
    for _ in range(8):
        await forward(hass, clock, hours=1)
    assert value(hass, "tide_height") != "unavailable"


async def test_first_download_failing_leaves_other_places_alone(
    hass: HomeAssistant, api: FakeApi, clock: FrozenDateTimeFactory
) -> None:
    beach = place("Beach", 48.4)
    entry = await set_up(hass, beach)
    api.fail(500)
    hass.config_entries.async_add_subentry(entry, place("Cove", 50.1))
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert value(hass, "tide_height") != "unavailable"
    assert value(hass, "tide_height", "cove") == "unavailable"
    api.error = None
    await forward(hass, clock, minutes=6)
    assert value(hass, "tide_height", "cove") != "unavailable"


@pytest.mark.parametrize("held", [False, True])
async def test_used_up_plan_waits_as_long_as_told(
    hass: HomeAssistant, api: FakeApi, clock: FrozenDateTimeFactory, held: bool
) -> None:
    """Wait as long as the server says, and not much longer."""
    if not held:
        api.fail(429, "throttled", Retry_After="7200")
    await set_up(hass, place("Beach", 48.4))
    if held:
        api.fail(429, "throttled", Retry_After="7200")
        await forward(hass, clock, minutes=2)
    before = len(api.calls)
    for _ in range(23):
        await forward(hass, clock, minutes=5)
    assert len(api.calls) == before
    api.error = None
    await forward(hass, clock, minutes=10)
    assert len(api.calls) > before
    assert value(hass, "tide_height") != "unavailable"


@pytest.mark.parametrize(
    ("status", "detail"),
    [
        (401, "Invalid or revoked API key."),
        (403, "Your API key is not authorised for this product."),
    ],
)
async def test_rejected_key_asks_for_a_new_one(
    hass: HomeAssistant,
    api: FakeApi,
    clock: FrozenDateTimeFactory,
    status: int,
    detail: str,
) -> None:
    await set_up(hass, place("Beach", 48.4))
    api.fail(status, detail)
    await forward(hass, clock, minutes=2)
    [flow] = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == SOURCE_REAUTH
    assert value(hass, "tide_height") != "unavailable", "the tides held still count"
    before = len(api.calls)
    await forward(hass, clock, hours=3)
    assert len(api.calls) == before, "a rejected key is not tried again and again"


async def test_moving_the_pin_drops_the_old_tides(
    hass: HomeAssistant, api: FakeApi
) -> None:
    beach = place("Beach", 48.4)
    entry = await set_up(hass, beach)
    hass.config_entries.async_update_subentry(
        entry, beach, data={**beach.data, "latitude": 50.0}
    )
    await hass.async_block_till_done()
    assert api.calls[-1][1]["lat"] == "50.00000"
    assert len(api.calls) == 4


async def test_removing_a_place_and_a_key_cleans_up(
    hass: HomeAssistant, api: FakeApi, hass_storage: dict[str, Any]
) -> None:
    entry = await set_up(hass, place("Beach", 48.4), place("Cove", 50.1))
    assert (
        len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)) == 2
    )
    hass.config_entries.async_remove_subentry(entry, "cove")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.cove_tide_height") is None
    assert "thirdtrail.cove" not in hass_storage
    assert "thirdtrail.beach" in hass_storage
    assert (
        len(er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)) == 6
    )
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert "thirdtrail.beach" not in hass_storage


async def test_diagnostics_hide_the_key_and_the_place(
    hass: HomeAssistant, api: FakeApi
) -> None:
    from custom_components.thirdtrail.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry = await set_up(hass, place("Beach", 48.4))
    text = json.dumps(await async_get_config_entry_diagnostics(hass, entry))
    assert "tt_live" not in text and "48.4" not in text and "5.3" not in text
    assert '"until": "2027-03-03"' in text
