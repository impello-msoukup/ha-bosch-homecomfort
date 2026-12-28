"""Sensors for the Bosch Home Comfort integration."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import Resource
from .coordinator import BoschConfigEntry, BoschCoordinator, BoschData
from .entity import BoschEntity, BoschEntityDescription, Part, available_entities

PARALLEL_UPDATES = 0

type Value = str | float | int | None


def _number(resource: Resource) -> float | int | None:
    """Return the value unless it is a code, such as -32768 for no sensor."""
    value = resource.get("value")
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    for state in resource.get("state") or []:
        if value in state.values():
            return None
    return value


def _option(resource: Resource) -> str | None:
    """Return a text value in the form Home Assistant uses for options."""
    value = resource.get("value")
    return value.lower() if isinstance(value, str) and value else None


def _heat_demand(resource: Resource) -> str:
    """Return what the heat is needed for."""
    demands = [value for value in resource.get("values") or [] if value]
    if "ch" in demands and "dhw" in demands:
        return "ch_dhw"
    return str(demands[0]).lower() if demands else "none"


def _part_of(resource: Resource, key: str) -> float | int | None:
    """Return one value of a resource that holds several."""
    for item in resource.get("values") or []:
        if isinstance(item, dict) and isinstance(item.get(key), int | float):
            return item[key]
    return None


def _performance_factor(resource: Resource) -> float | None:
    """Return the heat produced per unit of electricity since commissioning."""
    produced = _part_of(resource, "outputProduced")
    consumed = (_part_of(resource, "compressor") or 0) + (
        _part_of(resource, "eheater") or 0
    )
    if produced is None or not consumed:
        return None
    return round(produced / consumed, 2)


def _is_electric_heat_pump(resource: Resource) -> bool:
    """Return whether all the heat comes from a compressor or electric heater."""
    return (
        _part_of(resource, "compressor") is not None
        and _part_of(resource, "outputProduced") is not None
        and not _part_of(resource, "burner")
    )


@dataclass(frozen=True, kw_only=True)
class BoschSensorDescription(BoschEntityDescription, SensorEntityDescription):
    """Describe a sensor."""

    value_fn: Callable[[Resource], Value] = _number
    attributes_fn: Callable[[Resource], dict[str, Any]] | None = None
    # Leave the sensor disabled if the system has no value for it at first.
    needs_value: bool = False


def _temperature(
    key: str, path: str, part: Part = Part.SYSTEM, **kwargs: Any
) -> BoschSensorDescription:
    return BoschSensorDescription(
        key=key,
        translation_key=key,
        path=path,
        part=part,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
        **kwargs,
    )


def _diagnostic(description: BoschSensorDescription) -> BoschSensorDescription:
    return replace(
        description,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    )


def _enum(
    key: str, path: str, options: list[str], part: Part = Part.SYSTEM, **kwargs: Any
) -> BoschSensorDescription:
    return BoschSensorDescription(
        key=key,
        translation_key=key,
        path=path,
        part=part,
        device_class=SensorDeviceClass.ENUM,
        options=options,
        **{"value_fn": _option, **kwargs},
    )


def _power(key: str, path: str) -> BoschSensorDescription:
    return BoschSensorDescription(
        key=key,
        translation_key=key,
        path=path,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
    )


def _energy(key: str, path: str, part_key: str) -> BoschSensorDescription:
    return BoschSensorDescription(
        key=key,
        translation_key=key,
        path=path,
        counter=True,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        exists_fn=lambda resource: _part_of(resource, part_key) is not None,
        value_fn=lambda resource: _part_of(resource, part_key),
    )


_CIRCUIT_STATES = ["off", "heating", "dhw", "pool", "pool_heat", "defrost", "alarm"]
_TOTAL = "/heatSources/emon/totalConsumption"
_HEATING = "/heatSources/emon/chConsumption"
_DHW = "/heatSources/emon/dhwConsumption"
_COOLING = "/heatSources/emon/coolingConsumption"
_REFRIGERANT = "/heatSources/hs1/refrigerant"

SENSORS = (
    _temperature("outdoor_temperature", "/system/sensors/temperatures/outdoor_t1"),
    _temperature("supply_temperature", "/heatSources/actualSupplyTemperature"),
    _temperature("supply_setpoint", "/heatSources/currentSupplySetpoint"),
    _temperature("return_temperature", "/heatSources/returnTemperature"),
    _enum(
        "heat_demand",
        "/heatSources/actualHeatDemand",
        ["none", "ch", "dhw", "ch_dhw", "frost"],
        value_fn=_heat_demand,
    ),
    _enum(
        "compressor_status",
        f"{_REFRIGERANT}/status",
        [*_CIRCUIT_STATES, "cooling"],
    ),
    BoschSensorDescription(
        key="compressor_speed",
        translation_key="compressor_speed",
        path=f"{_REFRIGERANT}/compressorActualSpeed",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    _power("compressor_power", "/heatSources/compressor/powerElecActual"),
    _enum(
        "electric_heater_status", "/heatSources/Source/eHeater/status", _CIRCUIT_STATES
    ),
    _power("electric_heater_power", "/heatSources/eHeater/powerElecActual"),
    BoschSensorDescription(
        key="active_faults",
        translation_key="active_faults",
        path="/notifications",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda resource: len(resource.get("values") or []),
        attributes_fn=lambda resource: {
            "faults": [
                f"{fault.get('dcd', '')} {fault.get('ccd', '')}".strip()
                for fault in resource.get("values") or []
                if isinstance(fault, dict)
            ]
        },
    ),
    # Heating circuits
    _temperature(
        "room_setpoint",
        "/heatingCircuits/{id}/currentRoomSetpoint",
        Part.HEATING_CIRCUIT,
    ),
    _temperature(
        "room_temperature",
        "/heatingCircuits/{id}/roomtemperature",
        Part.HEATING_CIRCUIT,
        needs_value=True,
    ),
    _enum(
        "heating_mode",
        "/heatingCircuits/{id}/operationMode",
        ["auto", "manual"],
        Part.HEATING_CIRCUIT,
    ),
    _enum(
        "season",
        "/heatingCircuits/{id}/currentSuWiMode",
        ["forced", "off", "cooling"],
        Part.HEATING_CIRCUIT,
    ),
    # Hot water
    _temperature("dhw_temperature", "/dhwCircuits/{id}/actualTemp", Part.DHW_CIRCUIT),
    _temperature("dhw_setpoint", "/dhwCircuits/{id}/currentSetpoint", Part.DHW_CIRCUIT),
    _enum(
        "dhw_mode",
        "/dhwCircuits/{id}/operationMode",
        ["off", "low", "high", "ownprogram", "eco"],
        Part.DHW_CIRCUIT,
    ),
    # Counters
    _energy("compressor_energy", _TOTAL, "compressor"),
    _energy("compressor_energy_heating", _HEATING, "compressor"),
    _energy("compressor_energy_dhw", _DHW, "compressor"),
    _energy("electric_heater_energy", _TOTAL, "eheater"),
    _energy("heat_produced", _TOTAL, "outputProduced"),
    _energy("heat_produced_heating", _HEATING, "outputProduced"),
    _energy("heat_produced_dhw", _DHW, "outputProduced"),
    BoschSensorDescription(
        key="performance_factor",
        translation_key="performance_factor",
        path=_TOTAL,
        counter=True,
        state_class=SensorStateClass.MEASUREMENT,
        exists_fn=_is_electric_heat_pump,
        value_fn=_performance_factor,
    ),
    BoschSensorDescription(
        key="compressor_starts",
        translation_key="compressor_starts",
        path="/heatSources/hs1/numberOfStarts",
        counter=True,
        state_class=SensorStateClass.TOTAL_INCREASING,
        exists_fn=lambda resource: _part_of(resource, "total") is not None,
        value_fn=lambda resource: _part_of(resource, "total"),
    ),
    BoschSensorDescription(
        key="compressor_hours",
        translation_key="compressor_hours",
        path="/heatSources/hs1/workingTime",
        counter=True,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=0,
        exists_fn=lambda resource: _part_of(resource, "total") is not None,
        value_fn=lambda resource: _part_of(resource, "total"),
    ),
    # Diagnostics, disabled by default
    *(
        _diagnostic(_temperature(key, path))
        for key, path in (
            ("condenser_temperature", "/heatSources/hs1/supplyFlowCondenserTemp"),
            ("compressor_temperature", f"{_REFRIGERANT}/compressorTemp"),
            ("hot_gas_temperature", f"{_REFRIGERANT}/hotGasTemp"),
            ("suction_gas_temperature", f"{_REFRIGERANT}/suctionGasTemp"),
            ("liquid_line_temperature", f"{_REFRIGERANT}/liquidPipeHeatingTemp"),
            ("high_pressure_temperature", f"{_REFRIGERANT}/highPressureTemp"),
            ("low_pressure_temperature", f"{_REFRIGERANT}/lowPressureTemp"),
            ("evaporator_temperature", "/heatSources/sensors/evaporatorTemp_tl2"),
            ("cylinder_temperature", "/heatSources/dhw/cylinderTemperature"),
            ("additional_heater_temperature", "/heatSources/additionalHeater/flowTemp"),
        )
    ),
    _diagnostic(
        BoschSensorDescription(
            key="circulation_pump_speed",
            translation_key="circulation_pump_speed",
            path=f"{_REFRIGERANT}/heatCarrierPumpSpeed",
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
        )
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BoschConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    data = entry.runtime_data
    async_add_entities(
        BoschSensor(coordinator, data, description, circuit)
        for coordinator, description, circuit in available_entities(data, SENSORS)
    )


class BoschSensor(BoschEntity[BoschSensorDescription], SensorEntity):
    """A sensor of the heating system."""

    def __init__(
        self,
        coordinator: BoschCoordinator,
        data: BoschData,
        description: BoschSensorDescription,
        circuit: str,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, data, description, circuit)
        self._highest: float | int | None = None
        self._dropped = False
        self._update_value()
        if description.needs_value and self._attr_native_value is None:
            self._attr_entity_registry_enabled_default = False

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Take over new data."""
        if self.coordinator.last_update_success:
            self._update_value()
        super()._handle_coordinator_update()

    def _update_value(self) -> None:
        description = self.entity_description
        if (resource := self.resource) is None:
            self._attr_native_value = None
            return
        value = description.value_fn(resource)
        if description.state_class is SensorStateClass.TOTAL_INCREASING:
            value = self._confirm_drop(value)
        elif description.options is not None:
            value = self._known_option(value)
        self._attr_native_value = value
        if description.attributes_fn:
            self._attr_extra_state_attributes = description.attributes_fn(resource)

    def _known_option(self, value: Value) -> Value:
        """Accept values that are not documented for this resource."""
        options = self.entity_description.options or []
        if value is not None and value not in options:
            self._attr_options = [*options, str(value)]
        return value

    def _confirm_drop(self, value: Value) -> Value:
        """Ignore a counter that drops for a single reading.

        Statistics take a drop for a reset, so a stray zero would add the whole
        counter once more when the correct value returns.
        """
        if not isinstance(value, int | float):
            return None
        if self._highest is not None and value < self._highest and not self._dropped:
            self._dropped = True
            return None
        self._highest = value
        self._dropped = False
        return value
