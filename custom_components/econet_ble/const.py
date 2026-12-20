"""Constants and the ODU object map for the EcoNet ODU integration."""

from __future__ import annotations

from dataclasses import dataclass

DOMAIN = "econet_ble"

CONF_ADDRESS = "address"
CONF_SCAN_INTERVAL_SECONDS = "scan_interval_seconds"

#: A full refresh is 20 round trips with no pipelining. 60 s is a sane floor.
DEFAULT_SCAN_INTERVAL = 60
MIN_SCAN_INTERVAL = 30

#: Per-command timeout
COMMAND_TIMEOUT = 5.0

#: Connection retry budgets for bleak-retry-connector. Initial setup gets an
#: extra attempt to ride out ESPHome Bluetooth proxy startup contention.
INITIAL_CONNECT_ATTEMPTS = 3
POLL_CONNECT_ATTEMPTS = 2

#: Slow refresh cadence (seconds) for ALARMH01..ALARMH25 history when no active
#: fault change has triggered an immediate re-read.
HISTORY_REFRESH_INTERVAL = 3600


@dataclass(frozen=True)
class OduObject:
    """One readable object in the ODU's dictionary."""

    key: str          # 8-char ASCII object name on the wire
    name: str         # entity name (must be unique -- see PRCNTCAP/ISCSPEED)
    unit: str | None
    kind: str         # "float" | "int" | "text"
    #: Values the board uses to mean "no sensor fitted". Mapped to None so the
    #: entity reports unavailable rather than publishing a fake reading.
    sentinels: tuple[float, ...] = ()
    diagnostic: bool = False
    #: Not read on the wire: value is derived from another object's payload
    #: (the HWSTATUS composite block).
    derived: bool = False
    #: Registered but hidden until the user opts in -- for reverse-engineering
    #: aids that are noise in normal operation.
    disabled_by_default: bool = False


_TEMP_SENTINEL = (-40.0,)
_PRESS_SENTINEL = (0.0, -14.7)

