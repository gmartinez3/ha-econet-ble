"""Unit tests for protocol framing, parsing, and HWSTATUS decoding."""

from __future__ import annotations

import struct
import unittest

from tests._ha_stubs import install_stubs

install_stubs()

from custom_components.econet_ble import protocol
from custom_components.econet_ble.coordinator import (
    clean,
    parse_hwstatus,
    suppress_absent_indoor,
)


def _wrap_frame(body: bytes) -> bytes:
    return body + protocol.crc16(body)


class TestProtocol(unittest.TestCase):
    def test_crc16_roundtrip_and_corruption(self) -> None:
        frame = protocol.build_read(["TEMP_OAT"])
        self.assertTrue(protocol.crc_ok(frame))
        corrupted = bytearray(frame)
        corrupted[5] ^= 0xFF
        self.assertFalse(protocol.crc_ok(bytes(corrupted)))
        self.assertFalse(protocol.crc_ok(b"\x00\x01"))

    def test_build_read_single_and_multi(self) -> None:
        single = protocol.build_read(["TEMP_OAT"])
        self.assertEqual(single[14], 0x01)  # class 01
        multi = protocol.build_read(["TEMP_OAT", "HVACMODE"])
        self.assertEqual(multi[14], 0x02)  # class 02
        self.assertTrue(protocol.crc_ok(multi))

    def test_classify_equipment_prefixes(self) -> None:
        self.assertEqual(protocol.classify("EcoNet-ODU-1234")[0], "odu")
        self.assertEqual(protocol.classify("EcoNet-FRN-ABCD")[0], "furnace")
        self.assertEqual(protocol.classify("EcoNet-ULN-9999")[0], "furnace")
        self.assertEqual(protocol.classify("EcoNet-AHU-0001")[0], "air_handler")
        self.assertEqual(protocol.classify("EcoNet-PKG-0002")[0], "package_unit")
        for prefix in ("EcoNet-MWH-A1B2", "EcoNet-HWH-C3D4"):
            category, dest = protocol.classify(prefix)
            self.assertEqual(category, "water_heater")
            self.assertEqual(dest, bytes([0x80, 0x00, 0x20, 0x80]))
        self.assertIsNone(protocol.classify("OtherDevice"))
        self.assertIsNone(protocol.classify(None))

    def test_water_heater_objects_seeded(self) -> None:
        from custom_components.econet_ble.const import (
            OBJECTS_BY_CATEGORY,
            OBJECTS_BY_KEY,
        )

        self.assertIn("water_heater", OBJECTS_BY_CATEGORY)
        keys = {o.key for o in OBJECTS_BY_CATEGORY["water_heater"]}
        for key in ("WHTRMODE", "UPHTRTMP", "LOHTRTMP", "POWRWATT", "HOTWATER", "ALARMS"):
            self.assertIn(key, keys)
        self.assertIn("UPHTRTMP", OBJECTS_BY_KEY)

    def test_decode_record_types(self) -> None:
        ieee_rec = bytes([protocol.IEEE, 0, 0]) + struct.pack(">f", 72.5)
        self.assertAlmostEqual(protocol.decode_record(ieee_rec), 72.5, places=3)

        enum_rec = bytes([protocol.ENUM_TEXT, 0, 0, 0, 0]) + b"HI COOL\x00"
        self.assertEqual(protocol.decode_record(enum_rec), "HI COOL")

        text_rec = bytes([protocol.TEXT, 0, 0]) + b"A042_O Fault\x00" + b"\x00"
        self.assertEqual(protocol.decode_record(text_rec), "A042_O Fault")

        byte_rec = bytes([protocol.BYTE_STREAM, 0, 0, 0x01, 0xAB, 0x00])
        self.assertEqual(protocol.decode_record(byte_rec), "01-AB")

        err_rec = bytes([0x01, 0, 0])
        self.assertIsNone(protocol.decode_record(err_rec))

    def test_parse_multi_and_scan_record_types(self) -> None:
        rec1 = bytes([protocol.IEEE, 0, 0]) + struct.pack(">f", 68.0)
        rec2 = bytes([0x01])  # object not found
        header = bytes(14)
        payload = bytes([len(rec1)]) + rec1 + bytes([len(rec2)]) + rec2
        frame = _wrap_frame(header + payload)

        values = protocol.parse_multi(frame)
        self.assertEqual(len(values), 2)
        self.assertAlmostEqual(values[0], 68.0, places=3)
        self.assertIsNone(values[1])
        self.assertEqual(protocol.scan_record_types(frame), [protocol.IEEE, 0x01])


