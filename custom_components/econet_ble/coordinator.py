"""Polling coordinator for the EcoNet ODU."""

from __future__ import annotations

import asyncio
import logging
import struct
import time
from datetime import timedelta

from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    DOMAIN,
    HISTORY_REFRESH_INTERVAL,
    INDOOR_KEYS,
    INITIAL_CONNECT_ATTEMPTS,
    OBJECTS_BY_CATEGORY,
    OBJECTS_BY_KEY,
    POLL_CONNECT_ATTEMPTS,
)
from .device import OduError, OduSession
from .protocol import EQUIPMENT_TYPES, ODU_ADDR

_LOGGER = logging.getLogger(__name__)


def _get_ble_lock(hass: HomeAssistant) -> asyncio.Lock:
    """Return the per-HomeAssistant lock serializing EcoNet BLE connections."""
    return hass.data.setdefault(f"{DOMAIN}_ble_lock", asyncio.Lock())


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
        # HA state strings cap at 255 chars; long byte-stream hex (HWSTATUS)
        # is diagnostic-only in the state -- the full value is logged once
        # per boot in the discovery report.
        return text[:250] or None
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
        self,
        hass: HomeAssistant,
        address: str,
        interval: int,
        history: bool = True,
        category: str = "odu",
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} {address}",
            update_interval=timedelta(seconds=interval),
        )
        self.address = address
        self.category = category
        self._history = history
        self.objects = OBJECTS_BY_CATEGORY.get(category, OBJECTS_BY_CATEGORY["odu"])
        self._read_keys = tuple(o.key for o in self.objects if not o.derived)
        self._dest = next(
            (info[1] for info in EQUIPMENT_TYPES.values() if info[0] == category),
            ODU_ADDR,
        )
        self._discovery_reported = False
        self._alarm_history: list[str] | None = None
        self._alarm_history_at: float = 0.0
        self._last_active_alarms: list[str] | None = None
        self._last_alarm_count: int | None = None

    def _should_refresh_history(
        self, active: list[str], alarm_count: int | None, now: float
    ) -> bool:
        if not self._history:
            return False
        if self._alarm_history is None:
            return True
        if active != self._last_active_alarms:
            return True
        if alarm_count is not None and alarm_count != self._last_alarm_count:
            return True
        return (now - self._alarm_history_at) >= HISTORY_REFRESH_INTERVAL

    async def _async_update_data(self) -> dict:
        # Serialize EcoNet BLE polls per HA instance so multiple configured
        # units do not contend for ESPHome Bluetooth proxy connection slots at
        # startup or during overlapping periodic refreshes.
        async with _get_ble_lock(self.hass):
            # HA keeps a live advertisement registry across every adapter and
            # proxy, so this resolves immediately -- no discovery wait.
            device = bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            if device is None:
                raise UpdateFailed(
                    f"Waiting for Bluetooth proxy / advertisement for {self.address}"
                )

            max_attempts = (
                INITIAL_CONNECT_ATTEMPTS
                if self.data is None
                else POLL_CONNECT_ATTEMPTS
            )

            # The BLEDevice carries its source scanner in .details, so this
            # routes over a proxy or a local adapter transparently.
            try:
                client = await establish_connection(
                    BleakClientWithServiceCache,
                    device,
                    self.address,
                    max_attempts=max_attempts,
                    use_services_cache=True,
                )
            except (BleakError, TimeoutError, OSError) as exc:
                raise UpdateFailed(
                    f"Failed to connect to {self.address}: {exc}"
                ) from exc

            try:
                session = OduSession(client, self._dest, self._read_keys)
                await session.start()
                raw = await session.read_status()
                active = await session.read_active_alarms()
                alarm_count = clean("ALARMS", raw.get("ALARMS"))
                now = time.monotonic()
                history_refreshed = self._should_refresh_history(
                    active, alarm_count, now
                )
                if history_refreshed:
                    history = await session.read_alarm_history()
                else:
                    history = (
                        list(self._alarm_history)
                        if self._alarm_history is not None
                        else []
                    )
            except (OduError, BleakError, TimeoutError, OSError) as exc:
                raise UpdateFailed(str(exc)) from exc
            finally:
                try:
                    await client.disconnect()
                except Exception:  # noqa: BLE001 - teardown is best effort
                    _LOGGER.debug("disconnect failed", exc_info=True)

        if not self._discovery_reported:
            self._discovery_reported = True
            report = ", ".join(
                f"{key}={status}"
                for key, status in sorted(session.key_status.items())
            )
            _LOGGER.info(
                "%s object discovery report (%s): %s",
                self.address, self.category, report,
            )
            # Keys the board answered but which produced no decoded value are
            # the reverse-engineering frontier: dump their raw frames so the
            # encoding can be analyzed byte-by-byte.
            undecoded = sorted(
                key for key in self._read_keys
                if session.key_status.get(key) == "ok"
                and raw.get(key) is None
                and key in session.key_frame
            )
            for key in undecoded:
                _LOGGER.info(
                    "%s undecoded object %s raw frame: %s",
                    self.address, key, session.key_frame[key],
                )
            hwstatus = raw.get("HWSTATUS")
            if hwstatus:
                _LOGGER.info(
                    "%s HWSTATUS composite block: %s",
                    self.address, hwstatus,
                )

        hwstatus_raw = raw.get("HWSTATUS")
        if isinstance(hwstatus_raw, str) and hwstatus_raw:
            raw.update(parse_hwstatus(hwstatus_raw))

        values = {key: clean(key, value) for key, value in raw.items()}
        if self.category == "odu":
            suppress_absent_indoor(values)
        if not any(v is not None for v in values.values()):
            raise UpdateFailed("connected but no object returned a value")

        if history_refreshed:
            self._alarm_history = list(history)
            self._alarm_history_at = now
        self._last_active_alarms = list(active)
        if alarm_count is not None:
            self._last_alarm_count = alarm_count

        return {
            "values": values,
            "active_alarms": active,
            "alarm_history": list(history),
            "max_frame": session.max_frame,
        }


def _u24(buf: bytes, offset: int) -> int:
    return (buf[offset] << 16) | (buf[offset + 1] << 8) | buf[offset + 2]


def parse_hwstatus(hexblock: str) -> dict:
    """Slice the 136-byte BLE HWSTATUS composite block into derived values.

    BLE layout strips the 11-byte RS485 header documented by esphome-econet,
    so every field maps cleanly via BLE[i] = RS485[i + 11]. Confirmed against
    running-vs-idle captures on AC-FRN1-F1-01-19 furnace firmware.
    """
    try:
        b = bytes(int(part, 16) for part in hexblock.split("-"))
    except ValueError:
        return {}
    if len(b) < 8:
        return {}
    out: dict = {
        "HW_CFM": (b[2] << 8) + b[3],
        "HW_RPM": (b[6] << 8) + b[7],
    }
    raw_statp = (b[4] << 8) + b[5]
    if raw_statp != 0xFFFF:
        out["HW_STATP"] = round(raw_statp / 5280.0, 3)
    if len(b) >= 41:
        out["HW_RTMP"] = struct.unpack(">h", b[39:41])[0] / 10.0
    if len(b) >= 128:
        out["HW_LHCYC"] = _u24(b, 99)
        out["HW_HHCYC"] = _u24(b, 102)
        out["HW_BLCYC"] = _u24(b, 105)
        out["HW_LHHRS"] = _u24(b, 117)
        out["HW_HHHRS"] = _u24(b, 120)
        out["HW_BLHRS"] = _u24(b, 123)
        out["HW_PDAYS"] = (b[126] << 8) + b[127]
    return out
