"""Climate entity for the EcoNet ODU.

The mode is already published as the HVACMODE/VSHP_CMD text sensors, but Home
Assistant's Areas dashboard renders a fixed set of domains -- climate,
humidifier, water_heater, fan, light, cover, media_player and friends -- and
`sensor` is not one of them. A sensor can only reach an area page as that
area's designated temperature or humidity badge. Mirroring the mode as a
climate entity is what puts it on the "By area" view.

The BLE protocol implements reads only (see protocol.OP_READ), so this entity
is read-only: `hvac_modes` advertises just the mode the unit is currently in,
which leaves the frontend nothing to switch to.
"""

from __future__ import annotations

import logging

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import OduCoordinator
from .entity import OduBaseEntity

_LOGGER = logging.getLogger(__name__)

#: Commanded mode first, equipment status second. Both are ENUMERATED_TEXT and
#: the board's exact wording is undocumented, hence the substring matching in
#: _classify() rather than a lookup table.
_MODE_KEYS = ("VSHP_CMD", "HVACMODE")

#: Confirmed from the board: "OFF", "LO COOL", "HI COOL", "LO HEAT", "HI HEAT".
#: The defrost wording has not been observed yet and is a guess.
_MODE_MARKERS = (
    ("DEFROST", "defrost"),
    ("DEFRST", "defrost"),
    ("COOL", "cool"),
    ("HEAT", "heat"),
    ("OFF", "off"),
    ("STANDBY", "off"),
    ("IDLE", "off"),
)

_HVAC_MODES = {"cool": HVACMode.COOL, "heat": HVACMode.HEAT, "off": HVACMode.OFF}

#: Compressor stage, as the leading token of "LO COOL" / "HI HEAT". Matched on
#: whole tokens so a stray "LO" inside another word cannot trigger it.
_STAGE_TOKENS = {"LO": "Low", "LOW": "Low", "HI": "High", "HIGH": "High"}

PRESET_LOW = "Low"
PRESET_HIGH = "High"

#: Warn once per unrecognised string instead of once per poll.
_unmapped: set[str] = set()


def _classify(text: str | None) -> str | None:
    """Reduce a board mode string to 'defrost', 'cool', 'heat' or 'off'."""
    if not isinstance(text, str) or not text.strip():
        return None
    upper = text.upper()
    for marker, kind in _MODE_MARKERS:
        if marker in upper:
            return kind
    if text not in _unmapped:
        _unmapped.add(text)
        _LOGGER.warning(
            "Unrecognised EcoNet ODU mode %r; reporting the heat pump as idle. "
            "Please report this value so it can be mapped.",
            text,
        )
    return None


def _stage(text: str | None) -> str | None:
    """Pull the compressor stage out of a mode string: 'LO COOL' -> 'Low'."""
    if not isinstance(text, str):
        return None
    for token in text.upper().split():
        if token in _STAGE_TOKENS:
            return _STAGE_TOKENS[token]
    return None


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: OduCoordinator = hass.data[DOMAIN][entry.entry_id]
    # The mirrored-mode climate entity only makes sense for the heat pump:
    # a furnace has no compressor mode vocabulary to mirror.
    if coordinator.category != "odu":
        return
    async_add_entities([OduClimate(coordinator, entry)])


class OduClimate(OduBaseEntity, ClimateEntity):
    """The heat pump's mode, in a domain the Areas dashboard will render."""

    # Takes the device's own name, so the area tile reads "Heat Pump" rather
    # than "Heat Pump Climate".
    _attr_name = None
    _attr_temperature_unit = UnitOfTemperature.FAHRENHEIT
    # PRESET_MODE only so the compressor stage ("LO COOL" vs "HI COOL") has
    # somewhere to live -- HVACMode has no concept of staging. Nothing is
    # writable; see hvac_modes/preset_modes.
    _attr_supported_features = ClimateEntityFeature.PRESET_MODE

    def __init__(self, coordinator: OduCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{coordinator.address}_climate"

    def _kind(self) -> str | None:
        """Best available classification across both mode objects."""
        for key in _MODE_KEYS:
            kind = _classify(self._value(key))
            if kind is not None:
                return kind
        return None

    def _defrosting(self) -> bool:
        return any(_classify(self._value(key)) == "defrost" for key in _MODE_KEYS)

    def _running(self) -> bool:
        """Compressor turning, by actual speed or actual capacity."""
        for key in ("ISCSPEED", "PRCNTCAP"):
            value = self._value(key)
            if isinstance(value, (int, float)) and value > 0:
                return True
        return False

    @property
    def hvac_mode(self) -> HVACMode | None:
        kind = self._kind()
        if kind is None:
            return None
        # A defrost is a reversed heating cycle, so the mode stays HEAT and the
        # defrost surfaces through hvac_action instead.
        return _HVAC_MODES[kind] if kind != "defrost" else HVACMode.HEAT

    @property
    def hvac_modes(self) -> list[HVACMode]:
        # Read-only: offering only the current mode means there is nothing
        # misleading to tap in the more-info dialog.
        mode = self.hvac_mode
        return [mode] if mode is not None else [HVACMode.OFF]

    @property
    def hvac_action(self) -> HVACAction | None:
        kind = self._kind()
        if kind is None:
            return None
        # Checked against both objects, not just the one _kind() settled on:
        # the commanded mode can still read "HI HEAT" while the equipment
        # status reports the defrost.
        if self._defrosting():
            return HVACAction.DEFROSTING
        if kind == "off":
            return HVACAction.OFF
        if not self._running():
            return HVACAction.IDLE
        return HVACAction.COOLING if kind == "cool" else HVACAction.HEATING

    @property
    def preset_mode(self) -> str | None:
        """Compressor stage: 'Low' for LO COOL/LO HEAT, 'High' for HI ...."""
        if self._kind() == "off":
            return None
        for key in _MODE_KEYS:
            stage = _stage(self._value(key))
            if stage is not None:
                return stage
        return None

    @property
    def preset_modes(self) -> list[str]:
        # Read-only, same reasoning as hvac_modes.
        preset = self.preset_mode
        return [preset] if preset is not None else []

    # Deliberately no current_temperature. Nothing the ODU reports is a room
    # air temperature: every other reading is refrigerant-side, and which coil
    # a saturation temp describes flips with the reversing valve. TEMP_OAT is
    # the only true air measurement, but the device lives in the outdoor area,
    # which already carries outside temp as its own temperature badge -- so
    # repeating it on this tile says nothing. The Outside Temp sensor is still
    # published separately.

    @property
    def available(self) -> bool:
        return super().available and self._kind() is not None
