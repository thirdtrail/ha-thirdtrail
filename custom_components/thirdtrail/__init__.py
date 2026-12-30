"""Tide predictions for any coast, from thirdtrail.life."""

from datetime import datetime

from homeassistant.const import CONF_API_KEY, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_change

from .api import ThirdtrailClient
from .const import SUBENTRY_TIDES
from .coordinator import ThirdtrailConfigEntry, TideCoordinator, tide_store

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ThirdtrailConfigEntry) -> bool:
    """Set up one API key and its places."""
    client = ThirdtrailClient(async_get_clientsession(hass), entry.data[CONF_API_KEY])
    entry.runtime_data = {
        subentry.subentry_id: TideCoordinator(hass, entry, subentry, client)
        for subentry in entry.get_subentries_of_type(SUBENTRY_TIDES)
    }
    for coordinator in entry.runtime_data.values():
        await coordinator.async_load()
        # A place that fails shows as unavailable and retries by itself. It must
        # not take down the places that have their tides.
        await coordinator.async_refresh()

    @callback
    def _new_minute(_: datetime) -> None:
        """The tide moves between downloads."""
        for coordinator in entry.runtime_data.values():
            coordinator.async_update_listeners()

    entry.async_on_unload(async_track_time_change(hass, _new_minute, second=0))
    entry.async_on_unload(entry.add_update_listener(_async_entry_changed))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ThirdtrailConfigEntry) -> bool:
    """Unload a key."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ThirdtrailConfigEntry) -> None:
    """Delete the tides kept for a removed key."""
    for subentry_id in entry.subentries:
        await tide_store(hass, subentry_id).async_remove()


async def _async_entry_changed(
    hass: HomeAssistant, entry: ThirdtrailConfigEntry
) -> None:
    """Apply a new key, or an added, changed or removed place."""
    for subentry_id in entry.runtime_data.keys() - entry.subentries.keys():
        await tide_store(hass, subentry_id).async_remove()
    hass.config_entries.async_schedule_reload(entry.entry_id)
