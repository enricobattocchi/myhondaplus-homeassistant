"""Targeted coverage tests for helpers and platform edge cases."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import voluptuous as vol
from homeassistant.const import PERCENTAGE
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityDescription
from pymyhondaplus.api import (
    EVStatus,
    HondaAPIError,
    HondaAuthError,
    UIConfiguration,
    Vehicle,
    VehicleCapabilities,
)

from custom_components.myhondaplus import (
    _build_model_name_from_vehicle,
    _cleanup_removed_vehicles,
    _fetch_vehicle_metadata,
    _schedule_car_refresh,
    _validate_days,
    _validate_time,
    async_unload_entry,
)
from custom_components.myhondaplus.binary_sensor import (
    async_setup_entry as binary_sensor_setup_entry,
)
from custom_components.myhondaplus.button import (
    BUTTON_DESCRIPTIONS,
    HondaButton,
)
from custom_components.myhondaplus.button import (
    async_setup_entry as button_setup_entry,
)
from custom_components.myhondaplus.config_flow import MyHondaPlusConfigFlow
from custom_components.myhondaplus.const import (
    CONF_CAR_REFRESH_INTERVAL,
    CONF_SCAN_INTERVAL,
    DEFAULT_CAR_REFRESH_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
)
from custom_components.myhondaplus.coordinator import (
    DashboardData,
    HondaDataUpdateCoordinator,
    HondaTripCoordinator,
)
from custom_components.myhondaplus.data import VehicleData
from custom_components.myhondaplus.device_tracker import (
    async_setup_entry as device_tracker_setup_entry,
)
from custom_components.myhondaplus.entity import MyHondaPlusEntity, to_bool
from custom_components.myhondaplus.lock import async_setup_entry as lock_setup_entry
from custom_components.myhondaplus.number import (
    NUMBER_DESCRIPTIONS,
    HondaChargeLimitNumber,
)
from custom_components.myhondaplus.number import (
    async_setup_entry as number_setup_entry,
)
from custom_components.myhondaplus.select import (
    HondaClimateDurationSelect,
    HondaClimateTempSelect,
)
from custom_components.myhondaplus.select import (
    async_setup_entry as select_setup_entry,
)
from custom_components.myhondaplus.sensor import (
    SENSOR_DESCRIPTIONS,
    TRIP_SENSOR_DESCRIPTIONS,
    HondaGeofenceSensor,
    HondaSensor,
    HondaSensorDescription,
    HondaTripSensor,
    _resolve_unit,
    _sensor_enabled,
)
from custom_components.myhondaplus.sensor import (
    async_setup_entry as sensor_setup_entry,
)
from custom_components.myhondaplus.switch import (
    HondaAutoRefreshSwitch,
    HondaChargeSwitch,
    HondaClimateSwitch,
    HondaDefrostSwitch,
)
from custom_components.myhondaplus.switch import (
    async_setup_entry as switch_setup_entry,
)

from .conftest import (
    MOCK_DASHBOARD_DATA,
    MOCK_ENTRY_DATA,
    MOCK_VEHICLE_NAME,
    MOCK_VIN,
)


def _make_hass_mock():
    """Return a MagicMock for hass that properly closes unawaited coroutines."""
    hass = MagicMock()
    hass.async_create_task = lambda coro: coro.close()
    return hass


_UNSET = object()


def _make_entry_with_vehicles(
    coordinator, trip_coordinator=_UNSET, fuel_type="E", capabilities=None
):
    """Create a mock entry with the new vehicles-based runtime_data.

    Pass ``trip_coordinator=None`` to simulate ``journey_history=False`` —
    the helper distinguishes "not provided" (defaults to MagicMock) from
    "explicitly None" (sticks).
    """
    if trip_coordinator is _UNSET:
        trip_coordinator = MagicMock()
    kwargs = {
        "coordinator": coordinator,
        "trip_coordinator": trip_coordinator,
        "vin": MOCK_VIN,
        "vehicle_name": MOCK_VEHICLE_NAME,
        "fuel_type": fuel_type,
    }
    if capabilities is not None:
        kwargs["capabilities"] = capabilities
    vd = VehicleData(**kwargs)
    return SimpleNamespace(
        runtime_data=SimpleNamespace(
            vehicles={MOCK_VIN: vd},
            api=MagicMock(),
        ),
        data=dict(MOCK_ENTRY_DATA),
    )


def make_base_entity(coordinator, key="test_key", vehicle_name=MOCK_VEHICLE_NAME):
    desc = EntityDescription(key=key)
    entity = MyHondaPlusEntity(coordinator, desc, MOCK_VIN, vehicle_name, "E")
    entity.hass = _make_hass_mock()
    return entity


def make_button(coordinator, key):
    desc = next(d for d in BUTTON_DESCRIPTIONS if d.key == key)
    entity = HondaButton(coordinator, desc, MOCK_VIN, MOCK_VEHICLE_NAME, "E")
    entity.hass = _make_hass_mock()
    return entity


def make_number(coordinator, key):
    desc = next(d for d in NUMBER_DESCRIPTIONS if d.key == key)
    entity = HondaChargeLimitNumber(coordinator, desc, MOCK_VIN, MOCK_VEHICLE_NAME, "E")
    entity.hass = _make_hass_mock()
    return entity


def make_sensor(coordinator, key):
    desc = next(d for d in SENSOR_DESCRIPTIONS if d.key == key)
    entity = HondaSensor(coordinator, desc, MOCK_VIN, MOCK_VEHICLE_NAME, "E")
    entity.hass = _make_hass_mock()
    return entity


def make_trip_sensor(coordinator, key):
    desc = next(d for d in TRIP_SENSOR_DESCRIPTIONS if d.key == key)
    entity = HondaTripSensor(coordinator, desc, MOCK_VIN, MOCK_VEHICLE_NAME, "E")
    entity.hass = _make_hass_mock()
    return entity


class TestHelpers:
    def test_validate_days_non_string(self):
        with pytest.raises(vol.Invalid):
            _validate_days(123)

    def test_validate_days_empty(self):
        with pytest.raises(vol.Invalid):
            _validate_days(" , ")

    def test_validate_time_non_string(self):
        with pytest.raises(vol.Invalid):
            _validate_time(123)

    def test_to_bool_numeric(self):
        assert to_bool(1) is True
        assert to_bool(0) is False

    def test_latitude_longitude_zero_returns_none(self):
        """Verify device tracker returns None for zero coordinates."""
        from custom_components.myhondaplus.device_tracker import HondaDeviceTracker

        tracker = HondaDeviceTracker.__new__(HondaDeviceTracker)
        coordinator = MagicMock()
        coordinator.data.latitude = 0.0
        coordinator.data.longitude = 0.0
        tracker.coordinator = coordinator
        assert tracker.latitude is None
        assert tracker.longitude is None


class TestEntityHelpers:
    @pytest.mark.asyncio
    async def test_schedule_refresh_replaces_existing_timer(self, mock_coordinator):
        entity = make_base_entity(mock_coordinator)
        old_unsub = MagicMock()
        entity._refresh_unsub = old_unsub
        new_unsub = MagicMock()
        with patch(
            "custom_components.myhondaplus.entity.async_call_later",
            return_value=new_unsub,
        ) as call_later:
            entity._schedule_refresh(15)
        old_unsub.assert_called_once()
        call_later.assert_called_once()
        assert entity._refresh_unsub is new_unsub

    @pytest.mark.asyncio
    async def test_async_will_remove_from_hass_cancels_timer(self, mock_coordinator):
        entity = make_base_entity(mock_coordinator)
        unsub = MagicMock()
        entity._refresh_unsub = unsub
        with patch(
            "homeassistant.helpers.update_coordinator.CoordinatorEntity.async_will_remove_from_hass",
            AsyncMock(),
        ) as super_remove:
            await entity.async_will_remove_from_hass()
        unsub.assert_called_once()
        assert entity._refresh_unsub is None
        super_remove.assert_awaited_once()

    def test_do_refresh_creates_task(self, mock_coordinator):
        entity = make_base_entity(mock_coordinator)
        entity.hass = MagicMock()
        entity.hass.async_create_task = MagicMock(side_effect=lambda coro: coro.close())
        entity._refresh_unsub = MagicMock()
        entity._do_refresh(None)
        assert entity._refresh_unsub is None
        entity.hass.async_create_task.assert_called_once()


class TestButtonCoverage:
    @pytest.mark.asyncio
    async def test_button_platform_setup_entry(self):
        coordinator = SimpleNamespace(entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)))
        entry = _make_entry_with_vehicles(coordinator)
        added = []

        await button_setup_entry(None, entry, added.extend)

        assert len(added) == len(BUTTON_DESCRIPTIONS)
        assert {entity.entity_description.key for entity in added} == {
            description.key for description in BUTTON_DESCRIPTIONS
        }


def _preset_sensors():
    """Return the sensors of a vehicle without numeric climate control."""
    return [d for d in SENSOR_DESCRIPTIONS if d.specific_temperature is not True]


class TestPlatformSetupCoverage:
    @pytest.mark.asyncio
    async def test_binary_sensor_platform_setup_entry(self):
        coordinator = SimpleNamespace(entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)))
        entry = _make_entry_with_vehicles(coordinator)
        added = []

        await binary_sensor_setup_entry(None, entry, added.extend)

        assert len(added) == 8

    @pytest.mark.asyncio
    @pytest.mark.parametrize("fuel_type", ["E", "X", "G"])
    async def test_binary_sensor_status_without_remote_capabilities(self, fuel_type):
        coordinator = SimpleNamespace(entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)))
        entry = _make_entry_with_vehicles(
            coordinator, fuel_type=fuel_type, capabilities=VehicleCapabilities()
        )
        added = []

        await binary_sensor_setup_entry(None, entry, added.extend)

        added_keys = {entity.entity_description.key for entity in added}
        assert {"doors_locked", "doors_open", "hood", "trunk"} <= added_keys
        # Issue #68: climate readings are placeholders without remote climate.
        assert not {"climate_active", "climate_defrost"} & added_keys

    @pytest.mark.asyncio
    async def test_device_tracker_platform_setup_entry(self):
        coordinator = SimpleNamespace(entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)))
        entry = _make_entry_with_vehicles(coordinator)
        added = []

        await device_tracker_setup_entry(None, entry, added.extend)

        assert len(added) == 1
        assert added[0]._vin == MOCK_VIN

    @pytest.mark.asyncio
    async def test_device_tracker_setup_entry_no_capability(self):
        """Issue #25: device_tracker registers even when car_finder=False."""
        coordinator = SimpleNamespace(entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)))
        entry = _make_entry_with_vehicles(
            coordinator, capabilities=VehicleCapabilities()
        )
        added = []

        await device_tracker_setup_entry(None, entry, added.extend)

        assert len(added) == 1

    @pytest.mark.asyncio
    async def test_lock_platform_setup_entry(self):
        coordinator = SimpleNamespace(entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)))
        entry = _make_entry_with_vehicles(coordinator)
        added = []

        await lock_setup_entry(None, entry, added.extend)

        assert len(added) == 1
        assert added[0]._vehicle_name == MOCK_VEHICLE_NAME

    @pytest.mark.asyncio
    async def test_number_platform_setup_entry(self):
        coordinator = SimpleNamespace(entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)))
        entry = _make_entry_with_vehicles(coordinator)
        added = []

        await number_setup_entry(None, entry, added.extend)

        assert len(added) == len(NUMBER_DESCRIPTIONS)

    @pytest.mark.asyncio
    async def test_select_platform_setup_entry(self):
        coordinator = SimpleNamespace(entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)))
        entry = _make_entry_with_vehicles(coordinator)
        added = []

        await select_setup_entry(None, entry, added.extend)

        assert len(added) == 2

    @pytest.mark.asyncio
    async def test_sensor_platform_setup_entry(self):
        coordinator = SimpleNamespace(entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)))
        trip_coordinator = SimpleNamespace(
            entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA))
        )
        entry = _make_entry_with_vehicles(coordinator, trip_coordinator)
        added = []

        await sensor_setup_entry(None, entry, added.extend)

        # SENSOR_DESCRIPTIONS + TRIP_SENSOR_DESCRIPTIONS + geofence sensor
        assert len(added) == len(_preset_sensors()) + len(TRIP_SENSOR_DESCRIPTIONS) + 1

    @pytest.mark.asyncio
    async def test_sensor_platform_setup_entry_phev(self):
        """PHEV (fuel_type=X) gets the same sensor count as BEV."""
        coordinator = SimpleNamespace(entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)))
        trip_coordinator = SimpleNamespace(
            entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA))
        )
        entry = _make_entry_with_vehicles(
            coordinator, trip_coordinator, fuel_type="X"
        )
        added = []

        await sensor_setup_entry(None, entry, added.extend)

        # SENSOR_DESCRIPTIONS + TRIP_SENSOR_DESCRIPTIONS + geofence sensor
        assert len(added) == len(_preset_sensors()) + len(TRIP_SENSOR_DESCRIPTIONS) + 1
        added_keys = {e.entity_description.key for e in added}
        assert "home_away" in added_keys
        assert "ignition" in added_keys
        assert "interior_temp" in added_keys

    @pytest.mark.asyncio
    async def test_sensor_platform_setup_entry_ice_hides_ev_only(self):
        """ICE vehicle hides ev_only sensors but keeps the rest."""
        coordinator = SimpleNamespace(entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)))
        trip_coordinator = SimpleNamespace(
            entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA))
        )
        entry = _make_entry_with_vehicles(
            coordinator, trip_coordinator, fuel_type="G"
        )
        added = []

        await sensor_setup_entry(None, entry, added.extend)

        ev_only_count = sum(1 for d in SENSOR_DESCRIPTIONS if d.ev_only)
        # SENSOR_DESCRIPTIONS - ev_only + TRIP_SENSOR_DESCRIPTIONS + geofence sensor
        assert len(added) == (
            len(_preset_sensors()) - ev_only_count + len(TRIP_SENSOR_DESCRIPTIONS) + 1
        )
        added_keys = {e.entity_description.key for e in added}
        assert "battery_level" not in added_keys
        assert "charge_status" not in added_keys
        assert "home_away" not in added_keys
        assert "ignition" not in added_keys
        assert "interior_temp" not in added_keys
        assert "cabin_temp" in added_keys
        assert "odometer" in added_keys
        assert "cabin_temp" in added_keys

    @pytest.mark.asyncio
    async def test_sensor_platform_setup_entry_expired_subscription(self):
        """Non-climate read sensors register when all capabilities are False.

        Trip sensors are gated separately on ``trip_coordinator is None``,
        which simulates the ``journey_history=False`` setup path in
        ``__init__.py`` where the coordinator is not even instantiated.
        """
        coordinator = SimpleNamespace(entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)))
        entry = _make_entry_with_vehicles(
            coordinator, trip_coordinator=None, capabilities=VehicleCapabilities()
        )
        added = []

        await sensor_setup_entry(None, entry, added.extend)

        climate_keys = {"climate_temp", "climate_duration", "climate_schedule"}
        assert len(added) == len(_preset_sensors()) - len(climate_keys)
        added_keys = {e.entity_description.key for e in added}
        assert "battery_level" in added_keys
        assert "charge_status" in added_keys
        assert "cabin_temp" in added_keys
        assert not climate_keys & added_keys
        assert "charge_schedule" in added_keys
        # Trip sensors not registered when trip_coordinator is None
        assert "trips" not in added_keys
        assert "total_distance" not in added_keys

    @pytest.mark.asyncio
    async def test_switch_platform_setup_entry(self):
        coordinator = SimpleNamespace(entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)))
        entry = _make_entry_with_vehicles(coordinator)
        added = []

        await switch_setup_entry(None, entry, added.extend)

        assert len(added) == 4

    @pytest.mark.asyncio
    @pytest.mark.parametrize("fuel_type", ["E", "X", "G"])
    @pytest.mark.parametrize("remote_climate", [False, True])
    @pytest.mark.parametrize("remote_engine", [False, True])
    @pytest.mark.parametrize("specific_temperature", [False, True])
    @pytest.mark.parametrize("climate_schedule", [False, True])
    @pytest.mark.parametrize("hide_climate_settings", [False, True])
    async def test_climate_capability_gating(
        self,
        fuel_type,
        remote_climate,
        remote_engine,
        specific_temperature,
        climate_schedule,
        hide_climate_settings,
    ):
        """Issue #68: climate entities follow the climate capabilities."""
        coordinator = SimpleNamespace(entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)))
        entry = _make_entry_with_vehicles(
            coordinator,
            fuel_type=fuel_type,
            capabilities=VehicleCapabilities(
                remote_climate=remote_climate,
                remote_engine=remote_engine,
                specific_temperature=specific_temperature,
                climate_schedule=climate_schedule,
            ),
        )
        entry.runtime_data.vehicles[MOCK_VIN].ui_config = UIConfiguration(
            hide_climate_settings=hide_climate_settings,
            climate_temp_min=16.0,
            climate_temp_max=30.0,
            climate_temp_step=0.5,
        )
        sensors, binary_sensors, selects, switches, numbers = [], [], [], [], []

        await sensor_setup_entry(None, entry, sensors.extend)
        await binary_sensor_setup_entry(None, entry, binary_sensors.extend)
        await select_setup_entry(None, entry, selects.extend)
        await switch_setup_entry(None, entry, switches.extend)
        await number_setup_entry(None, entry, numbers.extend)

        sensor_keys = {e.entity_description.key for e in sensors}
        binary_keys = {e.entity_description.key for e in binary_sensors}
        assert ("climate_active" in binary_keys) is remote_climate
        assert ("climate_defrost" in binary_keys) is remote_climate
        assert {"doors_locked", "doors_open", "hood", "trunk"} <= binary_keys
        assert ("climate_temp" in sensor_keys) is (
            remote_climate and not specific_temperature
        )
        assert ("climate_target_temp" in sensor_keys) is (
            remote_climate and specific_temperature
        )
        settings_supported = remote_climate and not remote_engine
        assert ("climate_duration" in sensor_keys) is settings_supported
        assert ("climate_schedule" in sensor_keys) is climate_schedule
        assert {"cabin_temp", "odometer"} <= sensor_keys
        assert ("battery_level" in sensor_keys) is (fuel_type in {"E", "X"})

        settings_visible = settings_supported and not hide_climate_settings
        assert {e.entity_description.key for e in selects} == (
            {"climate_temp_setting", "climate_duration_setting"}
            if settings_visible
            else set()
        )
        switch_keys = {e.entity_description.key for e in switches}
        assert ("climate_defrost_setting" in switch_keys) is settings_visible
        assert ("climate" in switch_keys) is remote_climate
        assert "auto_refresh" in switch_keys
        number_keys = {e.entity_description.key for e in numbers}
        assert ("climate_temperature" in number_keys) is (
            remote_climate and specific_temperature
        )


