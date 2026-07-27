"""Constants and the ODU object map for the EcoNet ODU integration."""

from __future__ import annotations

from dataclasses import dataclass

DOMAIN = "econet_odu"

CONF_ADDRESS = "address"
CONF_SCAN_INTERVAL_SECONDS = "scan_interval_seconds"

#: A full refresh is 20 round trips with no pipelining. 60 s is a sane floor.
DEFAULT_SCAN_INTERVAL = 60
MIN_SCAN_INTERVAL = 30

#: Advertised name prefix
NAME_PREFIX = "EcoNet-ODU"

#: Per-command timeout
COMMAND_TIMEOUT = 5.0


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

#: Objects requested on every poll, in order.
READ_KEYS: tuple[str, ...] = tuple(o.key for o in ODU_OBJECTS)

OBJECTS_BY_KEY = {o.key: o for o in ODU_OBJECTS}

#: Active faults: ALARM_01..ALARM_20, stop at the first blank.
ALARM_KEYS: tuple[str, ...] = tuple(f"ALARM_{i:02d}" for i in range(1, 21))
#: History: ALARMH01..ALARMH25, same stop rule.
ALARM_HISTORY_KEYS: tuple[str, ...] = tuple(f"ALARMH{i:02d}" for i in range(1, 26))
