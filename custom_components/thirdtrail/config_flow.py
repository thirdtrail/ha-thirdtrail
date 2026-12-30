"""Setup: one API key, then any number of places."""

from collections.abc import Mapping
from typing import Any, override

import probatio
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    FlowType,
    SubentryFlowContext,
    SubentryFlowResult,
)
from homeassistant.const import (
    CONF_API_KEY,
    CONF_LATITUDE,
    CONF_LOCATION,
    CONF_LONGITUDE,
    CONF_NAME,
    UnitOfLength,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    LocationSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.util import dt as dt_util

from .api import (
    InvalidKey,
    NoTide,
    RateLimited,
    ThirdtrailClient,
    ThirdtrailError,
    WrongProduct,
)
from .const import CONF_HEIGHT_OFFSET, DOMAIN, SUBENTRY_TIDES
from .coordinator import ThirdtrailConfigEntry

_LINKS = {
    "keys_url": "https://thirdtrail.life/apis/keys/",
    "safety_url": "https://thirdtrail.life/safety",
}
# There is no call that only checks a key, so ask for tides at a place that has them.
_OFF_USHANT = (48.4, -5.3)

_KEY_SCHEMA = probatio.Schema(
    {
        probatio.Required(probatio.Secret(CONF_API_KEY)): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)
_PLACE_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_NAME): TextSelector(),
        probatio.Required(CONF_LOCATION): LocationSelector(),
        probatio.Required(CONF_HEIGHT_OFFSET, default=0): NumberSelector(
            NumberSelectorConfig(
                min=-20,
                max=20,
                step=0.01,
                mode=NumberSelectorMode.BOX,
                unit_of_measurement=UnitOfLength.METERS,
            )
        ),
    }
)


async def _problem(
    hass: HomeAssistant, api_key: str, latitude: float, longitude: float
) -> str | None:
    """Ask for one day of tides. Returns the error to show, if any."""
    client = ThirdtrailClient(async_get_clientsession(hass), api_key)
    try:
        await client.extremes(latitude, longitude, dt_util.utcnow().date(), 1)
    except WrongProduct:
        return "wrong_product"
    except InvalidKey:
        return "invalid_auth"
    except NoTide:
        return "inland"
    except RateLimited:
        return "rate_limited"
    except ThirdtrailError:
        return "cannot_connect"
    return None


class ThirdtrailConfigFlow(ConfigFlow, domain=DOMAIN):
    """Asks for an API key."""

    VERSION = 1

    @classmethod
    @callback
    @override
    def async_get_supported_subentry_types(
        cls, config_entry: ThirdtrailConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """What can be added to a key."""
        return {SUBENTRY_TIDES: TideLocationFlow}

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set up a new key."""
        return await self._key_step("user", user_input)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """The key stopped working."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new key."""
        return await self._key_step(
            "reauth_confirm", user_input, self._get_reauth_entry()
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the key."""
        return await self._key_step(
            "reconfigure", user_input, self._get_reconfigure_entry()
        )

    async def _key_step(
        self,
        step_id: str,
        user_input: dict[str, Any] | None,
        entry: ThirdtrailConfigEntry | None = None,
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {CONF_API_KEY: user_input[CONF_API_KEY].strip()}
            self._async_abort_entries_match(data)
            problem = await _problem(self.hass, data[CONF_API_KEY], *_OFF_USHANT)
            # Only a working key can reach its call limit.
            if problem in (None, "rate_limited"):
                if entry is None:
                    return self.async_create_entry(title="Thirdtrail Tides", data=data)
                result = self.async_update_and_abort(entry, data_updates=data)
                if not entry.update_listeners:
                    self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return result
            errors["base"] = problem
        return self.async_show_form(
            step_id=step_id,
            data_schema=_KEY_SCHEMA,
            errors=errors,
            description_placeholders=_LINKS,
        )

    @override
    async def async_on_create_entry(self, result: ConfigFlowResult) -> ConfigFlowResult:
        """Go straight on to the first place."""
        place = await self.hass.config_entries.subentries.async_init(
            (result["result"].entry_id, SUBENTRY_TIDES),
            context=SubentryFlowContext(source=SOURCE_USER),
        )
        result["next_flow"] = (FlowType.CONFIG_SUBENTRIES_FLOW, place["flow_id"])
        return result


class TideLocationFlow(ConfigSubentryFlow):
    """Adds or changes a place."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a place."""
        home = self.hass.config
        return await self._place_step(
            "user",
            user_input,
            {
                CONF_LOCATION: {
                    CONF_LATITUDE: home.latitude,
                    CONF_LONGITUDE: home.longitude,
                }
            },
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change a place."""
        place = self._get_reconfigure_subentry()
        return await self._place_step(
            "reconfigure",
            user_input,
            {
                CONF_NAME: place.title,
                CONF_LOCATION: {
                    key: place.data[key] for key in (CONF_LATITUDE, CONF_LONGITUDE)
                },
                CONF_HEIGHT_OFFSET: place.data[CONF_HEIGHT_OFFSET],
            },
        )

    async def _place_step(
        self,
        step_id: str,
        user_input: dict[str, Any] | None,
        suggested: dict[str, Any],
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            entry = self._get_entry()
            latitude = round(user_input[CONF_LOCATION][CONF_LATITUDE], 5)
            longitude = round(user_input[CONF_LOCATION][CONF_LONGITUDE], 5)
            unique_id = f"{latitude},{longitude}"
            changing = (
                self._get_reconfigure_subentry()
                if self.source == SOURCE_RECONFIGURE
                else None
            )
            if any(
                other.unique_id == unique_id and other is not changing
                for other in entry.get_subentries_of_type(SUBENTRY_TIDES)
            ):
                return self.async_abort(reason="already_configured")

            # A new name or height offset needs no call.
            problem = None
            if changing is None or changing.unique_id != unique_id:
                problem = await _problem(
                    self.hass, entry.data[CONF_API_KEY], latitude, longitude
                )
            if problem is None:
                title = user_input[CONF_NAME].strip()
                data = {
                    CONF_LATITUDE: latitude,
                    CONF_LONGITUDE: longitude,
                    CONF_HEIGHT_OFFSET: user_input[CONF_HEIGHT_OFFSET],
                }
                if changing is None:
                    return self.async_create_entry(
                        title=title, data=data, unique_id=unique_id
                    )
                return self.async_update_and_abort(
                    entry, changing, title=title, data=data, unique_id=unique_id
                )
            errors["base"] = problem
            suggested = user_input
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(_PLACE_SCHEMA, suggested),
            errors=errors,
            description_placeholders=_LINKS,
        )