class TestNumberCoverage:
    @pytest.mark.asyncio
    async def test_set_limit_no_update_on_failure(self):
        class FakeCoordinator:
            def __init__(self) -> None:
                self.data = replace(MOCK_DASHBOARD_DATA)
                self.api = SimpleNamespace(set_charge_limit=MagicMock())
                self.entry = SimpleNamespace(data=dict(MOCK_ENTRY_DATA))
                self.async_set_updated_data = MagicMock()

            async def async_send_command_and_wait(self, *args):
                return False

        coordinator = FakeCoordinator()
        description = next(
            d for d in NUMBER_DESCRIPTIONS if d.key == "charge_limit_home"
        )
        number = HondaChargeLimitNumber(
            coordinator,
            description,
            MOCK_VIN,
            MOCK_VEHICLE_NAME,
            "E",
        )
        await number.async_set_native_value(85)
        coordinator.async_set_updated_data.assert_not_called()


class TestSelectCoverage:
    @pytest.mark.asyncio
    async def test_temp_select_uses_default_duration_on_invalid_value(self):
        coordinator = SimpleNamespace(
            data=replace(MOCK_DASHBOARD_DATA, climate_duration=99),
            api=SimpleNamespace(set_climate_settings=MagicMock()),
            entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)),
            async_send_command_and_wait=AsyncMock(return_value=True),
            async_set_updated_data=MagicMock(),
        )
        entity = HondaClimateTempSelect(coordinator, MOCK_VIN, MOCK_VEHICLE_NAME, "E")
        entity.hass = SimpleNamespace(async_create_task=lambda coro: coro.close())
        await entity.async_select_option("cooler")
        args = coordinator.async_send_command_and_wait.call_args[0]
        assert args[3] == 30

    @pytest.mark.asyncio
    async def test_duration_select_uses_default_temp_on_invalid_value(self):
        coordinator = SimpleNamespace(
            data=replace(MOCK_DASHBOARD_DATA, climate_temp="weird"),
            api=SimpleNamespace(set_climate_settings=MagicMock()),
            entry=SimpleNamespace(data=dict(MOCK_ENTRY_DATA)),
            async_send_command_and_wait=AsyncMock(return_value=True),
            async_set_updated_data=MagicMock(),
        )
        entity = HondaClimateDurationSelect(
            coordinator, MOCK_VIN, MOCK_VEHICLE_NAME, "E"
        )
        entity.hass = SimpleNamespace(async_create_task=lambda coro: coro.close())
        await entity.async_select_option("10")
        args = coordinator.async_send_command_and_wait.call_args[0]
        assert args[2] == "normal"


