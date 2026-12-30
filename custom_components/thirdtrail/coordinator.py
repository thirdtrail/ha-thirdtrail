"""Keeps two weeks of tides for one place."""

import logging
import random
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import InvalidKey, RateLimited, ThirdtrailClient, ThirdtrailError
from .const import (
    CHUNK_DAYS,
    DOMAIN,
    FILL_INTERVAL,
    RETRY_INTERVAL,
    RETRY_WITHOUT_TIDES,
)
from .tides import TideTable

_LOGGER = logging.getLogger(__name__)

type ThirdtrailConfigEntry = ConfigEntry[dict[str, TideCoordinator]]


def tide_store(hass: HomeAssistant, subentry_id: str) -> Store[dict[str, Any]]:
    """The file that keeps a place's tides across restarts."""
    return Store(hass, 1, f"{DOMAIN}.{subentry_id}")


class TideCoordinator(DataUpdateCoordinator[TideTable]):
    """Tops up the tide table, a couple of days at a time."""

    config_entry: ThirdtrailConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ThirdtrailConfigEntry,
        subentry: ConfigSubentry,
        client: ThirdtrailClient,
    ) -> None:
        """Set up the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=subentry.title,
            update_interval=FILL_INTERVAL,
        )
        self.subentry = subentry
        self.data = TideTable()
        self._place = (subentry.data[CONF_LATITUDE], subentry.data[CONF_LONGITUDE])
        self._client = client
        self._store = tide_store(hass, subentry.subentry_id)
        self._warned = False

    async def async_load(self) -> None:
        """Read the tides kept from before the restart."""
        stored = await self._store.async_load()
        # Moving the pin keeps the sub-entry, but its old tides are for elsewhere.
        if stored and tuple(stored["place"]) == self._place:
            self.data = TideTable.from_dict(stored["table"])

    async def _async_update_data(self) -> TideTable:
        """Fetch the next missing days, and decide when to come back."""
        table = self.data
        now = dt_util.utcnow()
        today = now.date()
        start = table.missing_from(today)
        if start is None:
            self.update_interval = _about_a_day()
            return table

        try:
            chunk = await self._client.chunk(*self._place, start, CHUNK_DAYS)
        except InvalidKey as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except ThirdtrailError as err:
            held = table.height_at(now.timestamp()) is not None
            if isinstance(err, RateLimited):
                # Refused calls still count towards the per-minute limit, so wait.
                wait = err.retry_after + random.uniform(1, 20)
            else:
                wait = (RETRY_INTERVAL if held else RETRY_WITHOUT_TIDES).total_seconds()
            if not held:
                raise UpdateFailed(
                    f"No tides for {self.name}: {err}", retry_after=wait
                ) from err
            if not self._warned:
                _LOGGER.warning(
                    "Could not refresh tides for %s, using the ones held until %s: %s",
                    self.name,
                    table.until,
                    err,
                )
                self._warned = True
            self.update_interval = timedelta(seconds=wait)
            return table

        self._warned = False
        table.forget_before(today)
        table.add(chunk.extremes, chunk.heights, start + timedelta(days=CHUNK_DAYS))
        await self._store.async_save(
            {"place": list(self._place), "table": table.as_dict()}
        )
        if table.missing_from(today) is None:
            self.update_interval = _about_a_day()
        else:
            # Every place shares the key's calls, so more places means a slower fill.
            places = max(len(self.config_entry.runtime_data), 1)
            self.update_interval = FILL_INTERVAL * places
        return table


def _about_a_day() -> timedelta:
    """Spread the daily calls of all homes over the day."""
    return timedelta(hours=random.uniform(20, 28))
