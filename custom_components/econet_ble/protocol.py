"""
Rheem/Ruud EcoNet ODU wire protocol.

Pure framing and parsing -- no Home Assistant, no bleak, no I/O. Kept dependency
free so it can be unit tested against captured frames.

See ODU_BLE_PROTOCOL.md for byte-level notes.
"""

from __future__ import annotations

import struct

NUS_SERVICE = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
NUS_TX = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
NUS_RX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"

ODU_ADDR = bytes([0x80, 0x00, 0x04, 0x00])
APP_ADDR = bytes([0x80, 0x00, 0x03, 0x00])
OP_READ = 0x1E
PROP_SHORT = 0x01

#: Advertised-name prefix -> (equipment category, board address).
#: Board addresses per ODU_BLE_PROTOCOL.md §1 "Device identification".
#: The MWH/HWH water-heater prefixes and their board address come from
#: nijave/econet-ble's BLE.md (reverse-engineered from the decompiled Rheem
#: Contractor Android app) -- experimental, not yet validated on hardware.
EQUIPMENT_TYPES: dict[str, tuple[str, bytes]] = {
    "EcoNet-ODU": ("odu", bytes([0x80, 0x00, 0x04, 0x00])),
    "EcoNet-AHU": ("air_handler", bytes([0x80, 0x00, 0x03, 0xC0])),
    "EcoNet-FRN": ("furnace", bytes([0x80, 0x00, 0x01, 0xC0])),
    "EcoNet-ULN": ("furnace", bytes([0x80, 0x00, 0x01, 0xC0])),
    "EcoNet-PKG": ("package_unit", bytes([0x80, 0x00, 0x01, 0xC0])),
    "EcoNet-MWH": ("water_heater", bytes([0x80, 0x00, 0x20, 0x80])),
    "EcoNet-HWH": ("water_heater", bytes([0x80, 0x00, 0x20, 0x80])),
}


def classify(name: str | None) -> tuple[str, bytes] | None:
    """Map an advertised BLE name to (equipment category, board address)."""
    if not name:
        return None
    for prefix, info in EQUIPMENT_TYPES.items():
        if name.startswith(prefix):
            return info
    return None

IEEE, TEXT, ENUM_TEXT, ENUM_NUM, BYTE_STREAM = 0x80, 0x81, 0x82, 0x83, 0x84
ERRORS = {
    0x01: "object not found",
    0x02: "not writable",
    0x04: "type conflict",
    # Not an error strictly speaking: the object exists in the namespace
    # but this board, in its current configuration, refuses to serve it.
    # Confirmed on AC-FRN1-F1-01-19 furnace firmware for F_ACTCFM & friends
    # in legacy (non-communicating) installs; same sentinel esphome-econet
    # documents over RS485.
    0x15: "unsupported",
}

CHUNK = 2


def crc16(data: bytes) -> bytes:
    """CRC-16/ARC (poly 0xA001 reflected, init 0), appended little-endian."""
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return bytes([crc & 0xFF, (crc >> 8) & 0xFF])


def crc_ok(frame: bytes) -> bool:
    return len(frame) > 2 and crc16(frame[:-2]) == frame[-2:]


def obj_id(name: str) -> bytes:
    raw = name.encode("ascii")
    if len(raw) > 8:
        raise ValueError(f"object name too long: {name}")
    return raw.ljust(8, b"\x00")


def build_read(names: list[str], dest: bytes = ODU_ADDR) -> bytes:
    """Build a class-01 (single) or class-02 (multi) read command."""
    frame = (
        dest
        + b"\x00"
        + APP_ADDR
        + b"\x00"
        + bytes([(10 * len(names) + 2) & 0xFF])
        + b"\x00\x00"
        + bytes([OP_READ])
        + bytes([0x02 if len(names) > 1 else 0x01])
        + bytes([PROP_SHORT])
    )
    for name in names:
        frame += b"\x00\x00" + obj_id(name)
    return frame + crc16(frame)


def to_hex(data: bytes) -> str:
    """BoardResponse.toHex: %02X per byte, joined with '-'."""
    return "-".join(f"{b:02X}" for b in data)


def _text(data: bytes) -> str:
    return data.split(b"\x00")[0].decode("utf-8", "replace").strip()


def decode_record(rec: bytes):
    """One length-prefixed record from a class-02 response."""
    if not rec:
        return None
    dtype = rec[0]
    if dtype in ERRORS:
        return None
    if dtype == IEEE:
        return struct.unpack(">f", rec[3:7])[0]
    if dtype == ENUM_TEXT:
        return _text(rec[5:])
    if dtype == TEXT:
        return _text(rec[3:-1])
    if dtype == BYTE_STREAM:
        return to_hex(rec[3:-1])
    return None


def scan_record_types(frame: bytes) -> list[int]:
    """dtype byte of each record in a class-02 response, positionally.

    Diagnostic companion to parse_multi: lets callers distinguish
    "object not found" (0x01) from a plain missing value, which is what
    makes equipment object discovery possible -- the board is a yes/no
    oracle for candidate object names.
    """
    out, i, end = [], 14, len(frame) - 3
    while i <= end:
        n = frame[i]
        rec = frame[i + 1 : i + 1 + n]
        out.append(rec[0] if rec else -1)
        i += n + 1
    return out


def parse_multi(frame: bytes) -> list:
    """Class-02 response: length-prefixed records from offset 14 to CRC."""
    out, i, end = [], 14, len(frame) - 3
    while i <= end:
        n = frame[i]
        out.append(decode_record(frame[i + 1 : i + 1 + n]))
        i += n + 1
    return out


def parse_single(frame: bytes):
    """Class-01 / property-SHORT response. Returns (value, (min, max))."""
    if len(frame) < 29:
        return None, None
    dtype = frame[14]
    if dtype in ERRORS:
        return None, None
    rng = (
        struct.unpack(">f", frame[17:21])[0],
        struct.unpack(">f", frame[21:25])[0],
    )
    if dtype == IEEE:
        return struct.unpack(">f", frame[25:29])[0], rng
    end = frame[10] + 13
    if dtype == ENUM_TEXT:
        return _text(frame[27 : frame[10] + 14]), rng
    if dtype == BYTE_STREAM:
        return to_hex(frame[25:end]), rng
    return _text(frame[25:end]), rng


def select_characteristics(services):
    """
    Filter to the NUS UUIDs first (this keeps the Nordic DFU control point out --
    it advertises [write, indicate] and would otherwise match), then assign roles
    by GATT properties, since some firmware exposes one characteristic that does
    both.

    Returns (write_char, notify_char, use_write_response).
    """
    universal = write_c = notify_c = None
    for service in services:
        for char in service.characteristics:
            if str(char.uuid).lower() not in (NUS_TX, NUS_RX):
                continue
            props = set(char.properties)
            can_write = "write" in props
            can_notify = "notify" in props or "indicate" in props
            if can_write and can_notify:
                universal = char
            if can_notify:
                notify_c = char
            if can_write:
                write_c = char
    if universal is not None:
        write_c = notify_c = universal
    if write_c is None or notify_c is None:
        raise RuntimeError("no usable NUS write/notify characteristic pair")
    use_response = "write-without-response" not in set(write_c.properties)
    return write_c, notify_c, use_response


def is_auth_error(exc: Exception) -> bool:
    """ATT 0x05 Insufficient Authentication / 0x0F Insufficient Encryption."""
    msg = str(exc).lower()
    return (
        "error=5" in msg
        or "error=15" in msg
        or "insufficient authentication" in msg
        or "insufficient encryption" in msg
    )
