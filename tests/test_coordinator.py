"""Unit tests for OduCoordinator startup resilience (#6) and alarm history caching (#4)."""

from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from tests._ha_stubs import install_stubs

install_stubs()

from bleak.exc import BleakError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.econet_ble import async_unload_entry
from custom_components.econet_ble.const import (
    DOMAIN,
    HISTORY_REFRESH_INTERVAL,
    INITIAL_CONNECT_ATTEMPTS,
    POLL_CONNECT_ATTEMPTS,
)
from custom_components.econet_ble.coordinator import OduCoordinator


class _FakeClient:
    def __init__(self) -> None:
        self.disconnected = False

    async def disconnect(self) -> None:
        self.disconnected = True


class _FakeSession:
    def __init__(
        self,
        client,
        dest,
        keys,
        *,
        status: dict | None = None,
        active: list[str] | None = None,
        history: list[str] | None = None,
        delay: float = 0.0,
        start_error: Exception | None = None,
    ) -> None:
        self.max_frame = 42
        self.key_status = {"TEMP_OAT": "ok"}
        self.key_frame = {}
        self._status = status if status is not None else {"TEMP_OAT": 72.5}
        self._active = active if active is not None else []
        self._history = history if history is not None else []
        self._delay = delay
        self._start_error = start_error

    async def start(self) -> None:
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._start_error is not None:
            raise self._start_error

    async def read_status(self) -> dict:
        return dict(self._status)

    async def read_active_alarms(self) -> list[str]:
        return list(self._active)

    async def read_alarm_history(self) -> list[str]:
        return list(self._history)


class TestStartupResilience(unittest.IsolatedAsyncioTestCase):
    async def test_device_not_found_raises_update_failed(self) -> None:
        hass = HomeAssistant()
        coord = OduCoordinator(hass, "AA:BB:CC:DD:EE:01", 60)

        with patch(
            "custom_components.econet_ble.coordinator.bluetooth.async_ble_device_from_address",
            return_value=None,
        ):
            with self.assertRaises(UpdateFailed) as ctx:
                await coord._async_update_data()
            self.assertIn("Waiting for Bluetooth proxy", str(ctx.exception))

            # First refresh converts UpdateFailed to ConfigEntryNotReady for HA retry.
            with self.assertRaises(ConfigEntryNotReady):
                await coord.async_config_entry_first_refresh()

    async def test_establish_connection_errors_wrapped_in_update_failed(self) -> None:
        hass = HomeAssistant()
        coord = OduCoordinator(hass, "AA:BB:CC:DD:EE:02", 60)

        for exc in (TimeoutError("connect timed out"), BleakError("no slots"), OSError("io")):
            with self.subTest(exc=type(exc).__name__):
                with (
                    patch(
                        "custom_components.econet_ble.coordinator.bluetooth.async_ble_device_from_address",
                        return_value=object(),
                    ),
                    patch(
                        "custom_components.econet_ble.coordinator.establish_connection",
                        new=AsyncMock(side_effect=exc),
                    ),
                ):
                    with self.assertRaises(UpdateFailed):
                        await coord._async_update_data()

    async def test_session_bleak_error_wrapped_and_disconnects(self) -> None:
        hass = HomeAssistant()
        coord = OduCoordinator(hass, "AA:BB:CC:DD:EE:03", 60)
        client = _FakeClient()

        with (
            patch(
                "custom_components.econet_ble.coordinator.bluetooth.async_ble_device_from_address",
                return_value=object(),
            ),
            patch(
                "custom_components.econet_ble.coordinator.establish_connection",
                new=AsyncMock(return_value=client),
            ),
            patch(
                "custom_components.econet_ble.coordinator.OduSession",
                side_effect=lambda c, d, k: _FakeSession(
                    c, d, k, start_error=BleakError("notify failed")
                ),
            ),
        ):
            with self.assertRaises(UpdateFailed):
                await coord._async_update_data()

        self.assertTrue(client.disconnected)

    async def test_max_attempts_higher_on_initial_refresh_than_steady_state(self) -> None:
        hass = HomeAssistant()
        coord = OduCoordinator(hass, "AA:BB:CC:DD:EE:04", 60)
        calls: list[dict] = []

        async def fake_connect(client_cls, device, address, **kwargs):
            calls.append(kwargs)
            return _FakeClient()

        with (
            patch(
                "custom_components.econet_ble.coordinator.bluetooth.async_ble_device_from_address",
                return_value=object(),
            ),
            patch(
                "custom_components.econet_ble.coordinator.establish_connection",
                side_effect=fake_connect,
            ),
            patch(
                "custom_components.econet_ble.coordinator.OduSession",
                side_effect=lambda c, d, k: _FakeSession(c, d, k),
            ),
        ):
            await coord.async_config_entry_first_refresh()
            await coord.async_refresh()

        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]["max_attempts"], INITIAL_CONNECT_ATTEMPTS)
        self.assertEqual(calls[1]["max_attempts"], POLL_CONNECT_ATTEMPTS)
        self.assertGreater(INITIAL_CONNECT_ATTEMPTS, POLL_CONNECT_ATTEMPTS)
        self.assertTrue(calls[0]["use_services_cache"])
        self.assertTrue(calls[1]["use_services_cache"])

    async def test_concurrent_coordinators_serialize_ble_connections(self) -> None:
        hass = HomeAssistant()
        c1 = OduCoordinator(hass, "AA:BB:CC:DD:EE:11", 60)
        c2 = OduCoordinator(hass, "AA:BB:CC:DD:EE:12", 60)
        c3 = OduCoordinator(hass, "AA:BB:CC:DD:EE:13", 60)

        active_connections = 0
        max_concurrent = 0

        class _TrackingClient(_FakeClient):
            async def disconnect(self) -> None:
                nonlocal active_connections
                active_connections -= 1
                await super().disconnect()

        async def fake_connect(client_cls, device, address, **kwargs):
            nonlocal active_connections, max_concurrent
            active_connections += 1
            max_concurrent = max(max_concurrent, active_connections)
            return _TrackingClient()

        with (
            patch(
                "custom_components.econet_ble.coordinator.bluetooth.async_ble_device_from_address",
                return_value=object(),
            ),
            patch(
                "custom_components.econet_ble.coordinator.establish_connection",
                side_effect=fake_connect,
            ),
            patch(
                "custom_components.econet_ble.coordinator.OduSession",
                side_effect=lambda c, d, k: _FakeSession(c, d, k, delay=0.02),
            ),
        ):
            await asyncio.gather(
                c1.async_config_entry_first_refresh(),
                c2.async_config_entry_first_refresh(),
                c3.async_config_entry_first_refresh(),
            )

        self.assertEqual(max_concurrent, 1)
        self.assertEqual(active_connections, 0)

    async def test_async_unload_entry_handles_missing_domain_data(self) -> None:
        hass = HomeAssistant()
        entry = ConfigEntry(entry_id="missing_domain_entry")
        self.assertNotIn(DOMAIN, hass.data)
        self.assertTrue(await async_unload_entry(hass, entry))