class TestCoordinatorHelpers(unittest.TestCase):
    def test_parse_hwstatus_real_136_byte_capture(self) -> None:
        # Real 136-byte capture from AC-FRN1-F1-01-19 (downstairs lo-fire)
        down_a = (
            "00-00-03-F0-FF-FF-03-94-00-00-28-00-00-00-00-01-01-01-00-00-00-01-"
            "00-00-00-01-00-00-01-2B-05-14-02-00-00-00-00-28-38-03-1D-FE-70-FF-"
            "00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-"
            "00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-00-"
            "00-00-00-00-9B-00-29-01-0D-00-1B-00-00-9D-00-00-55-00-04-6E-00-00-"
            "2E-00-1D-00-06-00-48-00-00-1D-00-00-11-00-01-97-00-61-00-00-00-00-"
            "00-00-FE-70"
        )
        parsed = parse_hwstatus(down_a)
        self.assertEqual(parsed["HW_CFM"], 1008)
        self.assertEqual(parsed["HW_RPM"], 916)
        # BLE[4:6] is 0xFFFF (unpopulated), so HW_STATP must NOT be emitted
        self.assertNotIn("HW_STATP", parsed)
        self.assertAlmostEqual(parsed["HW_RTMP"], 79.7, places=1)
        self.assertEqual(parsed["HW_LHCYC"], 157)
        self.assertEqual(parsed["HW_HHCYC"], 85)
        self.assertEqual(parsed["HW_BLCYC"], 1134)
        self.assertEqual(parsed["HW_LHHRS"], 29)
        self.assertEqual(parsed["HW_HHHRS"], 17)
        self.assertEqual(parsed["HW_BLHRS"], 407)
        self.assertEqual(parsed["HW_PDAYS"], 97)

    def test_parse_hwstatus_populated_static_and_sentinels(self) -> None:
        raw = bytearray(44)
        raw[2], raw[3] = 0x03, 0xE8  # 1000 CFM
        raw[4], raw[5] = 0x0A, 0x50  # 2640 / 5280 = 0.500 inH2O
        raw[6], raw[7] = 0x02, 0xBC  # 700 RPM
        raw[39], raw[40] = 0xFE, 0x70  # -40.0 F sentinel
        parsed = parse_hwstatus(protocol.to_hex(bytes(raw)))
        self.assertEqual(parsed["HW_CFM"], 1000)
        self.assertEqual(parsed["HW_RPM"], 700)
        self.assertEqual(parsed["HW_STATP"], 0.5)
        self.assertEqual(parsed["HW_RTMP"], -40.0)
        self.assertIsNone(clean("HW_RTMP", parsed["HW_RTMP"]))
        self.assertEqual(parse_hwstatus("not-hex"), {})
        self.assertEqual(parse_hwstatus("01-02-03"), {})

    def test_clean_sentinels_and_types(self) -> None:
        self.assertIsNone(clean("TEMP_OAT", -40.000004))
        self.assertEqual(clean("TEMP_OAT", 75.2), 75.2)
        self.assertIsNone(clean("PRES_SUC", -14.7))
        self.assertEqual(clean("ISCSPEED", 1800.0), 1800)
        self.assertIsNone(clean("HVACMODE", "   "))
        self.assertEqual(clean("HVACMODE", " LO COOL "), "LO COOL")

    def test_suppress_absent_indoor(self) -> None:
        values = {
            "IDUEVPOS": 0.0,
            "IDUEXVSH": 0.0,
            "IDU_SUCT": 0.0,
            "IDU__SST": 0.0,
            "IDU_SUCP": 0.0,
            "TEMP_OAT": 70.0,
        }
        suppress_absent_indoor(values)
        self.assertIsNone(values["IDU_SUCP"])
        self.assertEqual(values["TEMP_OAT"], 70.0)


if __name__ == "__main__":
    unittest.main()