ODU_OBJECTS: tuple[OduObject, ...] = (
    OduObject("IDUEVPOS", "Indoor EXV Position", "%", "float"),
    OduObject("IDUEXVSH", "Indoor EXV Superheat", "°F", "float"),
    OduObject("IDU_SUCT", "Indoor Suction Line Temp", "°F", "float"),
    OduObject("IDU__SST", "Indoor Saturated Suction Temp", "°F", "float"),
    OduObject("IDU_SUCP", "Indoor Suction Pressure", "psi", "float"),
    OduObject("HVACMODE", "Equipment Operating Status", None, "text"),
    OduObject("VSHP_CMD", "Operating Mode", None, "text"),
    OduObject("INVSPEED", "Compressor Desired Speed", "rpm", "int"),
    # PRCNTCAP and ISCSPEED share a label in the app; disambiguated here because
    # Home Assistant needs unique entity names.
    OduObject("PRCNTCAP", "Compressor Actual Speed Percent", "%", "int"),
    OduObject("ISCSPEED", "Compressor Actual Speed", "rpm", "int"),
    OduObject("ODFANRPM", "Outdoor Unit Fan Speed", "rpm", "int"),
    OduObject("JAG_MODE", "Blue Star Configuration", None, "text", diagnostic=True),
    OduObject("TEMP_OAT", "Outside Temp", "°F", "float", _TEMP_SENTINEL),
    OduObject("TEMP_OLT", "Liquid Line Temp", "°F", "float", _TEMP_SENTINEL),
    OduObject("TEMP_CPT", "Compressor Temp", "°F", "float", _TEMP_SENTINEL),
    OduObject("TEMP_SST", "Saturated Suction Temp", "°F", "float", _TEMP_SENTINEL),
    OduObject("TEMP_SLT", "Saturated Liquid Temp", "°F", "float", _TEMP_SENTINEL),
    OduObject("TEMP_OST", "Suction Line Temp", "°F", "float", _TEMP_SENTINEL),
    OduObject("PRESSUCG", "Gauge Suction Pressure", "psi", "float", _PRESS_SENTINEL),
    OduObject("PRES_SUC", "Suction Pressure", "psi", "float", _PRESS_SENTINEL),
    OduObject("TEMPCOIL", "Coil Temp", "°F", "int", _TEMP_SENTINEL),
    OduObject("PRESLIQG", "Gauge Liquid Pressure", "psi", "float", _PRESS_SENTINEL),
    OduObject("PRES_LIQ", "Liquid Pressure", "psi", "float", _PRESS_SENTINEL),
    OduObject("TEMP_DIS", "Discharge Temp", "°F", "int", _TEMP_SENTINEL),
    # Deltas, not absolute temperatures. Deliberately NOT given a
    # temperature device class: HA would convert them with the absolute
    # formula, turning 5.5 ΔF into -14.7 °C instead of 3.1.
    OduObject("SUB_COOL", "Subcooling", "ΔF", "float"),
    OduObject("EXVSUPER", "EXV Superheat", "ΔF", "float"),
    OduObject("ISACINPV", "AC Input Voltage", "V", "float"),
    OduObject("ISACINPC", "AC Input Current", "A", "float"),
    OduObject("IS_COMPC", "Compressor Current", "A", "float"),
    # C_MAXCUR reads 240, deliberately not exposed
    OduObject("LOCKTIMR", "Hold Off Timer", "s", "int"),
    OduObject("U__INPUT", "Utility Input", None, "text", diagnostic=True),
    OduObject("ECONTROL", "EXV Commanded Position", "%", "int"),
    OduObject("MDPRTNUM", "Model Data Part Number", None, "text", diagnostic=True),
    OduObject("ALARMS", "Active Alarm Count", None, "int"),
    OduObject("SERIAL_N", "Micro Serial Number", None, "text", diagnostic=True),
    OduObject("SW_VERSN", "Software Version", None, "text", diagnostic=True),
)

#: Indoor-unit data relayed by the ODU. Reported as a block: either the indoor
#: unit communicates, or every one of these reads exactly zero.
INDOOR_KEYS: tuple[str, ...] = (
    "IDUEVPOS",
    "IDUEXVSH",
    "IDU_SUCT",
    "IDU__SST",
    "IDU_SUCP",
)

