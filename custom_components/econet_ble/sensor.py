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
    UnitOfEnergy,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, OduObject
from .coordinator import OduCoordinator
from .entity import OduBaseEntity

# unit string in const.py -> (HA unit, device class)
_UNITS = {
    "°F": (UnitOfTemperature.FAHRENHEIT, SensorDeviceClass.TEMPERATURE),
    "psi": (UnitOfPressure.PSI, SensorDeviceClass.PRESSURE),
    "V": (UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE),
    "A": (UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT),
    "s": (UnitOfTime.SECONDS, SensorDeviceClass.DURATION),
    "h": (UnitOfTime.HOURS, SensorDeviceClass.DURATION),
    "d": (UnitOfTime.DAYS, SensorDeviceClass.DURATION),
    # Temperature *difference*: keep the unit, withhold the device class
    # so Home Assistant never applies the absolute F->C conversion.
    "ΔF": (UnitOfTemperature.FAHRENHEIT, None),
    "%": (PERCENTAGE, None),
    "rpm": (REVOLUTIONS_PER_MINUTE, None),
    "cfm": ("ft³/min", SensorDeviceClass.VOLUME_FLOW_RATE),
    "inH2O": ("inH₂O", SensorDeviceClass.PRESSURE),
    "W": ("W", SensorDeviceClass.POWER),
    "kWh": (UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY),
    "ft³": ("ft³", None),
    "BTU/h": ("BTU/h", None),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: OduCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = [
        OduSensor(coordinator, entry, obj) for obj in coordinator.objects
    ]
    entities.append(OduActiveAlarmsSensor(coordinator, entry))
    entities.append(OduAlarmHistorySensor(coordinator, entry))
    async_add_entities(entities)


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
        if obj.disabled_by_default:
            self._attr_entity_registry_enabled_default = False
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


class OduAlarmHistorySensor(OduBaseEntity, SensorEntity):
    """Number of recorded historical faults, with ALARMH01-25 text as attributes."""

    _attr_name = "Alarm History"
    _attr_icon = "mdi:history"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: OduCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{coordinator.address}_alarm_history"

    @property
    def native_value(self) -> int | None:
        if not self.coordinator.data:
            return None
        return len(self.coordinator.data["alarm_history"])

    @property
    def extra_state_attributes(self) -> dict:
        if not self.coordinator.data:
            return {}
        history = self.coordinator.data["alarm_history"]
        return {
            "history": history,
            "latest": history[0] if history else None,
        }
