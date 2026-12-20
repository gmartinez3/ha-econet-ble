"""Unit tests for alarm sensors (Issue #4)."""

from __future__ import annotations

import unittest

from tests._ha_stubs import install_stubs

install_stubs()

from homeassistant.components.sensor import SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant

from custom_components.econet_ble.const import DOMAIN
from custom_components.econet_ble.coordinator import OduCoordinator
from custom_components.econet_ble.sensor import (
    OduActiveAlarmsSensor,
    OduAlarmHistorySensor,
    async_setup_entry,
)


class TestAlarmSensors(unittest.IsolatedAsyncioTestCase):
    def _make_coordinator(self, data: dict | None) -> tuple[OduCoordinator, ConfigEntry]:
        hass = HomeAssistant()
        entry = ConfigEntry(entry_id="e1", title="EcoNet ODU", data={"address": "AA:BB:CC:DD:EE:FF"})
        coord = OduCoordinator(hass, "AA:BB:CC:DD:EE:FF", 60)
        coord.data = data
        coord.last_update_success = data is not None
        return coord, entry

    async def test_async_setup_entry_registers_alarm_history_sensor(self) -> None:
        coord, entry = self._make_coordinator(
            {"values": {"TEMP_OAT": 70.0}, "active_alarms": [], "alarm_history": []}
        )
        coord.hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coord
        added: list = []

        await async_setup_entry(coord.hass, entry, added.extend)

        self.assertTrue(any(isinstance(e, OduActiveAlarmsSensor) for e in added))
        self.assertTrue(any(isinstance(e, OduAlarmHistorySensor) for e in added))

    def test_alarm_history_sensor_populated(self) -> None:
        history = ["A042_O Low Pressure", "A011_O High Discharge"]
        coord, entry = self._make_coordinator(
            {"values": {}, "active_alarms": ["A042_O Low Pressure"], "alarm_history": history}
        )
        sensor = OduAlarmHistorySensor(coord, entry)

        self.assertEqual(sensor.name, "Alarm History")
        self.assertEqual(sensor.unique_id, "AA:BB:CC:DD:EE:FF_alarm_history")
        self.assertEqual(sensor.icon, "mdi:history")
        self.assertEqual(sensor.entity_category, EntityCategory.DIAGNOSTIC)
        self.assertEqual(sensor.state_class, SensorStateClass.MEASUREMENT)
        self.assertEqual(sensor.native_value, 2)
        self.assertEqual(
            sensor.extra_state_attributes,
            {"history": history, "latest": "A042_O Low Pressure"},
        )

    def test_alarm_history_sensor_empty_and_no_data(self) -> None:
        coord, entry = self._make_coordinator(
            {"values": {}, "active_alarms": [], "alarm_history": []}
        )
        sensor = OduAlarmHistorySensor(coord, entry)
        self.assertEqual(sensor.native_value, 0)
        self.assertEqual(
            sensor.extra_state_attributes,
            {"history": [], "latest": None},
        )

        coord_empty, entry_empty = self._make_coordinator(None)
        sensor_empty = OduAlarmHistorySensor(coord_empty, entry_empty)
        self.assertIsNone(sensor_empty.native_value)
        self.assertEqual(sensor_empty.extra_state_attributes, {})

    def test_active_alarms_sensor_exposes_faults_and_history(self) -> None:
        coord, entry = self._make_coordinator(
            {
                "values": {},
                "active_alarms": ["A042_O Low Pressure"],
                "alarm_history": ["A042_O Low Pressure", "A011_O High Discharge"],
            }
        )
        sensor = OduActiveAlarmsSensor(coord, entry)
        self.assertEqual(sensor.native_value, 1)
        self.assertEqual(
            sensor.extra_state_attributes,
            {
                "faults": ["A042_O Low Pressure"],
                "history": ["A042_O Low Pressure", "A011_O High Discharge"],
            },
        )


if __name__ == "__main__":
    unittest.main()