class TestSwitchCoverage:
    @pytest.mark.asyncio
    async def test_climate_switch_no_update_on_failure(self, mock_coordinator):
        mock_coordinator.async_send_command_and_wait.return_value = False
        entity = HondaClimateSwitch(mock_coordinator, MOCK_VIN, MOCK_VEHICLE_NAME, "E")
        entity.hass = _make_hass_mock()
        await entity.async_turn_on()
        mock_coordinator.async_set_updated_data.assert_not_called()

    @pytest.mark.asyncio
    async def test_charge_switch_bool_and_failure_paths(self, mock_coordinator):
        entity = HondaChargeSwitch(mock_coordinator, MOCK_VIN, MOCK_VEHICLE_NAME, "E")
        entity.hass = _make_hass_mock()
        mock_coordinator.data.charge_status = True
        assert entity.is_on is True
        mock_coordinator.async_send_command_and_wait.return_value = False
        await entity.async_turn_off()
        mock_coordinator.async_set_updated_data.assert_not_called()

    @pytest.mark.asyncio
    async def test_defrost_switch_defaults_and_no_update_on_failure(
        self, mock_coordinator
    ):
        mock_coordinator.data.climate_temp = "bad"
        mock_coordinator.data.climate_duration = 99
        mock_coordinator.async_send_command_and_wait.return_value = False
        entity = HondaDefrostSwitch(mock_coordinator, MOCK_VIN, MOCK_VEHICLE_NAME, "E")
        entity.hass = _make_hass_mock()
        await entity.async_turn_off()
        args = mock_coordinator.async_send_command_and_wait.call_args[0]
        assert args[2] == "normal"
        assert args[3] == 30
        mock_coordinator.async_set_updated_data.assert_not_called()

    def test_auto_refresh_switch(self, mock_coordinator):
        vd = VehicleData(
            coordinator=mock_coordinator,
            trip_coordinator=MagicMock(),
            vin=MOCK_VIN,
            vehicle_name=MOCK_VEHICLE_NAME,
            fuel_type="E",
            car_refresh_enabled=False,
        )
        entity = HondaAutoRefreshSwitch(
            mock_coordinator, MOCK_VIN, MOCK_VEHICLE_NAME, "E", vd
        )
        entity.async_write_ha_state = MagicMock()
        assert entity.is_on is False

    @pytest.mark.asyncio
    async def test_auto_refresh_switch_toggle(self, mock_coordinator):
        vd = VehicleData(
            coordinator=mock_coordinator,
            trip_coordinator=MagicMock(),
            vin=MOCK_VIN,
            vehicle_name=MOCK_VEHICLE_NAME,
            fuel_type="E",
            car_refresh_enabled=False,
        )
        entity = HondaAutoRefreshSwitch(
            mock_coordinator, MOCK_VIN, MOCK_VEHICLE_NAME, "E", vd
        )
        entity.async_write_ha_state = MagicMock()
        await entity.async_turn_on()
        assert entity.is_on is True
        await entity.async_turn_off()
        assert entity.is_on is False
        assert entity.async_write_ha_state.call_count == 2


