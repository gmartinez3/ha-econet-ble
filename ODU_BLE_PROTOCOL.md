# Rheem/Ruud EcoNet BLE service protocol

Wire-level description of the BLE service exposed by EcoNet HVAC equipment
(outdoor units, air handlers, furnaces) for diagnostic access.

---

## 1. Transport

Plain **Nordic UART Service (NUS)** — no custom GATT profile, no encryption above the
link layer, no application-level auth.

| Role | UUID |
|---|---|
| Service (advertised) | `6e400001-b5a3-f393-e0a9-e50e24dcca9e` |
| TX — commands are written here | `6e400002-b5a3-f393-e0a9-e50e24dcca9e` |
| RX — responses arrive as notifications | `6e400003-b5a3-f393-e0a9-e50e24dcca9e` |
| CCCD | `00002902-0000-1000-8000-00805f9b34fb` |

**Do not hardcode those two roles.** Collect every characteristic whose UUID is in
`{…0002, …0003}` and assign roles by **GATT properties**, not by UUID:

```
if (props & 0x08) && ((props & 0x10) || (props & 0x20))   universal = c
if (props & 0x10) || (props & 0x20)                       notify    = c   // NOTIFY or INDICATE
if (props & 0x08)                                         write     = c
```

If a `universal` characteristic exists it is used for **both** write and notify. Some
firmware exposes a *single* characteristic doing both, and INDICATE may appear in place
of NOTIFY. A device is usable if it offers either a full notify+write pair or a universal
characteristic.

A second service UUID, `00000c56-0000-1000-8000-00805f9b34fb`, also appears in
advertisements and is useful as a scan filter, but only the NUS characteristics carry
protocol traffic.

### Device identification

Devices are classified purely by **advertised name prefix**:

| Prefix | Category | Board address (see §2) |
|---|---|---|
| `EcoNet-ODU` | **ODU / heat pump / condensing unit** | `80 00 04 00` |
| `EcoNet-AHU` | Air handler | `80 00 03 C0` |
| `EcoNet-FRN` | Gas furnace | `80 00 01 C0` |
| `EcoNet-ULN` | Ultra-low-NOx furnace | `80 00 01 C0` |
| `EcoNet-PKG` | Resi package unit | `80 00 01 C0` |
| — | BLE module itself | `80 00 03 00` |

### Link handling

* Request MTU **517** right after service discovery, then enable notifications.
* `writeType = 1` → **write without response** on `…0002`.
* **Strictly one command in flight.** The next command may only be written after the
  notification for the previous one arrives. There is no request ID in the protocol —
  responses are matched purely by ordering.
* Per-command timeout **5000 ms** works well in practice.
* A **500 ms** delay before each write (but not each read) matches observed client
  pacing.
* Responses are **not fragmented** at the application layer — one notification is one
  whole frame, which works because of the 517-byte MTU.

---

## 2. Frame format

All multi-byte scalars are big-endian; the trailing CRC is little-endian.

### Read request

```
off  len  value
 0    4   destination board address   (ODU: 80 00 04 00)
 4    1   00
 5    4   source address              (always 80 00 03 00 = the BLE module)
 9    1   00
10    1   data length  = 10 * n_objects + 2
11    1   00
12    1   00
13    1   1E            <- read/"get" opcode
14    1   class         : 01 = single object, 02 = multiple objects
15    1   property      : 00 = ALL (full descriptor), 01 = SHORT (value only)
16   10n  per object:  00 00 <8-byte ASCII object name>
 ..   2   CRC-16 lo, CRC-16 hi
```

### Write request

```
off  len  value
 0    4   destination board address
 4    1   00
 5    4   80 00 03 00
 9    1   00
10    1   offset/length byte:  0x12 for numeric,
                               len(bytes)+14 for a byte-stream value,
                               len(str)+15 for a string value
11    1   00
12    1   00
13    1   1F            <- write/"set" opcode
14    1   01
15    1   01
16    1   value type    : 00 = IEEE-754 float, 01 = string, 04 = byte stream
17    1   07
18    2   00 00
20    8   8-byte ASCII object name
28    n   value (float = 4-byte big-endian IEEE-754; string = UTF-8 + NUL)
 ..   2   CRC-16 lo, CRC-16 hi
```

Write ack: success iff `response[13] == 0x06`.

### CRC

Standard **CRC-16/ARC**: poly `0x8005` reflected (`0xA001`), init `0x0000`, no final XOR.
Appended low byte first.

```python
def crc16(data: bytes) -> bytes:
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return bytes([crc & 0xFF, crc >> 8])
```

---

## 3. Responses

The response reuses the same 14-byte header shape; the payload starts at **offset 14**.

**Data type byte:**

| Value | Meaning |
|---|---|
| `0x80` | IEEE-754 float (4 bytes) |
| `0x81` | TEXT (UTF-8, NUL-terminated) |
| `0x82` | ENUMERATED_TEXT (2-byte enum ordinal, then UTF-8 text) |
| `0x83` | ENUMERATED_NUMBER |
| `0x84` | BYTE_STREAM |
| `0x01` | error: object not found |
| `0x02` | error: object cannot be written |
| `0x04` | error: data type conflict |

### Single object, `property = SHORT` (class 01)

```
[14]      data type
[17:21]   range start (min), IEEE-754   <- the board tells you the valid range
[21:25]   range end   (max), IEEE-754
[25:29]   value, if IEEE
[25:hdr]  value, if TEXT / BYTE_STREAM      where hdr = response[10] + 13
[27:hdr]  value, if ENUMERATED_TEXT         where hdr = response[10] + 14
```

### Multiple objects, `property = SHORT` (class 02)

