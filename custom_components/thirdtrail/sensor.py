"""Tide sensors."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfLength
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import CONF_HEIGHT_OFFSET, DOMAIN
from .coordinator import ThirdtrailConfigEntry, TideCoordinator
from .tides import Extreme, TideTable

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class TideSensorDescription(SensorEntityDescription):
    """How to read a sensor from the tide table. `offset` is added to heights."""

    value: Callable[[TideTable, float, float], datetime | float | str | None]


def _time(tide: Extreme | None) -> datetime | None:
    return tide and dt_util.utc_from_timestamp(tide.time)


def _height(height: float | None, offset: float) -> float | None:
    return None if height is None else round(height + offset, 2)


def _tide_height(tide: Extreme | None, offset: float) -> float | None:
    return tide and _height(tide.height, offset)


def _trend(tide: Extreme | None) -> str | None:
    return tide and ("rising" if tide.type == "high" else "falling")


_METRES = {
    "device_class": SensorDeviceClass.DISTANCE,
    "native_unit_of_measurement": UnitOfLength.METERS,
    "suggested_display_precision": 2,
}

SENSORS = (
    TideSensorDescription(
        key="next_high_tide",
        translation_key="next_high_tide",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda table, now, offset: _time(table.next(now, "high")),
    ),
    TideSensorDescription(
        key="next_low_tide",
        translation_key="next_low_tide",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda table, now, offset: _time(table.next(now, "low")),
    ),
    TideSensorDescription(
        key="next_high_tide_height",
        translation_key="next_high_tide_height",
        value=lambda table, now, offset: _tide_height(table.next(now, "high"), offset),
        **_METRES,
    ),
    TideSensorDescription(
        key="next_low_tide_height",
        translation_key="next_low_tide_height",
        value=lambda table, now, offset: _tide_height(table.next(now, "low"), offset),
        **_METRES,
    ),
    TideSensorDescription(
        key="tide_height",
        translation_key="tide_height",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda table, now, offset: _height(table.height_at(now), offset),
        **_METRES,
    ),
    TideSensorDescription(
        key="tide",
        translation_key="tide",
        device_class=SensorDeviceClass.ENUM,
        options=["rising", "falling"],
        value=lambda table, now, offset: _trend(table.next(now)),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ThirdtrailConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of every place."""
    for subentry_id, coordinator in entry.runtime_data.items():
        async_add_entities(
            [TideSensor(coordinator, description) for description in SENSORS],
            config_subentry_id=subentry_id,
        )


class TideSensor(CoordinatorEntity[TideCoordinator], SensorEntity):
    """One value read from the tides held for a place."""

    _attr_has_entity_name = True
    _attr_attribution = (
        "Tides from thirdtrail.life. FES2022 was produced by LEGOS, NOVELTIS and "
        "CLS, funded by CNES, and is distributed by AVISO."
    )
    entity_description: TideSensorDescription

    def __init__(
        self, coordinator: TideCoordinator, description: TideSensorDescription
    ) -> None:
        """Set up the sensor."""
        super().__init__(coordinator)
        place = coordinator.subentry
        self.entity_description = description
        self._offset = place.data[CONF_HEIGHT_OFFSET]
        self._attr_unique_id = f"{place.subentry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, place.subentry_id)},
            name=place.title,
            manufacturer="Thirdtrail",
            model="FES2022 tide predictions",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://thirdtrail.life/docs/tides/",
        )

    @property
    def available(self) -> bool:
        """The tides held at home count, whether or not the last download worked."""
        now = dt_util.utcnow().timestamp()
        return self.coordinator.data.height_at(now) is not None

    @property
    def native_value(self) -> datetime | float | str | None:
        """The value right now."""
        now = dt_util.utcnow().timestamp()
        return self.entity_description.value(self.coordinator.data, now, self._offset)