class TestSensorCoverage:
    def test_resolve_unit_defaults_and_unknown(self):
        desc = next(d for d in SENSOR_DESCRIPTIONS if d.key == "battery_level")
        assert _resolve_unit({}, desc) == PERCENTAGE

    def test_sensor_timestamp_parsing(self, mock_coordinator):
        entity = make_sensor(mock_coordinator, "timestamp")
        assert entity.native_value.year == 2026
        mock_coordinator.data.timestamp = "bad"
        assert entity.native_value is None

    def test_sensor_schedule_non_list(self, mock_coordinator):
        mock_coordinator.data.charge_schedule = "bad"
        entity = make_sensor(mock_coordinator, "charge_schedule")
        assert entity.native_value == 0
        assert entity.extra_state_attributes is None

    def test_trip_sensor_consumption_and_resolve_unit(self, mock_trip_coordinator):
        entity = make_trip_sensor(mock_trip_coordinator, "total_distance")
        assert entity.native_unit_of_measurement == "km"
        mock_trip_coordinator.data = {
            "avg_consumption": 12.3,
            "consumption_unit": "kWh/100km",
        }
        entity = make_trip_sensor(mock_trip_coordinator, "avg_consumption")
        assert entity.native_unit_of_measurement == "kWh/100km"


class TestCoordinatorCoverage:
    @pytest.mark.asyncio
    async def test_send_command_and_wait_false_command_id(self):
        coord = HondaDataUpdateCoordinator.__new__(HondaDataUpdateCoordinator)
        coord.async_send_command = AsyncMock(return_value="")
        result = await HondaDataUpdateCoordinator.async_send_command_and_wait(
            coord, MagicMock()
        )
        assert result is False

    @pytest.mark.asyncio
    async def test_send_command_and_wait_unsuccessful_logs_warning(self):
        coord = HondaDataUpdateCoordinator.__new__(HondaDataUpdateCoordinator)
        coord.async_send_command = AsyncMock(return_value="cmd")
        coord.hass = MagicMock()
        coord.api = MagicMock()
        coord._vehicle_name = MOCK_VEHICLE_NAME
        coord.hass.async_add_executor_job = AsyncMock(
            return_value=SimpleNamespace(
                success=False,
                status="timeout",
                timed_out=True,
                reason=None,
            ),
        )
        coord._translated_notification = AsyncMock(return_value="timeout msg")
        with patch("custom_components.myhondaplus.coordinator.LOGGER") as logger:
            with patch("custom_components.myhondaplus.coordinator.pn_async_create"):
                result = await HondaDataUpdateCoordinator.async_send_command_and_wait(
                    coord, MagicMock()
                )
        assert result is False
        logger.warning.assert_called_once()

    @pytest.mark.asyncio
    async def test_send_command_and_wait_timeout_without_notification(self):
        coord = HondaDataUpdateCoordinator.__new__(HondaDataUpdateCoordinator)
        coord.async_send_command = AsyncMock(return_value="cmd")
        coord.hass = MagicMock()
        coord.api = MagicMock()
        coord._vehicle_name = MOCK_VEHICLE_NAME
        coord._translated_notification = AsyncMock(return_value="timeout msg")
        coord.hass.async_add_executor_job = AsyncMock(
            return_value=SimpleNamespace(
                success=False,
                status="timeout",
                timed_out=True,
                reason=None,
            ),
        )
        with patch(
            "custom_components.myhondaplus.coordinator.pn_async_create"
        ) as pn_create:
            result = await HondaDataUpdateCoordinator.async_send_command_and_wait(
                coord,
                MagicMock(),
                notify_on_timeout=False,
            )
        assert result is False
        pn_create.assert_not_called()

    @pytest.mark.asyncio
    async def test_get_car_finder_location_api_failure_raises(self):
        coord = HondaDataUpdateCoordinator.__new__(HondaDataUpdateCoordinator)
        coord.vin = MOCK_VIN
        coord.hass = MagicMock()
        coord.api = MagicMock()
        coord._persist_tokens_if_changed = MagicMock()
        coord.async_send_command = AsyncMock(return_value="cmd")
        coord.hass.async_add_executor_job = AsyncMock(
            side_effect=HondaAPIError(500, "boom")
        )
        with pytest.raises(HomeAssistantError):
            await HondaDataUpdateCoordinator.async_get_car_finder_location(coord)

    def test_persist_tokens_is_noop(self):
        """Token persistence is now handled by the library's storage backend."""
        coord = HondaDataUpdateCoordinator.__new__(HondaDataUpdateCoordinator)
        coord.hass = MagicMock()
        HondaDataUpdateCoordinator._persist_tokens_if_changed(coord)
        coord.hass.config_entries.async_update_entry.assert_not_called()


class TestConfigEntryTokenStorage:
    """Tests for _ConfigEntryTokenStorage adapter."""

    def _make_storage(self):
        from custom_components.myhondaplus import _ConfigEntryTokenStorage

        hass = _make_hass_mock()
        entry = MagicMock()
        entry.data = dict(MOCK_ENTRY_DATA)
        storage = _ConfigEntryTokenStorage(hass, entry)
        return storage, hass, entry

    def test_load_tokens_returns_entry_data(self):
        storage, _, entry = self._make_storage()
        result = storage.load_tokens()
        assert result["access_token"] == "fake-access-token"
        assert result["refresh_token"] == "fake-refresh-token"
        assert result["personal_id"] == "fake-personal-id"
        assert result["user_id"] == "fake-user-id"

    def test_load_tokens_returns_none_when_no_access_token(self):
        storage, _, entry = self._make_storage()
        entry.data = {}
        assert storage.load_tokens() is None

    def test_save_tokens_schedules_update_on_event_loop(self):
        storage, hass, entry = self._make_storage()
        storage.save_tokens({
            "access_token": "new-access",
            "refresh_token": "new-refresh",
            "expires_at": 9999999.0,
        })
        hass.loop.call_soon_threadsafe.assert_called_once()

    def test_do_update_merges_with_latest_entry_data(self):
        """Token save must use current entry.data, not a stale snapshot."""
        storage, hass, entry = self._make_storage()
        # Simulate _fetch_vehicle_metadata updating entry.data after save_tokens
        # was called but before _do_update runs.
        entry.data = {**MOCK_ENTRY_DATA, "model": "HR-V"}
        token_fields = {
            "access_token": "new-access",
            "refresh_token": "new-refresh",
            "token_expires_at": 9999999.0,
        }
        storage._do_update(token_fields)
        call_args = hass.config_entries.async_update_entry.call_args
        written_data = call_args.kwargs.get("data", call_args[1].get("data"))
        # Must contain BOTH the model backfill AND the new tokens
        assert written_data["model"] == "HR-V"
        assert written_data["access_token"] == "new-access"
        assert written_data["refresh_token"] == "new-refresh"
        assert written_data["token_expires_at"] == 9999999.0
        # Must preserve other fields
        assert written_data["email"] == "test@example.com"