#: Furnace object candidates. Names follow the firmware-documented EcoNet
#: datapoint namespace (see esphome-econet discussion #746 and the Rheem
#: contractor app's Bluetooth System Status screen). Boards answer
#: "object not found" for anything they don't implement, so unimplemented
#: candidates simply report unavailable -- probing is read-only and safe.
FRN_OBJECTS: tuple[OduObject, ...] = (
    OduObject("HVACMODE", "Equipment Operating Status", None, "text"),
    # Composite status block: the contractor app appears to read CFM/RPM/
    # static/return-temp from this byte stream (same offsets esphome-econet
    # documents on the RS485 bus) because the individual objects return
    # UNSUPPORTED on legacy installs. Exposed raw while the BLE-side format
    # is confirmed; offset parsing lands once verified.
    OduObject("HWSTATUS", "Raw Status Block", None, "text", diagnostic=True, disabled_by_default=True),
    # Derived from the 136-byte BLE HWSTATUS composite block.
    # Exact offset shift vs RS485 esphome-econet layout: BLE[i] = RS485[i + 11].
    # Offsets confirmed on AC-FRN1-F1-01-19 furnace firmware.
    OduObject("HW_CFM", "Blower CFM", "cfm", "int", derived=True),
    OduObject("HW_RPM", "Blower RPM", "rpm", "int", derived=True),
    # BLE[4:6] (RS485 x[15:16]), raw / 5280 inH2O; 0xFFFF = unpopulated
    # (on AC-FRN1-F1-01-19 this slot is 0xFFFF and STATIC_P is the real sensor).
    OduObject("HW_STATP", "Static Pressure (Composite)", "inH2O", "float", diagnostic=True, derived=True),
    # BLE[39:41] (RS485 x[50:51]), signed int16 in tenths of °F.
    OduObject("HW_RTMP", "Return Air Temp (Composite)", "°F", "float", _TEMP_SENTINEL, derived=True),
    # Tail lifetime counters: BLE[99..127] (RS485 x[110..138]).
    OduObject("HW_LHCYC", "Low Heat Lifetime Cycles", None, "int", diagnostic=True, derived=True),
    OduObject("HW_HHCYC", "High Heat Lifetime Cycles", None, "int", diagnostic=True, derived=True),
    OduObject("HW_BLCYC", "Blower Lifetime Cycles", None, "int", diagnostic=True, derived=True),
    OduObject("HW_LHHRS", "Low Heat Lifetime Hours", "h", "int", diagnostic=True, derived=True),
    OduObject("HW_HHHRS", "High Heat Lifetime Hours", "h", "int", diagnostic=True, derived=True),
    OduObject("HW_BLHRS", "Blower Lifetime Hours", "h", "int", diagnostic=True, derived=True),
    OduObject("HW_PDAYS", "Powered Lifetime Days", "d", "int", diagnostic=True, derived=True),
    OduObject("F_ACTCFM", "Current CFM", "cfm", "int"),
    OduObject("F_CMDCFM", "Commanded CFM", "cfm", "int"),
    OduObject("F_ACTRPM", "Current Blower RPM", "rpm", "int"),
    OduObject("STATIC_P", "Static Pressure", "inH2O", "float"),
    OduObject("FURNRTMP", "Return Air Temp", "°F", "float", _TEMP_SENTINEL),
    OduObject("FURNSTMP", "Supply Air Temp", "°F", "float", _TEMP_SENTINEL),
    OduObject("FLAMEPRS", "Flame Active", None, "text"),
    OduObject("STRENGTH", "Strength of Flame", None, "text"),
    OduObject("INDSTATE", "Inducer State", None, "text"),
    OduObject("GASSTATE", "Gas Control State", None, "text", diagnostic=True),
    OduObject("BLWRWATT", "Blower Power", "W", "float"),
    OduObject("GAS_USED", "Lifetime Gas Used", "ft³", "float", diagnostic=True),
    OduObject("FURNHBTU", "High Heat BTU Output", "BTU/h", "int"),
    OduObject("FURNLBTU", "Low Heat BTU Output", "BTU/h", "int"),
    OduObject("HEATSETP", "Heat Setpoint", "°F", "float", _TEMP_SENTINEL),
    OduObject("FURNAFUE", "AFUE Rating", "%", "int", diagnostic=True),
    OduObject("MDPRTNUM", "Model Data Part Number", None, "text", diagnostic=True),
    OduObject("ALARMS", "Active Alarm Count", None, "int"),
    OduObject("SERIAL_N", "Micro Serial Number", None, "text", diagnostic=True),
    OduObject("SW_VERSN", "Software Version", None, "text", diagnostic=True),
)

