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

## Other

I made this because I've been having [consistent issues with my professionally-installed setup while in heating mode](https://www.reddit.com/r/hvacadvice/comments/1skuwpf/subcooling_of_53f_on_a_410a_unit/). If you're an HVAC person reading this, and feel like helping out, please send me a message :) Cheers
