"""Sensor entities for the EcoNet ODU."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, ODU_OBJECTS, OduObject
from .coordinator import OduCoordinator

# unit string in const.py -> (HA unit, device class)
_UNITS = {
    "°F": (UnitOfTemperature.FAHRENHEIT, SensorDeviceClass.TEMPERATURE),
    "psi": (UnitOfPressure.PSI, SensorDeviceClass.PRESSURE),
    "V": (UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE),
    "A": (UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT),
    "s": (UnitOfTime.SECONDS, SensorDeviceClass.DURATION),
    # Temperature *difference*: keep the unit, withhold the device class
    # so Home Assistant never applies the absolute F->C conversion.
    "ΔF": (UnitOfTemperature.FAHRENHEIT, None),
    "%": (PERCENTAGE, None),
    "rpm": (REVOLUTIONS_PER_MINUTE, None),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: OduCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = [
        OduSensor(coordinator, entry, obj) for obj in ODU_OBJECTS
    ]
    entities.append(OduActiveAlarmsSensor(coordinator, entry))
    async_add_entities(entities)


class OduBaseEntity(CoordinatorEntity[OduCoordinator]):
    """Shared device identity."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: OduCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.address)},
            connections={(CONNECTION_BLUETOOTH, coordinator.address)},
            manufacturer="Rheem/Ruud",
            name=entry.title,
            model=self._value("MDPRTNUM"),
            sw_version=self._value("SW_VERSN"),
            serial_number=self._value("SERIAL_N"),
        )

    def _value(self, key: str):
        if not self.coordinator.data:
            return None
        return self.coordinator.data["values"].get(key)


class OduSensor(OduBaseEntity, SensorEntity):
    """One object from the ODU's dictionary."""

    def __init__(
        self, coordinator: OduCoordinator, entry: ConfigEntry, obj: OduObject
    ) -> None:
        super().__init__(coordinator, entry)
        self._obj = obj
        self._attr_name = obj.name
        self._attr_unique_id = f"{coordinator.address}_{obj.key}"
        if obj.diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        unit, device_class = _UNITS.get(obj.unit or "", (None, None))
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        if obj.kind in ("float", "int") and unit is not None:
            self._attr_state_class = SensorStateClass.MEASUREMENT
        if obj.kind == "float":
            self._attr_suggested_display_precision = 1

    @property
    def native_value(self):
        return self._value(self._obj.key)

    @property
    def available(self) -> bool:
        # A sentinel-only reading means "no sensor fitted"; report unavailable
        # rather than publishing a fabricated number.
        return super().available and self._value(self._obj.key) is not None


class OduActiveAlarmsSensor(OduBaseEntity, SensorEntity):
    """Number of active faults, with the fault text as attributes."""

    _attr_name = "Active Faults"
    _attr_icon = "mdi:alert-circle-outline"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: OduCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{coordinator.address}_active_faults"

    @property
    def native_value(self) -> int | None:
        if not self.coordinator.data:
            return None
        return len(self.coordinator.data["active_alarms"])

    @property
    def extra_state_attributes(self) -> dict:
        if not self.coordinator.data:
            return {}
        return {
            "faults": self.coordinator.data["active_alarms"],
            "history": self.coordinator.data["alarm_history"],
        }
