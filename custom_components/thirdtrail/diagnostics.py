"""What to attach to a bug report, without the key or the exact places."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_KEY, CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.core import HomeAssistant

from .coordinator import ThirdtrailConfigEntry

_REDACT = {CONF_API_KEY, CONF_LATITUDE, CONF_LONGITUDE}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ThirdtrailConfigEntry
) -> dict[str, Any]:
    """Describe the key and what is held for each place."""
    return {
        "entry": async_redact_data(dict(entry.data), _REDACT),
        "places": [
            {
                "settings": async_redact_data(dict(c.subentry.data), _REDACT),
                "until": c.data.until and c.data.until.isoformat(),
                "tides": len(c.data.extremes),
                "heights": len(c.data.heights),
                "last_update_success": c.last_update_success,
                "last_error": c.last_exception and str(c.last_exception),
                "next_update_in": str(c.update_interval),
            }
            for c in entry.runtime_data.values()
        ],
    }
