"""Base entity for the Bosch Home Comfort integration."""

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from enum import Enum
from typing import override

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import Resource
from .const import DOMAIN
from .coordinator import BoschCoordinator, BoschData, Installation


class Part(Enum):
    """Part of the heating system an entity belongs to."""

    SYSTEM = "system"
    HEATING_CIRCUIT = "heating_circuit"
    DHW_CIRCUIT = "dhw_circuit"


@dataclass(frozen=True, kw_only=True)
class BoschEntityDescription(EntityDescription):
    """Describe an entity that shows one resource of the API."""

    # "{id}" stands for the circuit, for example hc1.
    path: str
    part: Part = Part.SYSTEM
    # Counters change slowly and are read at fixed times.
    counter: bool = False
    # Whether the resource holds the value. By default it does.
    exists_fn: Callable[[Resource], bool] = lambda resource: True


def _circuits(part: Part, installation: Installation) -> tuple[str, ...]:
    if part is Part.HEATING_CIRCUIT:
        return installation.heating_circuits
    if part is Part.DHW_CIRCUIT:
        return installation.dhw_circuits
    return ("",)


def resource_paths(
    descriptions: Iterable[BoschEntityDescription],
    installation: Installation,
    *,
    counters: bool,
) -> list[str]:
    """Return the resources to read for the descriptions."""
    return [
        description.path.format(id=circuit)
        for description in descriptions
        if description.counter is counters
        for circuit in _circuits(description.part, installation)
    ]


def available_entities[DescriptionT: BoschEntityDescription](
    data: BoschData, descriptions: Iterable[DescriptionT]
) -> Iterator[tuple[BoschCoordinator, DescriptionT, str]]:
    """Yield the entities this system can provide."""
    for description in descriptions:
        coordinator = data.counters if description.counter else data.operating
        for circuit in _circuits(description.part, data.installation):
            path = description.path.format(id=circuit)
            if path not in coordinator.supported:
                continue
            resource = coordinator.data.get(path)
            if resource is None or description.exists_fn(resource):
                yield coordinator, description, circuit


class BoschEntity[DescriptionT: BoschEntityDescription](
    CoordinatorEntity[BoschCoordinator]
):
    """Entity that shows one resource of the API."""

    _attr_has_entity_name = True
    entity_description: DescriptionT

    def __init__(
        self,
        coordinator: BoschCoordinator,
        data: BoschData,
        description: DescriptionT,
        circuit: str,
    ) -> None:
        """Initialize the entity."""
        self._path = description.path.format(id=circuit)
        super().__init__(coordinator, context=self._path)
        self.entity_description = description
        installation = data.installation
        gateway_id = installation.gateway_id
        self._attr_unique_id = "_".join(
            part for part in (gateway_id, circuit, description.key) if part
        )
        if circuit:
            number = "".join(char for char in circuit if char.isdigit())
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, f"{gateway_id}_{circuit}")},
                translation_key=description.part.value,
                translation_placeholders={"number": number or circuit},
                manufacturer=installation.manufacturer,
                via_device_id=data.device_id,
            )
        else:
            self._attr_device_info = main_device_info(installation)

    @property
    def resource(self) -> Resource | None:
        """Return the resource as last read."""
        return self.coordinator.data.get(self._path)

    @property
    @override
    def available(self) -> bool:
        """Return whether the last read provided the resource."""
        return super().available and self.resource is not None


def main_device_info(installation: Installation) -> DeviceInfo:
    """Return the device for the heating system as a whole."""
    return DeviceInfo(
        identifiers={(DOMAIN, installation.gateway_id)},
        translation_key="heat_pump" if installation.is_heat_pump else "heating_system",
        manufacturer=installation.manufacturer,
        model=installation.model,
        sw_version=installation.firmware,
    )
