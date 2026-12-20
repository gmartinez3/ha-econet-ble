# EcoNet BLE HVAC — Home Assistant integration

<img width="2134" height="1671" alt="IDU" src="https://github.com/user-attachments/assets/2cb57616-4c92-4586-984d-27bb6c8c271b" />
<img width="2144" height="1565" alt="ODU" src="https://github.com/user-attachments/assets/21a9afec-fc9e-4fd9-ad49-214f76448287" />

Local, cloud-free Home Assistant telemetry for Rheem/Ruud **EcoNet** HVAC
equipment over Bluetooth LE — heat pumps **and** furnaces, air handlers, and
package units — via an [ESPHome bluetooth_proxy](https://esphome.io/components/bluetooth_proxy/).

No EcoNet Control Center required. No cloud account. No RS485 wiring.

## Why this exists

EcoNet equipment carries a BLE radio used by the Rheem contractor app. This
integration speaks the same protocol, so the data the technician sees —
refrigerant pressures, compressor speed, blower CFM/RPM, combustion state,
static pressure, alarms — lands in Home Assistant as ordinary sensors.

**It is especially valuable for legacy (non-communicating / 24V thermostat)
installations.** On those, the RS485 bus broadcasts almost nothing and even
direct datapoint reads are refused (esphome-econet
[discussion #746](https://github.com/esphome-econet/esphome-econet/discussions/746))
— but the BLE interface keeps serving telemetry, including the `HWSTATUS`
composite block the contractor app itself reads. If your system uses a Nest,
ecobee, Honeywell or any conventional thermostat, BLE is the *only* way to
monitor this equipment.

## Equipment support

## Supported equipment

| Equipment | Advertised name | Status |
|---|---|---|
| Heat pump / condensing unit | `EcoNet-ODU*` | ✅ Validated — full refrigerant telemetry, compressor/inverter detail, power, alarms |
| Gas furnace | `EcoNet-FRN*` | ✅ Validated — combustion state (flame/inducer/gas valve incl. staging), blower CFM/RPM/return air temp, lifetime counters, alarms |
| Ultra-low-NOx furnace | `EcoNet-ULN*` | 🔬 Experimental — same board family as FRN, untested |
| Air handler | `EcoNet-AHU*` | 🔬 Experimental — untested, object dictionary seeded |
| Package unit | `EcoNet-PKG*` | 🔬 Experimental — untested, object dictionary seeded |
| Heat pump / electric water heater | `EcoNet-MWH*`, `EcoNet-HWH*` | ❓ Unknown — matchers and object dictionary seeded from documented EcoNet water-heater datapoints; **no hardware validation yet**. If your water heater advertises, the discovery report will tell us what it serves — please open an issue with the log line |

Validated on: RD16-series heat pump + two R962V-class furnaces
(`AC-FRN1-F1-01-19` firmware), all legacy-wired. The discovery instrumentation
means unsupported objects fail gracefully and report exactly what your
firmware serves — see the log line `object discovery report` after startup.

### The legacy-install detail (furnaces)

On legacy installs the furnace refuses individual airflow objects
(`F_ACTCFM` etc.) with the `0x15` UNSUPPORTED sentinel — but serves the
136-byte `HWSTATUS` composite block, which is what the contractor app reads.
The BLE layout is the esphome-econet RS485 broadcast layout minus its 11-byte
header — every documented field maps exactly as `BLE[i] = RS485[i + 11]`:

| bytes (BLE) | meaning | confidence |
|---|---|---|
| 2–3 | blower CFM (u16 BE) | confirmed — live values match contractor-app readings |
| 4–5 | static pressure (raw/5280 inH₂O) | confirmed offset; `0xFFFF` unpopulated on AC-FRN1-F1-01-19 — use `STATIC_P` |
| 6–7 | blower RPM (u16 BE) | confirmed |
| 15 | heat stage (01 heating / 00 idle) | confirmed |
| 39–40 | return air temp (i16 BE, 0.1 °F) | confirmed — validated against zone thermostat |
| 99–127 | lifetime counters: low/high heat + blower cycles & hours (u24 BE), powered days (u16 BE) | confirmed — overnight increment deltas |

Byte 10 is **not** static pressure despite plausible-looking values while
running — it stays non-zero when the blower is idle. Full byte map:
[ODU_BLE_PROTOCOL.md](./ODU_BLE_PROTOCOL.md) §7.

## Requirements

1. An [ESPHome bluetooth_proxy](https://esphome.io/components/bluetooth_proxy/)
   within BLE range of the equipment, with bonding enabled:
   ```yaml
   bluetooth_proxy:
     active: true
   esp32_ble:
     auth_req_mode: bond
     io_capability: none
   ```
   (Derived from the upstream author's [proven config](./esphome-bt-proxy.yaml).)
2. The equipment visible in Home Assistant's Bluetooth advertisement monitor
   as `EcoNet-*`.

## Installation

1. Copy [`custom_components/econet_ble`](./custom_components/econet_ble) into
   your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.
3. Each `EcoNet-*` device appears under Settings → Devices & Services as a
   discovered integration — confirm each one. First poll bonds automatically.
4. Recommended scan interval: 120–300 s (integration options). A full refresh
   is many round trips over BLE.

> **Note:** BLE is one-connection-at-a-time. While the Rheem contractor app
> (or nRF Connect) is connected to a unit, polling pauses — it resumes
> automatically when the app disconnects.


## Entities

Everything the board serves is exposed as sensors — refrigerant circuit
detail on heat pumps (suction/liquid pressure, superheat, subcooling,
discharge temp, EXV position), compressor speed/current, fan RPM, power,
outdoor temperature, plus operating mode and a read-only climate entity for
area dashboards. Furnaces expose combustion state, blower CFM/RPM, static
pressure (experimental), identity and alarms. Active fault sensors carry the
board's own fault text as attributes.

## Protocol documentation

The wire protocol is documented in [ODU_BLE_PROTOCOL.md](./ODU_BLE_PROTOCOL.md)
— transport, framing, CRC, object model, equipment board addresses. Contributions
expanding the object map (especially air handler/package unit captures, further
HWSTATUS offset decoding, static-pressure scaling validation) are very welcome —
the discovery tooling described above is built in precisely so you can generate
that evidence from your own hardware.

## Origin and attribution

This project began as a fork of
[AlbinoDrought/vcreamy-ha-ble-econet-odu](https://github.com/AlbinoDrought/vcreamy-ha-ble-econet-odu),
which reverse-engineered the BLE protocol and built the ODU foundation —
including the protocol document that made the multi-equipment work possible.
Upstream pull requests were disabled at the time, so development continues
here as a standalone project. Original license CC0 — preserved. Full credit
to the original author for the hard part.

Independently, [nijave/econet-ble](https://github.com/nijave/econet-ble)
reverse-engineered the same protocol from the decompiled Rheem Contractor
Android app — their notes document the BlueZ SMP pairing sequence in detail,
and their board-address table contributed the water heater (`EcoNet-MWH`/`HWH`,
`80 00 20 80`) entries used here in experimental support. Two independent
methods converging on the same wire format is the best kind of validation.

Thanks also to the [esphome-econet](https://github.com/esphome-econet/esphome-econet)
community — their documented RS485 `HWSTATUS` layout made the BLE composite
decode a matter of recognizing a constant 11-byte shift, and their water
heater datapoint namespace seeds the experimental object dictionary.

## Safety

Read-only by design: the integration only ever *reads* diagnostic objects.
Nothing in the data path can command the equipment.

## License

CC0 1.0 Universal — see [LICENSE](./LICENSE).
