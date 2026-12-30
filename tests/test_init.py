"""Tests for setup, reading and the entities."""

from datetime import UTC, datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.bosch_homecomfort.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .conftest import API_KEY, GATEWAY_ID, FakeApi

COMPRESSOR = "/heatSources/emon/totalConsumption"


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _advance(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, **delta: float
) -> None:
    freezer.tick(timedelta(**delta) + timedelta(seconds=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


def _entity_id(hass: HomeAssistant, key: str, platform: str = "sensor") -> str:
    entity_id = er.async_get(hass).async_get_entity_id(
        platform, "bosch_homecomfort", f"{GATEWAY_ID}_{key}"
    )
    assert entity_id, key
    return entity_id


def _state(hass: HomeAssistant, key: str, platform: str = "sensor") -> str:
    state = hass.states.get(_entity_id(hass, key, platform))
    assert state, key
    return state.state


async def test_values(
    hass: HomeAssistant, api: FakeApi, entry: MockConfigEntry
) -> None:
    """Every enabled sensor shows the value the gateway returned."""
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    expected = {
        "outdoor_temperature": "8.7",
        "supply_temperature": "28.0",
        "supply_setpoint": "34.0",
        "return_temperature": "32.0",
        "heat_demand": "ch",
        "compressor_status": "off",
        "compressor_speed": "0",
        "compressor_power": "0.0",
        "electric_heater_status": "off",
        "electric_heater_power": "0.0",
        "active_faults": "0",
        "hc1_room_setpoint": "20.0",
        "hc1_heating_mode": "auto",
        "hc1_season": "forced",
        "dhw1_dhw_temperature": "46.0",
        "dhw1_dhw_setpoint": "55.0",
        "dhw1_dhw_mode": "low",
        "compressor_energy": "19072",
        "compressor_energy_heating": "17429",
        "compressor_energy_dhw": "1634",
        "electric_heater_energy": "239",
        "heat_produced": "56290",
        "heat_produced_heating": "51460",
        "heat_produced_dhw": "4821",
        "performance_factor": "2.91",
        "compressor_starts": "3789",
    }
    assert {key: _state(hass, key) for key in expected} == expected
    assert float(_state(hass, "compressor_hours")) == pytest.approx(13784.1, abs=0.1)
    assert _state(hass, "dhw1_extra_hot_water", "binary_sensor") == "off"
    # Those 27 sensors and one binary sensor are all that is enabled.
    assert len(hass.states.async_all()) == 28


async def test_disabled_entities(
    hass: HomeAssistant, api: FakeApi, entry: MockConfigEntry
) -> None:
    """Diagnostics and the missing room sensor start disabled."""
    await _setup(hass, entry)
    registry = er.async_get(hass)
    disabled = {
        item.unique_id.removeprefix(f"{GATEWAY_ID}_")
        for item in er.async_entries_for_config_entry(registry, entry.entry_id)
        if item.disabled
    }
    assert len(disabled) == 12
    assert "hc1_room_temperature" in disabled


async def test_room_sensor_enabled_when_present(
    hass: HomeAssistant, api: FakeApi, entry: MockConfigEntry
) -> None:
    """A connected room sensor is enabled, and unknown once it is lost."""
    resource = api.resources["/heatingCircuits/hc1/roomtemperature"]
    resource["value"] = 21.5
    await _setup(hass, entry)
    assert _state(hass, "hc1_room_temperature") == "21.5"
    resource["value"] = -32768.0
    await entry.runtime_data.operating.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, "hc1_room_temperature") == "unknown"


async def test_devices(
    hass: HomeAssistant, api: FakeApi, entry: MockConfigEntry
) -> None:
    """Circuits are devices of their own, connected to the heat pump."""
    await _setup(hass, entry)
    devices = {
        device.name: device
        for device in dr.async_entries_for_config_entry(
            dr.async_get(hass), entry.entry_id
        )
    }
    assert set(devices) == {"Heat pump", "Heating circuit 1", "Hot water 1"}
    main = devices["Heat pump"]
    assert (main.model, main.sw_version) == ("K30RF", "16.00.01")
    assert devices["Hot water 1"].via_device_id == main.id


async def test_second_circuit(
    hass: HomeAssistant, api: FakeApi, entry: MockConfigEntry
) -> None:
    """More circuits get entities of their own."""
    api.resources["/heatingCircuits"]["references"].append(
        {"id": "/heatingCircuits/hc2"}
    )
    for path in [path for path in api.resources if "/hc1/" in path]:
        other = path.replace("hc1", "hc2")
        api.resources[other] = {**api.resources[path], "id": other}
    await _setup(hass, entry)
    assert _state(hass, "hc2_heating_mode") == "auto"


async def test_request_budget(
    hass: HomeAssistant,
    api: FakeApi,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A day of normal operation stays well below the limit of 1000 requests."""
    freezer.move_to("2026-12-29 10:07:00+00:00")
    await _setup(hass, entry)
    assert len(api.queries) <= 6
    api.queries.clear()
    await _advance(hass, freezer, minutes=5)
    assert len(api.queries) == 2
    read = {path for query in api.queries for path in query}
    assert "/heatSources/hs1/refrigerant/hotGasTemp" not in read
    assert COMPRESSOR not in read
    api.queries.clear()
    await _advance(hass, freezer, minutes=60)
    assert len(api.queries) == 3

    operating = entry.runtime_data.operating
    for resources, minimum in ((20, 300), (30, 300), (40, 390), (90, 880)):
        operating._adapt_interval(resources)
        assert operating.update_interval >= timedelta(seconds=minimum)
        requests = 86400 / operating.update_interval.total_seconds()
        assert requests * -(-resources // 10) <= 881


async def test_counter_times(
    hass: HomeAssistant,
    api: FakeApi,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Counters are read at :25 and :55, whenever the entry was set up."""
    start = datetime(2026, 12, 29, 10, 7, 30, tzinfo=UTC)
    freezer.move_to(start)
    await _setup(hass, entry)
    assert any(COMPRESSOR in query for query in api.queries)
    api.queries.clear()

    read_at = []
    now = start
    while now < start + timedelta(days=1):
        now += timedelta(seconds=10)
        before = len(api.queries)
        freezer.move_to(now)
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)
        if any(COMPRESSOR in query for query in api.queries[before:]):
            read_at.append((now.hour, now.minute))
    hours = [hour % 24 for hour in range(10, 34)]
    assert read_at == [(hour, minute) for hour in hours for minute in (25, 55)]
    # 288 readings of operating values, two requests each, and 48 of counters.
    assert 620 <= len(api.queries) <= 624


async def test_counters_after_problems(
    hass: HomeAssistant,
    api: FakeApi,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A failed or an extra reading does not move the fixed times."""
    freezer.move_to("2026-12-29 10:07:00+00:00")
    await _setup(hass, entry)
    counters = entry.runtime_data.counters
    api.status = 503
    await _advance(hass, freezer, minutes=18)
    assert not counters.last_update_success
    # Two more attempts, then the next fixed time.
    for _ in range(2):
        assert counters.update_interval == timedelta(minutes=1)
        await _advance(hass, freezer, minutes=1)
    assert not counters.last_update_success
    assert timedelta(minutes=27) < counters.update_interval < timedelta(minutes=28)
    api.status = 200
    await _advance(hass, freezer, minutes=28)
    assert counters.last_update_success
    freezer.move_to("2026-12-29 11:10:00+00:00")
    await counters.async_refresh()
    assert counters.update_interval == timedelta(minutes=15, seconds=1)


async def test_counter_retry_before_full_hour(
    hass: HomeAssistant,
    api: FakeApi,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A short outage at :55 is over in time for the hourly statistics."""
    freezer.move_to("2026-12-29 10:54:00+00:00")
    await _setup(hass, entry)
    api.status = 504
    await _advance(hass, freezer, minutes=1)
    assert _state(hass, "compressor_energy") == "unavailable"
    api.status = 200
    await _advance(hass, freezer, minutes=1)
    assert _state(hass, "compressor_energy") == "19072"
    # The next outage gets all its attempts again.
    counters = entry.runtime_data.counters
    assert timedelta(minutes=28) < counters.update_interval < timedelta(minutes=29)
    assert counters._retries == 0


async def test_counter_rate_limit(
    hass: HomeAssistant,
    api: FakeApi,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A rate limit is not answered with quick attempts."""
    freezer.move_to("2026-12-29 10:54:00+00:00")
    await _setup(hass, entry)
    api.status = 429
    api.headers = {"Retry-After": "600"}
    await _advance(hass, freezer, minutes=1)
    api.status = 200
    api.headers = {}
    api.queries.clear()
    await _advance(hass, freezer, minutes=8)
    assert not any(COMPRESSOR in query for query in api.queries)
    await _advance(hass, freezer, minutes=2)
    assert any(COMPRESSOR in query for query in api.queries)


@pytest.mark.parametrize("status", [500, 503, 504])
async def test_outage(
    hass: HomeAssistant,
    api: FakeApi,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    status: int,
) -> None:
    """During an outage entities are unavailable and recover on their own."""
    await _setup(hass, entry)
    api.status = status
    await _advance(hass, freezer, minutes=5)
    assert _state(hass, "outdoor_temperature") == "unavailable"
    api.status = 200
    await _advance(hass, freezer, minutes=5)
    assert _state(hass, "outdoor_temperature") == "8.7"


async def test_rate_limit(
    hass: HomeAssistant,
    api: FakeApi,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """After a rate limit the next request waits as long as the API asks."""
    # Away from the fixed times of the counters, which are read separately.
    freezer.move_to("2026-12-29 10:00:00+00:00")
    await _setup(hass, entry)
    api.status = 429
    api.headers = {"Retry-After": "3600"}
    await _advance(hass, freezer, minutes=5)
    assert _state(hass, "outdoor_temperature") == "unavailable"
    api.status = 200
    api.headers = {}
    api.queries.clear()
    await _advance(hass, freezer, minutes=10)
    assert api.queries == []
    await _advance(hass, freezer, minutes=51)
    assert _state(hass, "outdoor_temperature") == "8.7"


async def test_expired_key(
    hass: HomeAssistant,
    api: FakeApi,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """An expired key asks the user for a new one."""
    await _setup(hass, entry)
    api.status = 401
    await _advance(hass, freezer, minutes=5)
    flows = hass.config_entries.flow.async_progress()
    assert [flow["step_id"] for flow in flows] == ["reauth_confirm"]


@pytest.mark.parametrize(
    ("status", "state"),
    [
        (401, ConfigEntryState.SETUP_ERROR),
        (429, ConfigEntryState.SETUP_RETRY),
        (504, ConfigEntryState.SETUP_RETRY),
    ],
)
async def test_setup_fails(
    hass: HomeAssistant,
    api: FakeApi,
    entry: MockConfigEntry,
    status: int,
    state: ConfigEntryState,
) -> None:
    """Problems during setup are retried, except for a refused key."""
    api.status = status
    await _setup(hass, entry)
    assert entry.state is state


async def test_unknown_path_does_not_spoil_batch(
    hass: HomeAssistant, api: FakeApi, entry: MockConfigEntry
) -> None:
    """One path the API rejects costs only its own entity, and only once."""
    path = "/heatSources/returnTemperature"
    api.errors[path] = 400
    await _setup(hass, entry)
    assert _state(hass, "supply_temperature") == "28.0"
    assert path not in entry.runtime_data.operating.supported
    api.queries.clear()
    await entry.runtime_data.operating.async_refresh()
    assert len(api.queries) == 2


async def test_counter_ignores_stray_zero(
    hass: HomeAssistant, api: FakeApi, entry: MockConfigEntry
) -> None:
    """A single zero must not look like a reset of the energy meter."""
    await _setup(hass, entry)
    counters = entry.runtime_data.counters
    good = api.resources[COMPRESSOR]
    zero = {
        **good,
        "values": [{"outputProduced": 0}, {"eheater": 0}, {"compressor": 0}],
    }

    async def read(resource: dict) -> str:
        api.resources[COMPRESSOR] = resource
        await counters.async_refresh()
        await hass.async_block_till_done()
        return _state(hass, "compressor_energy")

    assert await read(zero) == "unknown"
    assert await read(good) == "19072"
    assert await read(zero) == "unknown"
    # A drop that lasts is a real reset, for example after a repair.
    assert await read(zero) == "0"


async def test_faults_and_undocumented_values(
    hass: HomeAssistant, api: FakeApi, entry: MockConfigEntry
) -> None:
    """Faults are listed and new text values do not break a sensor."""
    api.resources["/notifications"]["values"] = [
        {"dcd": "4U", "ccd": 521, "orig": "8", "dlv": "8", "fc": "4"}
    ]
    api.resources["/dhwCircuits/dhw1/operationMode"]["value"] = "Holiday"
    api.resources["/heatSources/actualHeatDemand"]["values"] = ["ch", "dhw"]
    await _setup(hass, entry)
    state = hass.states.get(_entity_id(hass, "active_faults"))
    assert state.state == "1"
    assert state.attributes["faults"] == ["4U 521"]
    assert _state(hass, "dhw1_dhw_mode") == "holiday"
    assert _state(hass, "heat_demand") == "ch_dhw"


async def test_unload_and_diagnostics(
    hass: HomeAssistant, api: FakeApi, entry: MockConfigEntry
) -> None:
    """Diagnostics hide the key and gateway ID, and the entry unloads."""
    await _setup(hass, entry)
    text = str(await async_get_config_entry_diagnostics(hass, entry))
    assert API_KEY not in text
    assert GATEWAY_ID not in text
    assert "actualSupplyTemperature" in text
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
