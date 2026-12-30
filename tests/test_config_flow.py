"""The setup screens."""

import json
import re
from pathlib import Path

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.thirdtrail import config_flow
from custom_components.thirdtrail.const import DOMAIN

from .conftest import KEY, FakeApi, place, set_up

HERE = {"latitude": 48.4, "longitude": -5.3}
ERRORS = [
    (401, "Invalid or revoked API key.", "invalid_auth"),
    (403, "Your API key is not authorised for this product.", "wrong_product"),
    (500, "", "cannot_connect"),
]


async def start(hass: HomeAssistant):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )


async def test_key_then_first_place(hass: HomeAssistant, api: FakeApi) -> None:
    form = await start(hass)
    assert form["type"] is FlowResultType.FORM and not form["errors"]
    done = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"api_key": f"  {KEY} "}
    )
    assert done["type"] is FlowResultType.CREATE_ENTRY
    entry = done["result"]
    assert entry.data == {"api_key": KEY}

    kind, flow_id = done["next_flow"]
    assert kind == "config_subentries_flow"
    added = await hass.config_entries.subentries.async_configure(
        flow_id, {"name": "Beach", "location": HERE, "height_offset": 1.5}
    )
    assert added["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    [beach] = entry.subentries.values()
    assert beach.title == "Beach"
    assert beach.data == {**HERE, "height_offset": 1.5}
    assert hass.states.get("sensor.beach_next_high_tide").state != "unavailable"


@pytest.mark.parametrize(("status", "detail", "error"), ERRORS)
async def test_key_errors_can_be_corrected(
    hass: HomeAssistant, api: FakeApi, status: int, detail: str, error: str
) -> None:
    form = await start(hass)
    api.fail(status, detail)
    again = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"api_key": KEY}
    )
    assert again["errors"] == {"base": error}
    api.error = None
    done = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"api_key": KEY}
    )
    assert done["type"] is FlowResultType.CREATE_ENTRY


async def test_key_at_its_call_limit_is_accepted(
    hass: HomeAssistant, api: FakeApi
) -> None:
    form = await start(hass)
    api.fail(429, "throttled", Retry_After="30")
    done = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"api_key": KEY}
    )
    assert done["type"] is FlowResultType.CREATE_ENTRY


async def test_same_key_twice(hass: HomeAssistant, api: FakeApi) -> None:
    await set_up(hass)
    form = await start(hass)
    again = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"api_key": KEY}
    )
    assert again["reason"] == "already_configured"


@pytest.mark.parametrize(
    ("status", "detail", "error"),
    [
        *ERRORS,
        (
            400,
            "There is no tide at this location because the point is inland.",
            "inland",
        ),
        (429, "throttled", "rate_limited"),
    ],
)
async def test_place_errors_keep_what_was_typed(
    hass: HomeAssistant, api: FakeApi, status: int, detail: str, error: str
) -> None:
    entry = await set_up(hass)
    form = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "tide_location"), context={"source": SOURCE_USER}
    )
    api.fail(status, detail)
    typed = {"name": "Beach", "location": HERE, "height_offset": 0.4}
    again = await hass.config_entries.subentries.async_configure(form["flow_id"], typed)
    assert again["errors"] == {"base": error}
    shown = {
        str(k): (k.description or {}).get("suggested_value")
        for k in again["data_schema"].schema
    }
    assert shown == typed
    api.error = None
    done = await hass.config_entries.subentries.async_configure(form["flow_id"], typed)
    assert done["type"] is FlowResultType.CREATE_ENTRY


async def test_same_place_twice(hass: HomeAssistant, api: FakeApi) -> None:
    entry = await set_up(hass, place("Beach", 48.4))
    form = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "tide_location"), context={"source": SOURCE_USER}
    )
    again = await hass.config_entries.subentries.async_configure(
        form["flow_id"], {"name": "Again", "location": HERE, "height_offset": 0}
    )
    assert again["reason"] == "already_configured"


async def test_renaming_a_place_is_not_checked_again(
    hass: HomeAssistant, api: FakeApi
) -> None:
    entry = await set_up(hass, place("Beach", 48.4))
    before = len(api.calls)
    form = await entry.start_subentry_reconfigure_flow(hass, "beach")
    done = await hass.config_entries.subentries.async_configure(
        form["flow_id"], {"name": "Bay", "location": HERE, "height_offset": 2}
    )
    assert done["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.subentries["beach"].title == "Bay"
    assert entry.subentries["beach"].data["height_offset"] == 2
    checks = [q for _, q in api.calls[before:] if q["days"] == "1"]
    assert not checks, "only the download of the next days carries on"
    assert hass.states.get("sensor.beach_next_low_tide_height").state == "0.0"


@pytest.mark.parametrize("how", ["reauth", "reconfigure"])
async def test_new_key(hass: HomeAssistant, api: FakeApi, how: str) -> None:
    entry = await set_up(hass, place("Beach", 48.4))
    form = await getattr(entry, f"start_{how}_flow")(hass)
    done = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"api_key": "test_key_new"}
    )
    assert done["reason"] == f"{how}_successful"
    await hass.async_block_till_done()
    assert entry.data == {"api_key": "test_key_new"}
    assert entry.subentries["beach"].title == "Beach"


def test_every_error_has_a_text_and_no_dashes() -> None:
    """The texts are read by customers: plain sentences, no dash asides."""
    root = Path(__file__).parents[1] / "custom_components/thirdtrail"
    raw = (root / "translations/en.json").read_text()
    texts = json.loads(raw)
    source = (root / "config_flow.py").read_text()
    used = set(re.findall(r'return "(\w+)"', source))
    assert used <= set(texts["config_subentries"]["tide_location"]["error"])
    assert set(re.findall(r"{(\w+)}", raw)) == set(config_flow._LINKS)
    assert used - {"inland", "rate_limited"} <= set(texts["config"]["error"])
    assert not re.search("[\u2013\u2014]| - ", raw)
