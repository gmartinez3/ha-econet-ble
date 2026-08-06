# VCreamy HA BLE EcoNet ODU Integration

<p align="center">
    <img src="./.readme/ha.png" alt="VCreamy HA BLE EcoNet ODU Screenshot">
      <p align="center">The creamiest integration for looking at your BLE EcoNet ODU data from within HomeAssistant</p>
    <p align="center">
        <a href="https://github.com/AlbinoDrought/vcreamy-ha-ble-econet-odu/blob/master/LICENSE"><img alt="CC0-1.0 License" src="https://img.shields.io/github/license/AlbinoDrought/vcreamy-ha-ble-econet-odu"></a>
    </p>
</p>

**Warning**: this project is vibecoded (the "v" in "vcreamy").

If you have [an ESPHome bluetooth_proxy](https://esphome.io/components/bluetooth_proxy/) configured, this lets you show the stats of your BLE-compat EcoNet (Rheem/Ruud) ODU in Home Assistant.

[See the vibecoded wire protocol doc here](./ODU_BLE_PROTOCOL.md).

## Setup

You must already have this stuff working:

1. Ensure you have [an ESPHome bluetooth_proxy](https://esphome.io/components/bluetooth_proxy/) up and running in Home Assistant already.
    - I had to enable esp32_ble's auth_req_mode `bond` for mine to work. [See my exact ESPHome bluetooth_proxy config here](./esphome-bt-proxy.yaml).
2. Home Assistant has a page where you can list all visible Bluetooth devices. Make sure you can see a device starting with `EcoNet-ODU` in there.

Then:

1. Copy the [custom_components](./custom_components/) directory from this repository to your Home Assistant config dir, or otherwise install this as a custom component (I'm not a Home Assistant pro)
2. Restart Home Assistant if required
3. Enable the integration
4. Once your Bluetooth `EcoNet-ODU` device is found, a prompt should appear in Home Assistant's "Devices and Services" page asking if you want to add it.

## Entities

Everything the ODU reports is exposed as a sensor. On top of that there is one
read-only **climate** entity representing the heat pump itself.

The climate entity exists because Home Assistant's "Areas" (By area) dashboard
only renders a fixed list of domains — `climate`, `humidifier`, `water_heater`,
`fan`, `light`, `cover`, `media_player` and a few others. The `sensor` domain is
not among them, so the `Operating Mode` / `Equipment Operating Status` sensors
can never show up on an area page. The climate entity lands in the area's
Climate section and shows the mode at a glance:

- **HVAC mode** — `heat`, `cool` or `off`, read from `VSHP_CMD`, falling back to
  `HVACMODE`.
- **HVAC action** — `heating`, `cooling`, `defrosting`, `idle` or `off`.
  `idle` means a mode is commanded but the compressor is stopped (`ISCSPEED` and
  `PRCNTCAP` both zero). A defrost on either mode object wins over the commanded
  mode.
- **Preset** — the compressor stage, `Low` or `High`. This is what separates
  `LO COOL` from `HI COOL`; `HVACMode` has no concept of staging, so the stage
  is carried as a preset instead.

The BLE protocol here only implements reads, so the entity is read-only: it
advertises just the mode and preset the unit is currently in, leaving nothing to
switch to.

### Why there is no current temperature

Nothing the ODU reports is a room air temperature. Every reading other than
`TEMP_OAT` is refrigerant-side, and which coil a saturation temperature
describes flips with the reversing valve:

| Reading | In cooling | In heating |
|---|---|---|
| Saturated Suction (`TEMP_SST`) | indoor coil (evaporator) | outdoor coil (evaporator) |
| Saturated Liquid (`TEMP_SLT`) | outdoor coil (condenser) | indoor coil (condenser) |

A coil also has to sit well away from the air it exchanges with — that gap is
the driving force for the heat transfer — so a refrigerant temperature is never
room temperature. `TEMP_OAT` is the one true air measurement, but the ODU lives
in an outdoor area that already carries outside temp as its own temperature
badge, so repeating it on this tile adds nothing. It remains available as the
Outside Temp sensor.

### Seeing the action and stage on a dashboard

Home Assistant's tile card defaults to `state · current_temperature` for climate
entities (`DEFAULT_STATE_CONTENT_DOMAINS` in the frontend). With no current
temperature, undefined entries are dropped, so the auto-generated tile on an area
page reads just `Cool` — the mode, but not the action or the stage. Both are
always in the more-info dialog. To get them on the tile itself, place your own
card with an explicit `state_content`:

```yaml
type: tile
entity: climate.heat_pump
state_content:
  - hvac_action
  - preset_mode
# -> "Cooling · High"
```

### Mode strings

Confirmed values from the board are `OFF`, `LO COOL`, `HI COOL`, `LO HEAT` and
`HI HEAT`. The defrost wording has not been observed yet, so matching is done on
substrings (`COOL`, `HEAT`, `DEFROST`, `OFF`) rather than an exact table, and the
stage is read from a leading `LO`/`HI` token. An unrecognised value logs a
warning once and marks the entity unavailable — if you see one, please report it.

## Other

I made this because I've been having [consistent issues with my professionally-installed setup while in heating mode](https://www.reddit.com/r/hvacadvice/comments/1skuwpf/subcooling_of_53f_on_a_410a_unit/). If you're an HVAC person reading this, and feel like helping out, please send me a message :) Cheers