class TestAlarmHistoryCaching(unittest.IsolatedAsyncioTestCase):
    async def test_fetched_once_then_cached_on_steady_state_polls(self) -> None:
        hass = HomeAssistant()
        coord = OduCoordinator(hass, "AA:BB:CC:DD:EE:20", 60)
        history_calls = 0

        class _CountingSession(_FakeSession):
            async def read_alarm_history(self) -> list[str]:
                nonlocal history_calls
                history_calls += 1
                return ["A042_O Low Pressure", "A011_O High Discharge"]

        with (
            patch(
                "custom_components.econet_ble.coordinator.bluetooth.async_ble_device_from_address",
                return_value=object(),
            ),
            patch(
                "custom_components.econet_ble.coordinator.establish_connection",
                new=AsyncMock(side_effect=lambda *a, **kw: _FakeClient()),
            ),
            patch(
                "custom_components.econet_ble.coordinator.OduSession",
                side_effect=lambda c, d, k: _CountingSession(c, d, k),
            ),
            patch(
                "custom_components.econet_ble.coordinator.time.monotonic",
                side_effect=[100.0, 160.0, 220.0],
            ),
        ):
            await coord.async_config_entry_first_refresh()
            await coord.async_refresh()
            await coord.async_refresh()

        self.assertEqual(history_calls, 1)
        self.assertEqual(
            coord.data["alarm_history"],
            ["A042_O Low Pressure", "A011_O High Discharge"],
        )

    async def test_empty_history_is_also_cached(self) -> None:
        hass = HomeAssistant()
        coord = OduCoordinator(hass, "AA:BB:CC:DD:EE:21", 60)
        history_calls = 0

        class _EmptyHistorySession(_FakeSession):
            async def read_alarm_history(self) -> list[str]:
                nonlocal history_calls
                history_calls += 1
                return []

        with (
            patch(
                "custom_components.econet_ble.coordinator.bluetooth.async_ble_device_from_address",
                return_value=object(),
            ),
            patch(
                "custom_components.econet_ble.coordinator.establish_connection",
                new=AsyncMock(side_effect=lambda *a, **kw: _FakeClient()),
            ),
            patch(
                "custom_components.econet_ble.coordinator.OduSession",
                side_effect=lambda c, d, k: _EmptyHistorySession(c, d, k),
            ),
            patch(
                "custom_components.econet_ble.coordinator.time.monotonic",
                side_effect=[100.0, 160.0],
            ),
        ):
            await coord.async_config_entry_first_refresh()
            await coord.async_refresh()

        self.assertEqual(history_calls, 1)
        self.assertEqual(coord.data["alarm_history"], [])

    async def test_refetched_when_active_alarms_change(self) -> None:
        hass = HomeAssistant()
        coord = OduCoordinator(hass, "AA:BB:CC:DD:EE:22", 60)
        history_calls = 0
        polls = [
            ([], ["A010 Old Fault"]),
            (["A099 New Fault"], ["A099 New Fault", "A010 Old Fault"]),
            (["A099 New Fault"], ["A099 New Fault", "A010 Old Fault"]),
        ]
        poll_idx = 0

        class _ChangingSession(_FakeSession):
            async def read_active_alarms(self) -> list[str]:
                return list(polls[poll_idx][0])

            async def read_alarm_history(self) -> list[str]:
                nonlocal history_calls
                history_calls += 1
                return list(polls[poll_idx][1])

        with (
            patch(
                "custom_components.econet_ble.coordinator.bluetooth.async_ble_device_from_address",
                return_value=object(),
            ),
            patch(
                "custom_components.econet_ble.coordinator.establish_connection",
                new=AsyncMock(side_effect=lambda *a, **kw: _FakeClient()),
            ),
            patch(
                "custom_components.econet_ble.coordinator.OduSession",
                side_effect=lambda c, d, k: _ChangingSession(c, d, k),
            ),
            patch(
                "custom_components.econet_ble.coordinator.time.monotonic",
                side_effect=[100.0, 160.0, 220.0],
            ),
        ):
            await coord.async_config_entry_first_refresh()
            poll_idx = 1
            await coord.async_refresh()
            poll_idx = 2
            await coord.async_refresh()

        self.assertEqual(history_calls, 2)
        self.assertEqual(coord.data["alarm_history"][0], "A099 New Fault")

    async def test_refetched_when_alarms_count_changes(self) -> None:
        hass = HomeAssistant()
        coord = OduCoordinator(hass, "AA:BB:CC:DD:EE:23", 60, category="furnace")
        history_calls = 0
        counts = [0, 1]
        idx = 0

        class _CountSession(_FakeSession):
            async def read_status(self) -> dict:
                return {"HVACMODE": "IDLE", "ALARMS": counts[idx]}

            async def read_alarm_history(self) -> list[str]:
                nonlocal history_calls
                history_calls += 1
                return [f"fault_{idx}"]

        with (
            patch(
                "custom_components.econet_ble.coordinator.bluetooth.async_ble_device_from_address",
                return_value=object(),
            ),
            patch(
                "custom_components.econet_ble.coordinator.establish_connection",
                new=AsyncMock(side_effect=lambda *a, **kw: _FakeClient()),
            ),
            patch(
                "custom_components.econet_ble.coordinator.OduSession",
                side_effect=lambda c, d, k: _CountSession(c, d, k),
            ),
            patch(
                "custom_components.econet_ble.coordinator.time.monotonic",
                side_effect=[100.0, 160.0],
            ),
        ):
            await coord.async_config_entry_first_refresh()
            idx = 1
            await coord.async_refresh()

        self.assertEqual(history_calls, 2)
        self.assertEqual(coord.data["alarm_history"], ["fault_1"])

    async def test_refetched_after_history_refresh_interval(self) -> None:
        hass = HomeAssistant()
        coord = OduCoordinator(hass, "AA:BB:CC:DD:EE:24", 60)
        history_calls = 0

        class _TimedSession(_FakeSession):
            async def read_alarm_history(self) -> list[str]:
                nonlocal history_calls
                history_calls += 1
                return [f"poll_{history_calls}"]

        with (
            patch(
                "custom_components.econet_ble.coordinator.bluetooth.async_ble_device_from_address",
                return_value=object(),
            ),
            patch(
                "custom_components.econet_ble.coordinator.establish_connection",
                new=AsyncMock(side_effect=lambda *a, **kw: _FakeClient()),
            ),
            patch(
                "custom_components.econet_ble.coordinator.OduSession",
                side_effect=lambda c, d, k: _TimedSession(c, d, k),
            ),
            patch(
                "custom_components.econet_ble.coordinator.time.monotonic",
                side_effect=[
                    100.0,
                    100.0 + HISTORY_REFRESH_INTERVAL - 1,
                    100.0 + HISTORY_REFRESH_INTERVAL,
                ],
            ),
        ):
            await coord.async_config_entry_first_refresh()
            await coord.async_refresh()
            self.assertEqual(history_calls, 1)
            await coord.async_refresh()
            self.assertEqual(history_calls, 2)
            self.assertEqual(coord.data["alarm_history"], ["poll_2"])

    async def test_history_disabled_never_reads_alarm_history(self) -> None:
        hass = HomeAssistant()
        coord = OduCoordinator(hass, "AA:BB:CC:DD:EE:25", 60, history=False)
        history_calls = 0

        class _NoHistorySession(_FakeSession):
            async def read_alarm_history(self) -> list[str]:
                nonlocal history_calls
                history_calls += 1
                return ["should_not_be_read"]

        with (
            patch(
                "custom_components.econet_ble.coordinator.bluetooth.async_ble_device_from_address",
                return_value=object(),
            ),
            patch(
                "custom_components.econet_ble.coordinator.establish_connection",
                new=AsyncMock(side_effect=lambda *a, **kw: _FakeClient()),
            ),
            patch(
                "custom_components.econet_ble.coordinator.OduSession",
                side_effect=lambda c, d, k: _NoHistorySession(c, d, k),
            ),
        ):
            await coord.async_config_entry_first_refresh()

        self.assertEqual(history_calls, 0)
        self.assertEqual(coord.data["alarm_history"], [])


if __name__ == "__main__":
    unittest.main()
