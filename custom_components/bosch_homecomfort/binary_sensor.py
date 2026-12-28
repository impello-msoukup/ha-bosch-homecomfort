"""Binary sensors for the Bosch Home Comfort integration."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import override

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import Resource
from .coordinator import BoschConfigEntry
from .entity import BoschEntity, BoschEntityDescription, Part, available_entities

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class BoschBinarySensorDescription(
    BoschEntityDescription, BinarySensorEntityDescription
):
    """Describe a binary sensor."""

    is_on_fn: Callable[[Resource], bool | None]


BINARY_SENSORS = (
    BoschBinarySensorDescription(
        key="extra_hot_water",
        translation_key="extra_hot_water",
        device_class=BinarySensorDeviceClass.RUNNING,
        path="/dhwCircuits/{id}/charge",
        part=Part.DHW_CIRCUIT,
        is_on_fn=lambda resource: {"start": True, "stop": False}.get(
            resource.get("value", "")
        ),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BoschConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    data = entry.runtime_data
    async_add_entities(
        BoschBinarySensor(coordinator, data, description, circuit)
        for coordinator, description, circuit in available_entities(
            data, BINARY_SENSORS
        )
    )


class BoschBinarySensor(BoschEntity[BoschBinarySensorDescription], BinarySensorEntity):
    """A binary sensor of the heating system."""

    @property
    @override
    def is_on(self) -> bool | None:
        """Return whether the sensor is on."""
        if (resource := self.resource) is None:
            return None
        return self.entity_description.is_on_fn(resource)
