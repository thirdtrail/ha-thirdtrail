"""A stand-in for the tide API, and a key that is already set up."""

import json
import math
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType

import pytest
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

from custom_components.thirdtrail.api import BASE_URL
from custom_components.thirdtrail.const import DOMAIN

KEY = "test_key_working"
NOW = datetime(2027, 3, 1, 9, 10, tzinfo=UTC)
HALF_CYCLE = 6.2 * 3600  # high to low


def height(epoch: float) -> float:
    """A plain two-metre tide, high at the Unix epoch."""
    return 2 * math.cos(math.pi * epoch / HALF_CYCLE)


class FakeApi:
    """Answers like the real API on the free plan."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, str]]] = []
        self.error: tuple[int, str, dict[str, str]] | None = None

    def fail(self, status: int, detail: str = "", **headers: str) -> None:
        self.error = (
            status,
            detail,
            {k.replace("_", "-"): v for k, v in headers.items()},
        )

    async def answer(self, method, url, data) -> AiohttpClientMockResponse:
        endpoint = url.path.strip("/").split("/")[-1]
        q = dict(url.query)
        self.calls.append((endpoint, q))
        if self.error:
            status, detail, headers = self.error
            return AiohttpClientMockResponse(
                method, url, status=status, json={"detail": detail}, headers=headers
            )
        days = int(q["days"])
        assert 1 <= days <= 2, "the free plan refuses more than two days"
        start = datetime.fromisoformat(q["start_date"]).replace(tzinfo=UTC).timestamp()
        end = start + days * 86400
        if endpoint == "heights":
            assert q["step"] == "30m", "the free plan refuses a finer step"
            rows = [
                {"time": _iso(t), "height_m": round(height(t), 3)}
                for t in range(int(start), int(end) + 1, 1800)
            ]
        else:
            first, last = math.ceil(start / HALF_CYCLE), math.floor(end / HALF_CYCLE)
            rows = [
                {
                    "type": "low" if n % 2 else "high",
                    "time": _iso(round(n * HALF_CYCLE)),
                    "height_m": -2.0 if n % 2 else 2.0,
                }
                for n in range(first, last + 1)
            ]
        return AiohttpClientMockResponse(method, url, json={endpoint: rows})


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).isoformat()


@pytest.fixture
def api(aioclient_mock: AiohttpClientMocker) -> FakeApi:
    """The tide API."""
    fake = FakeApi()
    for endpoint in ("extremes", "heights"):
        aioclient_mock.get(f"{BASE_URL}/{endpoint}/", side_effect=fake.answer)
    return fake


def place(name: str, latitude: float, longitude: float = -5.3, offset: float = 0):
    """A tide location."""
    return ConfigSubentry(
        data=MappingProxyType(
            {"latitude": latitude, "longitude": longitude, "height_offset": offset}
        ),
        subentry_type="tide_location",
        title=name,
        unique_id=f"{latitude},{longitude}",
        subentry_id=name.lower(),
    )


async def set_up(hass: HomeAssistant, *places: ConfigSubentry) -> MockConfigEntry:
    """Set up a key with some places."""
    entry = MockConfigEntry(
        domain=DOMAIN, title="Thirdtrail Tides", data={"api_key": KEY}
    )
    entry.add_to_hass(hass)
    for one in places:
        hass.config_entries.async_add_subentry(entry, one)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def recorded(endpoint: str) -> dict:
    """A response saved from the real API."""
    path = Path(__file__).parent / "fixtures" / f"{endpoint}.json"
    return json.loads(path.read_text())
