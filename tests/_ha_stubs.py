"""Minimal Home Assistant and Bleak stubs for standalone unittest execution."""

from __future__ import annotations

import enum
import sys
import types
from typing import Any, Generic, TypeVar

T = TypeVar("T")


def install_stubs() -> None:
    """Install lightweight stub modules if Home Assistant / Bleak are absent."""
    if "bleak" not in sys.modules:
        bleak = types.ModuleType("bleak")
        bleak_exc = types.ModuleType("bleak.exc")

        class BleakError(Exception):
            pass

        bleak_exc.BleakError = BleakError
        bleak.exc = bleak_exc
        sys.modules["bleak"] = bleak
        sys.modules["bleak.exc"] = bleak_exc

    if "bleak_retry_connector" not in sys.modules:
        brc = types.ModuleType("bleak_retry_connector")

        class BleakClientWithServiceCache:
            pass

        async def establish_connection(*args, **kwargs):
            raise NotImplementedError("establish_connection must be patched in tests")

        brc.BleakClientWithServiceCache = BleakClientWithServiceCache
        brc.establish_connection = establish_connection
        sys.modules["bleak_retry_connector"] = brc

    if "homeassistant" in sys.modules:
        return

    ha = types.ModuleType("homeassistant")
    sys.modules["homeassistant"] = ha

    # homeassistant.exceptions
    ha_exc = types.ModuleType("homeassistant.exceptions")

    class ConfigEntryNotReady(Exception):
        pass

    ha_exc.ConfigEntryNotReady = ConfigEntryNotReady
    sys.modules["homeassistant.exceptions"] = ha_exc

    # homeassistant.core
    ha_core = types.ModuleType("homeassistant.core")

    class HomeAssistant:
        def __init__(self) -> None:
            self.data: dict[str, Any] = {}
            self.config_entries = types.SimpleNamespace(
                async_forward_entry_setups=self._noop_async,
                async_unload_platforms=self._true_async,
                async_reload=self._noop_async,
            )

        @staticmethod
        async def _noop_async(*args, **kwargs):
            return None

        @staticmethod
        async def _true_async(*args, **kwargs):
            return True

    def callback(func):
        return func

    ha_core.HomeAssistant = HomeAssistant
    ha_core.callback = callback
    sys.modules["homeassistant.core"] = ha_core

    # homeassistant.const
    ha_const = types.ModuleType("homeassistant.const")

    class Platform(str, enum.Enum):
        CLIMATE = "climate"
        SENSOR = "sensor"

    class EntityCategory(str, enum.Enum):
        DIAGNOSTIC = "diagnostic"
        CONFIG = "config"

    class UnitOfTemperature(str, enum.Enum):
        FAHRENHEIT = "°F"

    class UnitOfPressure(str, enum.Enum):
        PSI = "psi"

    class UnitOfElectricPotential(str, enum.Enum):
        VOLT = "V"

    class UnitOfElectricCurrent(str, enum.Enum):
        AMPERE = "A"

    class UnitOfTime(str, enum.Enum):
        SECONDS = "s"
        HOURS = "h"
        DAYS = "d"

    class UnitOfEnergy(str, enum.Enum):
        WATT_HOUR = "Wh"
        KILO_WATT_HOUR = "kWh"

    ha_const.CONF_ADDRESS = "address"
    ha_const.PERCENTAGE = "%"
    ha_const.REVOLUTIONS_PER_MINUTE = "rpm"
    ha_const.Platform = Platform
    ha_const.EntityCategory = EntityCategory
    ha_const.UnitOfTemperature = UnitOfTemperature
    ha_const.UnitOfPressure = UnitOfPressure
    ha_const.UnitOfElectricPotential = UnitOfElectricPotential
    ha_const.UnitOfElectricCurrent = UnitOfElectricCurrent
    ha_const.UnitOfTime = UnitOfTime
    ha_const.UnitOfEnergy = UnitOfEnergy
    sys.modules["homeassistant.const"] = ha_const

    # homeassistant.config_entries
    ha_ce = types.ModuleType("homeassistant.config_entries")

    class ConfigEntry:
        def __init__(
            self,
            entry_id: str = "entry_1",
            title: str = "EcoNet Unit",
            data: dict[str, Any] | None = None,
            options: dict[str, Any] | None = None,
        ) -> None:
            self.entry_id = entry_id
            self.title = title
            self.data = data or {}
            self.options = options or {}
            self._unloads: list[Any] = []

        def add_update_listener(self, listener):
            return listener

        def async_on_unload(self, func):
            self._unloads.append(func)

    class ConfigFlow:
        def __init_subclass__(cls, domain: str | None = None, **kwargs):
            super().__init_subclass__(**kwargs)
            cls.domain = domain

    class OptionsFlow:
        pass

    ha_ce.ConfigEntry = ConfigEntry
    ha_ce.ConfigFlow = ConfigFlow
    ha_ce.ConfigFlowResult = dict
    ha_ce.OptionsFlow = OptionsFlow
    sys.modules["homeassistant.config_entries"] = ha_ce

    # homeassistant.components & bluetooth
    ha_comp = types.ModuleType("homeassistant.components")
    ha_bt = types.ModuleType("homeassistant.components.bluetooth")

    def async_ble_device_from_address(hass, address, connectable=True):
        return None

    def async_discovered_service_info(hass, connectable=True):
        return []

    class BluetoothServiceInfoBleak:
        pass

    ha_bt.async_ble_device_from_address = async_ble_device_from_address
    ha_bt.async_discovered_service_info = async_discovered_service_info
    ha_bt.BluetoothServiceInfoBleak = BluetoothServiceInfoBleak
    ha_comp.bluetooth = ha_bt
    sys.modules["homeassistant.components"] = ha_comp
    sys.modules["homeassistant.components.bluetooth"] = ha_bt

    # homeassistant.components.sensor
    ha_sensor = types.ModuleType("homeassistant.components.sensor")

    class SensorDeviceClass(str, enum.Enum):
        TEMPERATURE = "temperature"
        PRESSURE = "pressure"
        VOLTAGE = "voltage"
        CURRENT = "current"
        DURATION = "duration"
        VOLUME_FLOW_RATE = "volume_flow_rate"
        POWER = "power"
        ENERGY = "energy"

    class SensorStateClass(str, enum.Enum):
        MEASUREMENT = "measurement"

    class SensorEntity:
        @property
        def name(self):
            return getattr(self, "_attr_name", None)

        @property
        def unique_id(self):
            return getattr(self, "_attr_unique_id", None)

        @property
        def icon(self):
            return getattr(self, "_attr_icon", None)

        @property
        def entity_category(self):
            return getattr(self, "_attr_entity_category", None)

        @property
        def state_class(self):
            return getattr(self, "_attr_state_class", None)

    ha_sensor.SensorDeviceClass = SensorDeviceClass
    ha_sensor.SensorStateClass = SensorStateClass
    ha_sensor.SensorEntity = SensorEntity
    sys.modules["homeassistant.components.sensor"] = ha_sensor

    # homeassistant.components.climate
    ha_climate = types.ModuleType("homeassistant.components.climate")

    class ClimateEntityFeature(enum.IntFlag):
        PRESET_MODE = 16

    class HVACAction(str, enum.Enum):
        OFF = "off"
        IDLE = "idle"
        COOLING = "cooling"
        HEATING = "heating"
        DEFROSTING = "defrosting"

    class HVACMode(str, enum.Enum):
        OFF = "off"
        COOL = "cool"
        HEAT = "heat"

    class ClimateEntity:
        pass

    ha_climate.ClimateEntity = ClimateEntity
    ha_climate.ClimateEntityFeature = ClimateEntityFeature
    ha_climate.HVACAction = HVACAction
    ha_climate.HVACMode = HVACMode
    sys.modules["homeassistant.components.climate"] = ha_climate

    # homeassistant.helpers
    ha_helpers = types.ModuleType("homeassistant.helpers")
    sys.modules["homeassistant.helpers"] = ha_helpers

    # homeassistant.helpers.update_coordinator
    ha_uc = types.ModuleType("homeassistant.helpers.update_coordinator")

    class UpdateFailed(Exception):
        pass

    class DataUpdateCoordinator(Generic[T]):
        def __init__(self, hass, logger, *, name: str, update_interval=None) -> None:
            self.hass = hass
            self.logger = logger
            self.name = name
            self.update_interval = update_interval
            self.data: T | None = None
            self.last_update_success: bool = False

        async def _async_update_data(self) -> T:
            raise NotImplementedError

        async def async_refresh(self) -> None:
            try:
                self.data = await self._async_update_data()
                self.last_update_success = True
            except UpdateFailed:
                self.last_update_success = False

        async def async_config_entry_first_refresh(self) -> None:
            try:
                self.data = await self._async_update_data()
                self.last_update_success = True
            except UpdateFailed as exc:
                self.last_update_success = False
                raise ConfigEntryNotReady(str(exc)) from exc

    class CoordinatorEntity(Generic[T]):
        def __init__(self, coordinator: T) -> None:
            self.coordinator = coordinator

        @property
        def available(self) -> bool:
            return bool(self.coordinator.last_update_success)

    ha_uc.UpdateFailed = UpdateFailed
    ha_uc.DataUpdateCoordinator = DataUpdateCoordinator
    ha_uc.CoordinatorEntity = CoordinatorEntity
    sys.modules["homeassistant.helpers.update_coordinator"] = ha_uc

    # homeassistant.helpers.device_registry
    ha_dr = types.ModuleType("homeassistant.helpers.device_registry")
    ha_dr.CONNECTION_BLUETOOTH = "bluetooth"
    ha_dr.DeviceInfo = dict
    sys.modules["homeassistant.helpers.device_registry"] = ha_dr

    # homeassistant.helpers.entity_platform
    ha_ep = types.ModuleType("homeassistant.helpers.entity_platform")
    ha_ep.AddEntitiesCallback = Any
    sys.modules["homeassistant.helpers.entity_platform"] = ha_ep