The payload from offset 14 is a sequence of **length-prefixed records**, terminated
3 bytes before the end of the frame (i.e. before the CRC):

```
i = 14
while i <= len(frame) - 3:
    n = frame[i]
    record = frame[i+1 : i+1+n]
    i += n + 1
```

Within a record:

```
record[0]      data type
record[3:7]    value, if IEEE
record[3:-1]   value, if TEXT / BYTE_STREAM
record[5:]     value, if ENUMERATED_TEXT
```

Note: multi records carry **no min/max range** — that's the difference from the single form.

Records are matched to the requested objects **positionally**, in request order.

### Single object, `property = ALL` (class 01)

A much longer descriptor: type at `[14]`, min at `[56:60]`, max at `[60:64]`, value at
`[64:68]`. Useful if you want to dump names/units/ranges for objects, but not needed for
polling.

---

## 4. Object dictionary

Objects are addressed by **8-character ASCII names**, space-free, right-padded with NULs
if shorter. Around 215 object names exist across all equipment categories; the
ODU-relevant ones are listed in §5 and §6.

Special case: the pseudo-object `BLE_SW_V` is a client-side alias — the destination
address is swapped to `80 00 03 00` (the BLE module) and the object name sent on the wire
becomes `SW_VERSN`.

---

## 5. ODU "System Status" object set

**Request:** the 39 objects below, to board `80 00 04 00`, `property = SHORT`.
Reference clients chunk these **2 objects per command**, so one refresh = 20
request/response round trips. Single-object reads work identically and are simpler to
parse — just use class `01`.

| # | Object | Label | Type / unit |
|---|---|---|---|
| 1 | `IDUEVPOS` | Indoor EXV Position | % |
| 2 | `IDUEXVSH` | Indoor EXV Superheat | °F |
| 3 | `IDU_SUCT` | Indoor Suction Line Temp | °F |
| 4 | `IDU__SST` | Indoor Saturated Suction Temp | °F |
| 5 | `IDU_SUCP` | Indoor Suction Pressure | PSIA |
| 6 | `HVACMODE` | Equipment Operating Status | text |
| 7 | `VSHP_CMD` | Operating Mode | text |
| 8 | `INVSPEED` | Compressor Desired Speed | RPM |
| 9 | `PRCNTCAP` | Compressor Actual Speed | % |
| 10 | `ISCSPEED` | Compressor Actual Speed | RPM |
| 11 | `ODFANRPM` | Outdoor Unit Fan RPM | RPM |
| 12 | `JAG_MODE` | Blue Star Configuration | text |
| 13 | `TEMP_OAT` | **Outside Temp** | °F |
| 14 | `TEMP_OLT` | Liquid Line Temp | °F |
| 15 | `TEMP_CPT` | Compressor Temp | °F |
| 16 | `TEMP_SST` | Saturated Suction Temp | °F |
| 17 | `TEMP_SLT` | Saturated Liquid Temp | °F |
| 18 | `TEMP_OST` | Suction Line Temp | °F |
| 19 | `PRESSUCG` | Gauge Suction Pressure | PSIG |
| 20 | `PRES_SUC` | Suction Pressure | PSIA |
| 21 | `TEMPCOIL` | Coil Temp | °F (int) |
| 22 | `PRESLIQG` | Gauge Liquid Pressure | PSIG |
| 23 | `PRES_LIQ` | Liquid Pressure | PSIA |
| 24 | `TEMP_DIS` | Discharge Temp | °F (int) |
| 25 | `SUB_COOL` | Subcooling Calculation | ΔF |
| 26 | `EXVSUPER` | EXV Superheat | ΔF |
| 27 | `ISACINPV` | AC Input Voltage | V |
| 28 | `ISACINPC` | AC Input Current | A |
| 29 | `IS_COMPC` | Compressor Current | A |
| 30 | `C_MAXCUR` | Compressor Maximum Current | A (int) |
| 31 | `LOCKTIMR` | Hold Off Timer | s |
| 32 | `U__INPUT` | Utility Input | text |
| 33 | `ECONTROL` | EXV Commanded Position | % |
| 34 | `MDPRTNUM` | Model Data Part Number | text |
| 35 | `CPPRTNUM` | Comp. Motor Data Number | text |
| 36 | `FNPRTNUM` | Fan Motor Data Number | text |
| 37 | `ALARMS  ` | **Current Alarms Count** | int (name is `ALARMS` + 2 NUL bytes) |
| 38 | `SERIAL_N` | Micro Serial Number | text |
| 39 | `SW_VERSN` | Software Version Number | text |

Sentinel values meaning "no sensor present": temperature `-40.0`, pressure `0.0` and
`-14.7`. Render these as unavailable rather than as readings.

Gauge pressures (`PRESSUCG`, `PRESLIQG`) exist only on units with gauge transducers;
elsewhere they return an error data type and should be dropped silently.

### Related object sets, same mechanism

* **Charge mode / live compressor speed**
* **Runtime / energy counters** — `HRSLCOOL HRSHCOOL HRSDEFRR CYCLCOOL CYCHCOOL CYCLDEFR ODU__KWH DAYPOWER CYCPOWER`
* **Service report**

---

## 6. Faults / alarms

* `ALARMS\x00\x00` → **count** of currently active alarms (IEEE float, read as int).
* **Active alarms:** `ALARM_01` … `ALARM_20`.
* **History:** `ALARMH01` … `ALARMH25`.

Each returns the fault as **text straight from the board** — there is no fault-code
lookup table on the client side, so whatever the ODU sends is what gets displayed.

Read these **one object per command** (not multi) and **stop at the first blank string** —
that is the end-of-list marker.

Clearing (writes, so: use with care):

* `ALRESET\x00` — clear active alarms
* `ALHISCLR` — clear alarm history