class TestUpdateListenerFiltering:
    """Tests for the options-only reload behavior."""

    @pytest.mark.asyncio
    async def test_token_only_update_does_not_reload(self):
        """Updating tokens in entry.data must not trigger a reload."""
        from custom_components.myhondaplus import async_setup_entry

        hass = _make_hass_mock()
        entry = MagicMock()
        entry.data = dict(MOCK_ENTRY_DATA)
        entry.options = {
            CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
            CONF_CAR_REFRESH_INTERVAL: DEFAULT_CAR_REFRESH_INTERVAL,
        }
        # Capture the update listener callback
        listeners = []
        entry.add_update_listener = MagicMock(side_effect=lambda cb: listeners.append(cb))
        entry.async_on_unload = MagicMock()

        with patch("custom_components.myhondaplus.HondaAPI") as mock_api_cls, \
             patch("custom_components.myhondaplus._fetch_vehicle_metadata", return_value={}), \
             patch("custom_components.myhondaplus._cleanup_removed_vehicles"), \
             patch("custom_components.myhondaplus._schedule_car_refresh"), \
             patch("custom_components.myhondaplus._update_device_models"), \
             patch("custom_components.myhondaplus._consolidate_duplicate_entries"):
            mock_api = MagicMock()
            mock_api_cls.return_value = mock_api
            mock_api.tokens = SimpleNamespace(
                access_token="a", refresh_token="r", expires_at=0,
                personal_id="p", user_id="u",
            )
            coordinator = MagicMock()
            coordinator._persist_tokens_if_changed = MagicMock()
            coordinator.async_config_entry_first_refresh = AsyncMock()
            trip_coordinator = MagicMock()
            trip_coordinator.async_config_entry_first_refresh = AsyncMock()
            with patch(
                "custom_components.myhondaplus.HondaDataUpdateCoordinator",
                return_value=coordinator,
            ), patch(
                "custom_components.myhondaplus.HondaTripCoordinator",
                return_value=trip_coordinator,
            ):
                hass.config_entries.async_forward_entry_setups = AsyncMock()
                await async_setup_entry(hass, entry)

        assert len(listeners) == 1
        on_update = listeners[0]

        # Simulate token-only change (options unchanged)
        hass.config_entries.async_reload = AsyncMock()
        await on_update(hass, entry)
        hass.config_entries.async_reload.assert_not_called()

    @pytest.mark.asyncio
    async def test_options_change_triggers_reload(self):
        """Changing options (e.g. scan interval) must trigger a reload."""
        from custom_components.myhondaplus import async_setup_entry

        hass = _make_hass_mock()
        entry = MagicMock()
        entry.data = dict(MOCK_ENTRY_DATA)
        entry.options = {
            CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
            CONF_CAR_REFRESH_INTERVAL: DEFAULT_CAR_REFRESH_INTERVAL,
        }
        listeners = []
        entry.add_update_listener = MagicMock(side_effect=lambda cb: listeners.append(cb))
        entry.async_on_unload = MagicMock()

        with patch("custom_components.myhondaplus.HondaAPI") as mock_api_cls, \
             patch("custom_components.myhondaplus._fetch_vehicle_metadata", return_value={}), \
             patch("custom_components.myhondaplus._cleanup_removed_vehicles"), \
             patch("custom_components.myhondaplus._schedule_car_refresh"), \
             patch("custom_components.myhondaplus._update_device_models"), \
             patch("custom_components.myhondaplus._consolidate_duplicate_entries"):
            mock_api = MagicMock()
            mock_api_cls.return_value = mock_api
            mock_api.tokens = SimpleNamespace(
                access_token="a", refresh_token="r", expires_at=0,
                personal_id="p", user_id="u",
            )
            coordinator = MagicMock()
            coordinator._persist_tokens_if_changed = MagicMock()
            coordinator.async_config_entry_first_refresh = AsyncMock()
            trip_coordinator = MagicMock()
            trip_coordinator.async_config_entry_first_refresh = AsyncMock()
            with patch(
                "custom_components.myhondaplus.HondaDataUpdateCoordinator",
                return_value=coordinator,
            ), patch(
                "custom_components.myhondaplus.HondaTripCoordinator",
                return_value=trip_coordinator,
            ):
                hass.config_entries.async_forward_entry_setups = AsyncMock()
                await async_setup_entry(hass, entry)

        assert len(listeners) == 1
        on_update = listeners[0]

        # Simulate options change
        entry.options = {
            CONF_SCAN_INTERVAL: 300,  # changed
            CONF_CAR_REFRESH_INTERVAL: DEFAULT_CAR_REFRESH_INTERVAL,
        }
        hass.config_entries.async_reload = AsyncMock()
        await on_update(hass, entry)
        hass.config_entries.async_reload.assert_called_once_with(entry.entry_id)


class TestCoordinatorCoveragePart2:
    """Continuation of coordinator tests (split for readability)."""

    def test_fetch_data_and_refresh_command(self):
        coord = HondaDataUpdateCoordinator.__new__(HondaDataUpdateCoordinator)
        coord.vin = MOCK_VIN
        coord.api = MagicMock()
        coord.geofence_enabled = False
        mock_ev = EVStatus(battery_level=42)
        with (
            patch(
                "custom_components.myhondaplus.coordinator.parse_ev_status",
                return_value=mock_ev,
            ),
            patch(
                "custom_components.myhondaplus.coordinator.parse_charge_schedule",
                return_value=["a"],
            ),
            patch(
                "custom_components.myhondaplus.coordinator.parse_climate_schedule",
                return_value=["b"],
            ),
        ):
            coord.api.get_dashboard_cached.return_value = {"dash": 1}
            coord.api.refresh_dashboard.return_value = "cmd-123"
            coord.api.wait_for_command.return_value = SimpleNamespace(success=True)
            result = HondaDataUpdateCoordinator._fetch_data(coord)
            assert isinstance(result, DashboardData)
            assert result.battery_level == 42
            assert result.charge_schedule == ["a"]
            assert result.climate_schedule == ["b"]
            assert HondaDataUpdateCoordinator._refresh_from_car(coord).success is True

    def test_trip_fetch_data_uses_main_coordinator_distance(self):
        coord = HondaTripCoordinator.__new__(HondaTripCoordinator)
        coord.vin = MOCK_VIN
        coord.api = MagicMock()
        coord._fuel_type = "E"
        coord._main_coordinator = MagicMock(data=replace(MOCK_DASHBOARD_DATA, distance_unit="miles"))
        with patch(
            "custom_components.myhondaplus.coordinator.compute_trip_stats",
            return_value={"ok": True},
        ) as compute:
            coord.api.get_all_trips.return_value = []
            result = HondaTripCoordinator._fetch_data(coord)
        assert result == {"ok": True}
        assert compute.call_args.kwargs["distance_unit"] == "miles"


