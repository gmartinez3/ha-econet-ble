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

| Equipment | Advertised name | Status |
|---|---|---|
| Heat pump / condensing unit | `EcoNet-ODU*` | ✅ Full object set — refrigerant pressures/temps, superheat/subcooling, compressor/inverter detail, power, alarms |
| Gas furnace | `EcoNet-FRN*` | ✅ Combustion state (flame/inducer/gas valve incl. staging), blower CFM/RPM (via composite decode), alarms, identity |
| Ultra-low-NOx furnace | `EcoNet-ULN*` | 🔬 Same board family as FRN — should work, untested |
| Air handler | `EcoNet-AHU*` | 🔬 Untested — object dictionary seeded, discovery oracle reports what your board serves |
| Package unit | `EcoNet-PKG*` | 🔬 Untested — same as above |

Validated on: RD16-series heat pump + two R962V-class furnaces
(`AC-FRN1-F1-01-19` firmware), all legacy-wired. The discovery instrumentation
means unsupported objects fail gracefully and report exactly what your
firmware serves — see the log line `object discovery report` after startup.

### The legacy-install detail (furnaces)

On legacy installs the furnace refuses individual airflow objects
(`F_ACTCFM` etc.) with the `0x15` UNSUPPORTED sentinel — but serves the 128-byte
`HWSTATUS` composite block, which is what the contractor app reads. This
integration decodes it by byte offsets confirmed through differential
running-vs-idle analysis:

| bytes | meaning | confidence |
|---|---|---|
| 2–3 | blower CFM (big-endian) | confirmed — cross-validated ratio vs contractor-app reference |
| 6–7 | blower RPM (big-endian) | confirmed — same |
| 10 | static pressure, centi-inWC | experimental — scaling not yet manometer-validated |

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

1. Copy [`custom_components/econet_odu`](./custom_components/econet_odu) into
   your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.
3. Each `EcoNet-*` device appears under Settings → Devices & Services as a
   discovered integration — confirm each one. First poll bonds automatically.
4. Recommended scan interval: 120–300 s (integration options). A full refresh
   is many round trips over BLE.

> **Note:** BLE is one-connection-at-a-time. While the Rheem contractor app
> (or nRF Connect) is connected to a unit, polling pauses — it resumes
> automatically when the app disconnects.

The integration domain remains `econet_odu` for continuity with the upstream
codebase this forked from; renaming is planned as a breaking-change release.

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

## Safety

Read-only by design: the integration only ever *reads* diagnostic objects.
Nothing in the data path can command the equipment.

## License

CC0 1.0 Universal — see [LICENSE](./LICENSE).