#: Water-heater object candidates, seeded from the EcoNet datapoint namespace
#: documented by esphome-econet for heat pump / electric tank water heaters
#: (econet_heatpump_water_heater.yaml). EXPERIMENTAL: the EcoNet-MWH/HWH BLE
#: prefixes and board address come from nijave/econet-ble's app-decompile
#: notes and no water heater has been validated on hardware yet. Wrong guesses
#: prune themselves via the not-found oracle; the startup discovery report
#: tells owners exactly what their board serves.
WH_OBJECTS: tuple[OduObject, ...] = (
    OduObject("HVACMODE", "Equipment Operating Status", None, "text"),
    OduObject("WHTRMODE", "Mode", None, "text"),
    OduObject("HEATCTRL", "Heating Element State", None, "text"),
    OduObject("UPHTRTMP", "Upper Tank Temp", "°F", "float", _TEMP_SENTINEL),
    OduObject("LOHTRTMP", "Lower Tank Temp", "°F", "float", _TEMP_SENTINEL),
    OduObject("WHSETPNT", "Setpoint", "°F", "float", _TEMP_SENTINEL),
    OduObject("HOTWATER", "Hot Water", "%", "float"),
    OduObject("POWRWATT", "Power", "W", "float"),
    OduObject("COMP_RLY", "Compressor", None, "text"),
    OduObject("FAN_CTRL", "Fan Speed", None, "text"),
    OduObject("AMBIENTT", "Ambient Temperature", "°F", "float", _TEMP_SENTINEL),
    OduObject("EVAPTEMP", "Evaporator Temperature", "°F", "float", _TEMP_SENTINEL, diagnostic=True),
    OduObject("SUCTIONT", "Suction Temperature", "°F", "float", _TEMP_SENTINEL, diagnostic=True),
    OduObject("DISCTEMP", "Discharge Temperature", "°F", "float", _TEMP_SENTINEL, diagnostic=True),
    OduObject("EXACTUAL", "Expansion Valve Position", "%", "float", diagnostic=True),
    # Same object name as the ODU's EXV superheat -- identical kind/unit, so
    # the OBJECTS_BY_KEY collision is harmless.
    OduObject("EXVSUPER", "EXV Superheat", "ΔF", "float", diagnostic=True),
    OduObject("TOTALKWH", "Energy", "kWh", "float", diagnostic=True),
    OduObject("I_RMSVAL", "AC Current RMS", "A", "float"),
    OduObject("HRS_COMP", "Compressor Runtime", "h", "float", diagnostic=True),
    OduObject("HRSLOHTR", "Lower Element Runtime", "h", "float", diagnostic=True),
    OduObject("HRSUPHTR", "Upper Element Runtime", "h", "float", diagnostic=True),
    OduObject("HRSLOFAN", "Fan Low Speed Runtime", "h", "float", diagnostic=True),
    OduObject("HRSHIFAN", "Fan High Speed Runtime", "h", "float", diagnostic=True),
    OduObject("UNITTYPE", "Unit Type", None, "text", diagnostic=True),
    OduObject("PRODMODN", "Model Number", None, "text", diagnostic=True),
    OduObject("PRODSERN", "Serial Number", None, "text", diagnostic=True),
    OduObject("CTA_MODE", "CTA-2045 Mode", None, "text", diagnostic=True),
    OduObject("CTA_STAT", "CTA-2045 Status", None, "text", diagnostic=True),
    OduObject("ALARMS", "Active Alarm Count", None, "int"),
    OduObject("SERIAL_N", "Micro Serial Number", None, "text", diagnostic=True),
    OduObject("SW_VERSN", "Software Version", None, "text", diagnostic=True),
)

#: Object sets per equipment category. Air handlers and package units are
#: seeded with the furnace set: same board family, same namespace -- the
#: not-found pruning keeps wrong guesses harmless.
OBJECTS_BY_CATEGORY: dict[str, tuple[OduObject, ...]] = {
    "odu": ODU_OBJECTS,
    "furnace": FRN_OBJECTS,
    "air_handler": FRN_OBJECTS,
    "package_unit": FRN_OBJECTS,
    "water_heater": WH_OBJECTS,
}

#: Objects requested on every poll, in order.
READ_KEYS: tuple[str, ...] = tuple(o.key for o in ODU_OBJECTS)

OBJECTS_BY_KEY = {o.key: o for o in ODU_OBJECTS + FRN_OBJECTS + WH_OBJECTS}

#: Active faults: ALARM_01..ALARM_20, stop at the first blank.
ALARM_KEYS: tuple[str, ...] = tuple(f"ALARM_{i:02d}" for i in range(1, 21))
#: History: ALARMH01..ALARMH25, same stop rule.
ALARM_HISTORY_KEYS: tuple[str, ...] = tuple(f"ALARMH{i:02d}" for i in range(1, 26))