class TestSchedulerCoverage:
    def test_schedule_car_refresh_disabled(self):
        hass = MagicMock()
        entry = MagicMock()
        entry.options = {"car_refresh_interval": 0}
        vd = VehicleData(
            coordinator=MagicMock(),
            trip_coordinator=MagicMock(),
            vin=MOCK_VIN,
            vehicle_name=MOCK_VEHICLE_NAME,
            fuel_type="E",
        )
        _schedule_car_refresh(hass, entry, vd)
        assert vd.car_refresh_unsub is None

    def test_schedule_car_refresh_enabled(self):
        hass = MagicMock()
        entry = MagicMock()
        entry.options = {"car_refresh_interval": 3600}
        vd = VehicleData(
            coordinator=MagicMock(),
            trip_coordinator=MagicMock(),
            vin=MOCK_VIN,
            vehicle_name=MOCK_VEHICLE_NAME,
            fuel_type="E",
        )
        with patch(
            "custom_components.myhondaplus.async_call_later", return_value=MagicMock()
        ) as call_later:
            _schedule_car_refresh(hass, entry, vd)
        call_later.assert_called_once()
        assert vd.car_refresh_unsub is not None

    @pytest.mark.asyncio
    async def test_async_unload_entry_with_unsubs(self):
        hass = MagicMock()
        hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)
        car_unsub = MagicMock()
        vd = VehicleData(
            coordinator=MagicMock(),
            trip_coordinator=MagicMock(),
            vin=MOCK_VIN,
            vehicle_name=MOCK_VEHICLE_NAME,
            fuel_type="E",
            car_refresh_unsub=car_unsub,
        )
        entry = MagicMock()
        entry.runtime_data = SimpleNamespace(
            vehicles={MOCK_VIN: vd},
            api=MagicMock(),
        )
        assert await async_unload_entry(hass, entry) is True
        car_unsub.assert_called_once()


class TestCleanupRemovedVehicles:
    def test_removes_device_for_missing_vin(self):
        hass = MagicMock()
        entry = MagicMock()
        entry.entry_id = "entry_1"
        device = MagicMock()
        device.identifiers = {("myhondaplus", "OLD_VIN")}
        device.id = "device_old"
        with patch("custom_components.myhondaplus.dr") as mock_dr:
            mock_dr.async_get.return_value = MagicMock()
            mock_dr.async_entries_for_config_entry.return_value = [device]
            _cleanup_removed_vehicles(hass, entry, {"CURRENT_VIN"})
            mock_dr.async_get.return_value.async_remove_device.assert_called_once_with(
                "device_old"
            )

    def test_keeps_device_for_active_vin(self):
        hass = MagicMock()
        entry = MagicMock()
        entry.entry_id = "entry_1"
        device = MagicMock()
        device.identifiers = {("myhondaplus", MOCK_VIN)}
        device.id = "device_1"
        with patch("custom_components.myhondaplus.dr") as mock_dr:
            mock_dr.async_get.return_value = MagicMock()
            mock_dr.async_entries_for_config_entry.return_value = [device]
            _cleanup_removed_vehicles(hass, entry, {MOCK_VIN})
            mock_dr.async_get.return_value.async_remove_device.assert_not_called()


class TestGetCoordinatorEdgeCases:
    def test_device_without_domain_identifier(self):
        from homeassistant.exceptions import ServiceValidationError

        from custom_components.myhondaplus import ATTR_DEVICE, _get_coordinator

        hass = MagicMock()
        device = MagicMock()
        device.identifiers = {("other_domain", "some_id")}
        with patch("custom_components.myhondaplus.dr") as mock_dr:
            mock_dr.async_get.return_value.async_get.return_value = device
            with pytest.raises(ServiceValidationError) as exc_info:
                _get_coordinator(hass, MagicMock(data={ATTR_DEVICE: "dev1"}))
        assert exc_info.value.translation_key == "device_not_found"

    def test_device_with_no_loaded_entry(self, mock_runtime_data):
        from homeassistant.exceptions import ServiceValidationError

        from custom_components.myhondaplus import ATTR_DEVICE, _get_coordinator

        hass = MagicMock()
        device = MagicMock()
        device.identifiers = {("myhondaplus", MOCK_VIN)}
        device.config_entries = {"entry_1"}
        # Entry exists but not loaded
        entry = MagicMock()
        entry.domain = "myhondaplus"
        entry.state = "not_loaded"
        hass.config_entries.async_get_entry.return_value = entry
        with patch("custom_components.myhondaplus.dr") as mock_dr:
            mock_dr.async_get.return_value.async_get.return_value = device
            with pytest.raises(ServiceValidationError) as exc_info:
                _get_coordinator(hass, MagicMock(data={ATTR_DEVICE: "dev1"}))
        assert exc_info.value.translation_key == "device_not_found"


class TestDefrostSwitchSuccess:
    @pytest.mark.asyncio
    async def test_defrost_turn_on_updates_data(self, mock_coordinator):
        mock_coordinator.async_send_command_and_wait.return_value = True
        entity = HondaDefrostSwitch(mock_coordinator, MOCK_VIN, MOCK_VEHICLE_NAME, "E")
        entity.hass = _make_hass_mock()
        await entity.async_turn_on()
        mock_coordinator.async_set_updated_data.assert_called_once()
        updated = mock_coordinator.async_set_updated_data.call_args[0][0]
        assert updated["climate_defrost"] is True


class TestBuildModelNameFromVehicle:
    """Tests for _build_model_name_from_vehicle."""

    def test_friendly_and_grade_and_year(self):
        v = SimpleNamespace(model_name="Honda e", grade="Advance", model_year="2024")
        assert _build_model_name_from_vehicle(v) == "Honda e Advance (2024)"

    def test_friendly_and_grade_with_prefix(self):
        v = SimpleNamespace(model_name="ZR-V", grade="2X Sport", model_year="2025")
        assert _build_model_name_from_vehicle(v) == "ZR-V Sport (2025)"

    def test_only_grade(self):
        v = SimpleNamespace(model_name="", grade="Advance", model_year="")
        assert _build_model_name_from_vehicle(v) == "Advance"

    def test_only_year(self):
        v = SimpleNamespace(model_name="", grade="", model_year="2024")
        assert _build_model_name_from_vehicle(v) == "2024"

    def test_empty(self):
        v = SimpleNamespace(model_name="", grade="", model_year="")
        assert _build_model_name_from_vehicle(v) == ""


