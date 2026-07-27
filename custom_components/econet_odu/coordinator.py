"""Polling coordinator for the EcoNet ODU."""

from __future__ import annotations

import logging
from datetime import timedelta

from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, INDOOR_KEYS, OBJECTS_BY_KEY
from .device import OduError, OduSession

_LOGGER = logging.getLogger(__name__)


def clean(key: str, value):
    """
    Map a raw reading to a publishable state.

    The board signals "no sensor fitted" with magic values (-40 °F, 0/-14.7 psi).
    """
    obj = OBJECTS_BY_KEY.get(key)
    if obj is None or value is None:
        return None
    if obj.sentinels:
        # The board returns, e.g. -40.000004, which would slip past an == check.
        try:
            if round(float(value), 1) in obj.sentinels:
                return None
        except (TypeError, ValueError):
            pass
    if obj.kind == "int":
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    if obj.kind == "text":
        text = str(value).strip()
        return text or None
    return value


def suppress_absent_indoor(values: dict) -> None:
    """
    Blank the indoor block when no indoor unit is reporting.

    The tell is IDU_SUCP: 0 PSIA is a perfect vacuum, which cannot be a real
    reading from a charged system. Only blank when the whole block is zero, so
    this self-heals if a communicating indoor unit is ever fitted.
    """
    block = [values.get(key) for key in INDOOR_KEYS]
    if any(value is None for value in block):
        return
    try:
        if all(float(value) == 0.0 for value in block):
            for key in INDOOR_KEYS:
                values[key] = None
    except (TypeError, ValueError):
        return


class OduCoordinator(DataUpdateCoordinator[dict]):
    """Connect, read everything, disconnect. Repeat on an interval."""

    def __init__(
        self, hass: HomeAssistant, address: str, interval: int, history: bool = False
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} {address}",
            update_interval=timedelta(seconds=interval),
        )
        self.address = address
        self._history = history

    async def _async_update_data(self) -> dict:
        # HA keeps a live advertisement registry across every adapter and proxy,
        # so this resolves immediately -- no discovery wait.
        device = bluetooth.async_ble_device_from_address(
            self.hass, self.address, connectable=True
        )
        if device is None:
            raise UpdateFailed(f"{self.address} is not currently reachable")

        # The BLEDevice carries its source scanner in .details, so this routes
        # over a proxy or a local adapter transparently.
        client = await establish_connection(
            BleakClientWithServiceCache,
            device,
            self.address,
            max_attempts=2,
        )
        try:
            session = OduSession(client)
            await session.start()
            raw = await session.read_status()
            active = await session.read_active_alarms()
            history = await session.read_alarm_history() if self._history else []
        except OduError as exc:
            raise UpdateFailed(str(exc)) from exc
        finally:
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001 - teardown is best effort
                _LOGGER.debug("disconnect failed", exc_info=True)

        values = {key: clean(key, value) for key, value in raw.items()}
        suppress_absent_indoor(values)
        if not any(v is not None for v in values.values()):
            raise UpdateFailed("connected but no object returned a value")

        return {
            "values": values,
            "active_alarms": active,
            "alarm_history": history,
            "max_frame": session.max_frame,
        }
