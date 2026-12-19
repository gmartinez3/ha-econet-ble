"""Polling coordinator for the EcoNet ODU."""

from __future__ import annotations

import logging
from datetime import timedelta

from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, INDOOR_KEYS, OBJECTS_BY_CATEGORY, OBJECTS_BY_KEY
from .device import OduError, OduSession
from .protocol import EQUIPMENT_TYPES, ODU_ADDR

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
        history: bool = False,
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
            session = OduSession(client, self._dest, self._read_keys)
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

        if not self._discovery_reported:
            self._discovery_reported = True
            report = ", ".join(
                f"{key}={status}"
                for key, status in sorted(session.key_status.items())
            )
            _LOGGER.warning(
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
                _LOGGER.warning(
                    "%s undecoded object %s raw frame: %s",
                    self.address, key, session.key_frame[key],
                )
            hwstatus = raw.get("HWSTATUS")
            if hwstatus:
                _LOGGER.warning(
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

        return {
            "values": values,
            "active_alarms": active,
            "alarm_history": history,
            "max_frame": session.max_frame,
        }


def parse_hwstatus(hexblock: str) -> dict:
    """Slice the BLE HWSTATUS composite block into derived values.

    BLE layout differs from the RS485 bus broadcast (128 vs 138+ bytes);
    offsets here were confirmed against running-vs-idle captures on
    AC-FRN1-F1-01-19 furnace firmware.
    """
    try:
        b = bytes(int(part, 16) for part in hexblock.split("-"))
    except ValueError:
        return {}
    if len(b) < 11:
        return {}
    return {
        "HW_CFM": (b[2] << 8) + b[3],
        "HW_RPM": (b[6] << 8) + b[7],
        "HW_STATP": round(b[10] / 100.0, 3),
    }