class TestFetchVehicleMetadata:
    """Tests for _fetch_vehicle_metadata."""

    @pytest.mark.asyncio
    async def test_returns_vehicles_by_vin(self):
        vehicle = Vehicle(vin=MOCK_VIN, model_name="Honda e")
        api = MagicMock()
        hass = MagicMock()
        hass.async_add_executor_job = AsyncMock(return_value=[vehicle])
        entry = MagicMock()
        entry.data = {**MOCK_ENTRY_DATA}

        result = await _fetch_vehicle_metadata(hass, entry, api)
        assert MOCK_VIN in result
        assert result[MOCK_VIN].model_name == "Honda e"

    @pytest.mark.asyncio
    async def test_returns_empty_on_exception(self):
        api = MagicMock()
        hass = MagicMock()
        hass.async_add_executor_job = AsyncMock(side_effect=Exception("fail"))
        entry = MagicMock()
        entry.data = {**MOCK_ENTRY_DATA}

        result = await _fetch_vehicle_metadata(hass, entry, api)
        assert result == {}

    @pytest.mark.asyncio
    async def test_saves_capabilities_and_ui_config(self):
        from custom_components.myhondaplus.const import (
            CONF_CAPABILITIES,
            CONF_UI_CONFIG,
            CONF_VEHICLES,
            CONF_VIN,
        )

        vehicle = Vehicle(
            vin=MOCK_VIN,
            capabilities=VehicleCapabilities(specific_temperature=True),
            ui_config=UIConfiguration(climate_temp_min=16.0),
        )
        hass = MagicMock()
        hass.async_add_executor_job = AsyncMock(return_value=[vehicle])
        entry = MagicMock()
        entry.data = {**MOCK_ENTRY_DATA, CONF_VEHICLES: [{CONF_VIN: MOCK_VIN}]}

        await _fetch_vehicle_metadata(hass, entry, MagicMock())
        saved = hass.config_entries.async_update_entry.call_args.kwargs["data"]
        saved_vehicle = saved[CONF_VEHICLES][0]
        assert saved_vehicle[CONF_CAPABILITIES] == vehicle.capabilities.raw
        assert saved_vehicle[CONF_UI_CONFIG]["climate_temp_min"] == 16.0

    @pytest.mark.asyncio
    @pytest.mark.parametrize("failure", [Exception("fail"), None])
    async def test_uses_saved_metadata_when_missing(self, failure):
        """A failed lookup, or a vehicle Honda doesn't list, uses the saved copy."""
        from custom_components.myhondaplus.const import (
            CONF_CAPABILITIES,
            CONF_UI_CONFIG,
            CONF_VEHICLES,
            CONF_VIN,
        )

        caps = VehicleCapabilities(remote_climate=True, specific_temperature=True)
        hass = MagicMock()
        if failure:
            hass.async_add_executor_job = AsyncMock(side_effect=failure)
        else:
            hass.async_add_executor_job = AsyncMock(return_value=[])
        entry = MagicMock()
        entry.data = {
            **MOCK_ENTRY_DATA,
            CONF_VEHICLES: [
                {
                    CONF_VIN: MOCK_VIN,
                    CONF_CAPABILITIES: caps.raw,
                    CONF_UI_CONFIG: UIConfiguration(climate_temp_max=30.0).to_dict(),
                }
            ],
        }

        result = await _fetch_vehicle_metadata(hass, entry, MagicMock())
        assert result[MOCK_VIN].capabilities.specific_temperature
        assert result[MOCK_VIN].ui_config.climate_temp_max == 30.0
        hass.config_entries.async_update_entry.assert_not_called()

    @pytest.mark.asyncio
    async def test_backfills_model_name(self):
        from custom_components.myhondaplus.const import CONF_VEHICLES, CONF_VIN

        vehicle = Vehicle(vin=MOCK_VIN, model_name="Honda e", grade="Advance", model_year="2024")
        api = MagicMock()
        hass = MagicMock()
        hass.async_add_executor_job = AsyncMock(return_value=[vehicle])
        entry = MagicMock()
        entry.data = {
            **MOCK_ENTRY_DATA,
            CONF_VEHICLES: [{CONF_VIN: MOCK_VIN}],  # no model
        }

        await _fetch_vehicle_metadata(hass, entry, api)
        hass.config_entries.async_update_entry.assert_called_once()

    @pytest.mark.asyncio
    async def test_backfills_fuel_type_for_legacy_entries(self):
        """Pre-2.1.0 entries with empty fuel_type get healed from API metadata."""
        from custom_components.myhondaplus.const import (
            CONF_FUEL_TYPE,
            CONF_VEHICLES,
            CONF_VIN,
        )

        vehicle = Vehicle(vin=MOCK_VIN, model_name="Honda e", fuel_type="E")
        api = MagicMock()
        hass = MagicMock()
        hass.async_add_executor_job = AsyncMock(return_value=[vehicle])
        entry = MagicMock()
        entry.data = {
            **MOCK_ENTRY_DATA,
            CONF_VEHICLES: [
                {CONF_VIN: MOCK_VIN, CONF_FUEL_TYPE: "", "model": "Honda e"}
            ],
        }

        await _fetch_vehicle_metadata(hass, entry, api)
        hass.config_entries.async_update_entry.assert_called_once()
        new_data = hass.config_entries.async_update_entry.call_args.kwargs["data"]
        assert new_data[CONF_VEHICLES][0][CONF_FUEL_TYPE] == "E"

    @pytest.mark.asyncio
    async def test_no_update_when_metadata_already_complete(self):
        """No config-entry write when both model and fuel_type are populated."""
        from custom_components.myhondaplus.const import (
            CONF_FUEL_TYPE,
            CONF_MODEL,
            CONF_VEHICLES,
            CONF_VIN,
        )

        vehicle = Vehicle(vin=MOCK_VIN, model_name="Honda e", fuel_type="E")
        api = MagicMock()
        hass = MagicMock()
        hass.async_add_executor_job = AsyncMock(return_value=[vehicle])
        entry = MagicMock()
        entry.data = {
            **MOCK_ENTRY_DATA,
            CONF_VEHICLES: [
                {
                    CONF_VIN: MOCK_VIN,
                    CONF_FUEL_TYPE: "E",
                    CONF_MODEL: "Honda e Advance",
                    "capabilities": vehicle.capabilities.raw,
                    "ui_config": vehicle.ui_config.to_dict(),
                }
            ],
        }

        await _fetch_vehicle_metadata(hass, entry, api)
        hass.config_entries.async_update_entry.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_backfill_when_api_lacks_vehicle(self):
        """Legacy manual-VIN entries Honda still doesn't list stay unchanged."""
        from custom_components.myhondaplus.const import CONF_VEHICLES, CONF_VIN

        # API returns NO vehicle for this VIN — simulates a legacy manual-VIN
        # entry (the manual-VIN setup path was removed in #36).
        api = MagicMock()
        hass = MagicMock()
        hass.async_add_executor_job = AsyncMock(return_value=[])
        entry = MagicMock()
        entry.data = {
            **MOCK_ENTRY_DATA,
            CONF_VEHICLES: [
                {CONF_VIN: MOCK_VIN, "fuel_type": "", "model": "", "manual": True}
            ],
        }

        await _fetch_vehicle_metadata(hass, entry, api)

        # No api_v means no patch — entry stays as-is, no update_entry call.
        hass.config_entries.async_update_entry.assert_not_called()

    @pytest.mark.asyncio
    async def test_auto_heals_legacy_manual_entry_when_api_lists_vin(self):
        """Legacy manual-VIN entry self-heals when Honda's API now returns the VIN.

        Drops the `manual: True` flag, backfills fuel_type / model / name from
        the API response. User doesn't have to delete + re-add the integration.
        """
        from custom_components.myhondaplus.const import (
            CONF_FUEL_TYPE,
            CONF_MODEL,
            CONF_VEHICLE_NAME,
            CONF_VEHICLES,
            CONF_VIN,
        )

        vehicle = Vehicle(
            vin=MOCK_VIN,
            name="My Honda e",
            model_name="Honda e",
            grade="Advance",
            model_year="2020",
            fuel_type="E",
        )
        api = MagicMock()
        hass = MagicMock()
        hass.async_add_executor_job = AsyncMock(return_value=[vehicle])
        entry = MagicMock()
        entry.data = {
            **MOCK_ENTRY_DATA,
            CONF_VEHICLES: [
                {
                    CONF_VIN: MOCK_VIN,
                    CONF_VEHICLE_NAME: "",
                    CONF_FUEL_TYPE: "",
                    CONF_MODEL: "",
                    "manual": True,
                }
            ],
        }

        await _fetch_vehicle_metadata(hass, entry, api)

        hass.config_entries.async_update_entry.assert_called_once()
        new_data = hass.config_entries.async_update_entry.call_args.kwargs["data"]
        new_vehicle = new_data[CONF_VEHICLES][0]
        assert new_vehicle[CONF_FUEL_TYPE] == "E"
        assert new_vehicle[CONF_VEHICLE_NAME] == "My Honda e"
        assert new_vehicle[CONF_MODEL].startswith("Honda e")
        assert "manual" not in new_vehicle


