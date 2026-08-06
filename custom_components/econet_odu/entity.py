"""Shared entity base for the EcoNet ODU."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import OduCoordinator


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
