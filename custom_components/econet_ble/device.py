"""BLE session handling for one EcoNet ODU.

Sits on top of any BleakClient, so it works over a local adapter or an ESPHome
bluetooth proxy without knowing the difference.
"""

from __future__ import annotations

import asyncio
import logging

from .const import ALARM_HISTORY_KEYS, ALARM_KEYS, COMMAND_TIMEOUT, READ_KEYS
from .protocol import (
    CHUNK,
    ERRORS,
    ODU_ADDR,
    build_read,
    crc_ok,
    is_auth_error,
    parse_multi,
    parse_single,
    scan_record_types,
    select_characteristics,
    to_hex,
)

_LOGGER = logging.getLogger(__name__)


class OduError(Exception):
    """Any failure that should mark the coordinator update as failed."""


class OduSession:
    """
    One connected conversation with the ODU.

    Only one command may be in flight: the protocol has no correlation id, so
    replies are matched to requests purely by ordering.
    """

    def __init__(self, client, dest: bytes = ODU_ADDR, keys=READ_KEYS) -> None:
        self._client = client
        self._dest = dest
        self._keys = tuple(keys)
        self._reply: asyncio.Future | None = None
        self._write_c = None
        self._notify_c = None
        self._use_response = False
        self.max_frame = 0
        #: Per-key outcome of the most recent read: "ok", an error string from
        #: protocol.ERRORS (e.g. "object not found"), or "no response". This
        #: is the discovery signal for equipment whose object dictionary is
        #: not yet documented.
        self.key_status: dict[str, str] = {}
        #: Per-key raw response frame hex, for reverse-engineering objects
        #: whose encoding is not yet understood.
        self.key_frame: dict[str, str] = {}

    def _on_notify(self, _sender, data: bytearray) -> None:
        if self._reply is not None and not self._reply.done():
            self._reply.set_result(bytes(data))

    async def start(self) -> None:
        """Subscribe to notifications, pairing first if the board demands it."""
        self._write_c, self._notify_c, self._use_response = select_characteristics(
            self._client.services
        )
        try:
            await self._client.start_notify(self._notify_c, self._on_notify)
        except Exception as exc:  # noqa: BLE001 - re-raised below if unrelated
            if not is_auth_error(exc):
                raise
            # The ODU refuses the CCCD write on an unencrypted link. ESPHome
            # pairs without bonding unless auth_req_mode is set, so encryption
            # must be re-established on each fresh connection.
            _LOGGER.debug("CCCD write refused, pairing then retrying")
            await self._client.pair()
            await self._client.start_notify(self._notify_c, self._on_notify)

    async def _exchange(self, names: list[str]) -> bytes | None:
        if not self._client.is_connected:
            raise OduError("link dropped")
        loop = asyncio.get_running_loop()
        self._reply = loop.create_future()
        try:
            await self._client.write_gatt_char(
                self._write_c, build_read(names, self._dest), response=self._use_response
            )
        except Exception as exc:  # noqa: BLE001
            raise OduError(f"write failed: {exc}") from exc
        try:
            frame = await asyncio.wait_for(self._reply, COMMAND_TIMEOUT)
        except asyncio.TimeoutError:
            if not self._client.is_connected:
                raise OduError("link dropped awaiting response") from None
            _LOGGER.debug("timeout reading %s", names)
            return None
        self.max_frame = max(self.max_frame, len(frame))
        if not crc_ok(frame):
            # Truncation, not corruption -- an MTU too small to carry a whole
            # frame is the usual cause.
            _LOGGER.debug("bad CRC for %s (%d bytes)", names, len(frame))
            return None
        return frame

    async def read_one(self, name: str):
        frame = await self._exchange([name])
        if frame is None:
            self.key_status[name] = "no response"
            return None
        dtype = frame[14] if len(frame) > 14 else -1
        self.key_status[name] = ERRORS.get(dtype, "ok")
        self.key_frame[name] = to_hex(frame)
        return parse_single(frame)[0]

    async def read_chunk(self, names: list[str]) -> list:
        if len(names) == 1:
            return [await self.read_one(names[0])]
        frame = await self._exchange(names)
        if frame is None:
            for name in names:
                self.key_status[name] = "no response"
            return [None] * len(names)
        values = parse_multi(frame)
        values += [None] * (len(names) - len(values))
        dtypes = scan_record_types(frame)
        dtypes += [-1] * (len(names) - len(dtypes))
        for name, dtype in zip(names, dtypes):
            self.key_status[name] = ERRORS.get(dtype, "ok") if dtype >= 0 else "no record"
            self.key_frame[name] = to_hex(frame)
        return values[: len(names)]

    async def read_status(self) -> dict:
        """Read every System Status object, chunked as the app chunks them."""
        out: dict = {}
        remaining = list(self._keys)
        while remaining:
            chunk = remaining[:CHUNK]
            for key, value in zip(chunk, await self.read_chunk(chunk)):
                out[key] = value
            remaining = remaining[len(chunk):]
        return out

    async def _read_until_blank(self, keys) -> list[str]:
        found: list[str] = []
        for key in keys:
            text = await self.read_one(key)
            if not text:
                break
            found.append(str(text))
        return found

    async def read_active_alarms(self) -> list[str]:
        return await self._read_until_blank(ALARM_KEYS)

    async def read_alarm_history(self) -> list[str]:
        return await self._read_until_blank(ALARM_HISTORY_KEYS)