class TestSensorEnabled:
    """Tests for _sensor_enabled ev_only/ui_hide filtering."""

    def test_ev_fuel_types_constant(self):
        from custom_components.myhondaplus.sensor import EV_FUEL_TYPES

        assert EV_FUEL_TYPES == frozenset({"E", "X"})

    def test_no_ev_only_always_enabled(self):
        desc = HondaSensorDescription(key="test")
        vehicle = SimpleNamespace(
            fuel_type="G",
            ui_config=UIConfiguration(),
            capabilities=VehicleCapabilities(),
        )
        assert _sensor_enabled(desc, vehicle) is True

    def test_ev_only_hidden_for_ice(self):
        desc = HondaSensorDescription(key="test", ev_only=True)
        vehicle = SimpleNamespace(
            fuel_type="G",
            ui_config=UIConfiguration(),
            capabilities=VehicleCapabilities(),
        )
        assert _sensor_enabled(desc, vehicle) is False

    def test_ev_only_shown_for_bev(self):
        desc = HondaSensorDescription(key="test", ev_only=True)
        vehicle = SimpleNamespace(
            fuel_type="E",
            ui_config=UIConfiguration(),
            capabilities=VehicleCapabilities(),
        )
        assert _sensor_enabled(desc, vehicle) is True

    def test_ev_only_shown_for_phev(self):
        desc = HondaSensorDescription(key="test", ev_only=True)
        vehicle = SimpleNamespace(
            fuel_type="X",
            ui_config=UIConfiguration(),
            capabilities=VehicleCapabilities(),
        )
        assert _sensor_enabled(desc, vehicle) is True

    def test_ev_only_hidden_for_empty_fuel_type(self):
        desc = HondaSensorDescription(key="test", ev_only=True)
        vehicle = SimpleNamespace(
            fuel_type="",
            ui_config=UIConfiguration(),
            capabilities=VehicleCapabilities(),
        )
        assert _sensor_enabled(desc, vehicle) is False

    def test_ui_hide_true_disables(self):
        desc = HondaSensorDescription(key="test", ui_hide="hide_internal_temperature")
        vehicle = SimpleNamespace(
            fuel_type="E",
            ui_config=UIConfiguration(hide_internal_temperature=True),
        )
        assert _sensor_enabled(desc, vehicle) is False

    @pytest.mark.parametrize(
        "caps, expected",
        [
            (VehicleCapabilities(), False),
            (VehicleCapabilities(remote_climate=True), True),
            (VehicleCapabilities(remote_climate=True, remote_engine=True), False),
        ],
    )
    def test_required_and_excluded_capability(self, caps, expected):
        desc = HondaSensorDescription(
            key="test",
            capability="remote_climate",
            excluded_capability="remote_engine",
        )
        vehicle = SimpleNamespace(
            fuel_type="G", ui_config=UIConfiguration(), capabilities=caps
        )
        assert _sensor_enabled(desc, vehicle) is expected

    def test_unknown_capability_names_fall_through(self):
        desc = HondaSensorDescription(
            key="test",
            capability="not_a_capability",
            excluded_capability="also_not_a_capability",
        )
        vehicle = SimpleNamespace(
            fuel_type="G",
            ui_config=UIConfiguration(),
            capabilities=VehicleCapabilities(),
        )
        assert _sensor_enabled(desc, vehicle) is True


class TestCommandValueError:
    """Test that ValueError from capability checks is caught."""

    @pytest.mark.asyncio
    async def test_valueerror_raises_ha_error(self):
        coord = HondaDataUpdateCoordinator.__new__(HondaDataUpdateCoordinator)
        coord.hass = MagicMock()
        coord.hass.async_add_executor_job = AsyncMock(
            side_effect=ValueError("not supported")
        )
        with pytest.raises(HomeAssistantError):
            await coord.async_send_command(lambda: None)


class TestConfigFlowDeviceRegistrationError:
    """Test that network errors during device registration are caught."""

    @pytest.mark.asyncio
    async def test_login_device_reset_network_error(self):
        flow = MyHondaPlusConfigFlow()
        flow.hass = MagicMock()
        flow._email = "test@example.com"
        flow._password = "password"
        flow._device_key = MagicMock()
        flow._auth = MagicMock()

        # First call creates the device key
        # Second call (login) raises device-not-registered
        # Third call (reset) raises a network error
        flow.hass.async_add_executor_job = AsyncMock(
            side_effect=[
                MagicMock(),  # device key
                HondaAuthError(403, "device-authenticator-not-registered"),
                Exception("ReadTimeout"),
            ]
        )

        result = await flow.async_step_user({
            "email": "test@example.com",
            "password": "password",
        })
        assert result["errors"]["base"] == "cannot_connect"

    @pytest.mark.asyncio
    async def test_reauth_device_reset_network_error(self):
        flow = MyHondaPlusConfigFlow()
        flow.hass = MagicMock()
        flow._reauth_entry = MagicMock()
        flow._device_key = MagicMock()
        flow._auth = MagicMock()

        flow.hass.async_add_executor_job = AsyncMock(
            side_effect=[
                MagicMock(),  # device key
                HondaAuthError(403, "device-authenticator-not-registered"),
                Exception("ReadTimeout"),
            ]
        )

        result = await flow.async_step_reauth_confirm({
            "email": "test@example.com",
            "password": "password",
        })
        assert result["errors"]["base"] == "cannot_connect"


class TestGeofenceSensor:
    """Tests for the geofence diagnostic sensor."""

    def _make_sensor(self, mock_coordinator):
        sensor = HondaGeofenceSensor(
            mock_coordinator, MOCK_VIN, MOCK_VEHICLE_NAME, "E"
        )
        sensor.hass = MagicMock()
        return sensor

    def test_inactive_when_no_geofence(self, mock_coordinator):
        mock_coordinator.data = replace(MOCK_DASHBOARD_DATA, geofence=None)
        sensor = self._make_sensor(mock_coordinator)
        assert sensor.native_value == "inactive"
        assert sensor.extra_state_attributes is None

    def test_active_geofence(self, mock_coordinator):
        from pymyhondaplus.api import Geofence

        gf = Geofence(active=True, name="Home", latitude=45.0, longitude=9.0, radius=1.5)
        mock_coordinator.data = replace(MOCK_DASHBOARD_DATA, geofence=gf)
        sensor = self._make_sensor(mock_coordinator)
        assert sensor.native_value == "active"
        attrs = sensor.extra_state_attributes
        assert attrs["name"] == "Home"
        assert attrs["latitude"] == 45.0
        assert attrs["longitude"] == 9.0
        assert attrs["radius"] == 1.5
        assert attrs["radius_unit"] == "km"

    def test_activating_geofence(self, mock_coordinator):
        from pymyhondaplus.api import Geofence

        gf = Geofence(active=False, waiting_activate=True, name="Work")
        mock_coordinator.data = replace(MOCK_DASHBOARD_DATA, geofence=gf)
        sensor = self._make_sensor(mock_coordinator)
        assert sensor.native_value == "activating"

    def test_deactivating_geofence(self, mock_coordinator):
        from pymyhondaplus.api import Geofence

        gf = Geofence(active=True, waiting_deactivate=True, name="Work")
        mock_coordinator.data = replace(MOCK_DASHBOARD_DATA, geofence=gf)
        sensor = self._make_sensor(mock_coordinator)
        assert sensor.native_value == "deactivating"

    def test_inactive_geofence_object(self, mock_coordinator):
        from pymyhondaplus.api import Geofence

        gf = Geofence(active=False, name="Old")
        mock_coordinator.data = replace(MOCK_DASHBOARD_DATA, geofence=gf)
        sensor = self._make_sensor(mock_coordinator)
        assert sensor.native_value == "inactive"

    def test_options_and_device_class(self, mock_coordinator):
        mock_coordinator.data = replace(MOCK_DASHBOARD_DATA, geofence=None)
        sensor = self._make_sensor(mock_coordinator)
        assert sensor.options == [
            "inactive", "active", "activating", "deactivating",
        ]
        assert sensor.device_class.value == "enum"
