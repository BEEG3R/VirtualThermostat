# Heating touchscreen

ESPHome firmware for one wall screen that shows all three zones and sets a separate target for each. It is written for the Waveshare ESP32-S3-Touch-LCD-4.3B.

The screen changes the same `input_number` targets as the phone. It does not switch the relays, so the VirtualThermostat app needs no change and the heat keeps running if the screen fails.

## Setup

1. In the ESPHome add-on, create a device named `heating-panel` and replace its configuration with the contents of `heating-panel.yaml.txt`. The file ends in `.txt` so that AppDaemon does not try to load it as an app if this repository sits in its apps folder.
2. Add these to the ESPHome secrets: `wifi_ssid`, `wifi_password`, `heating_panel_ota_password`, and `heating_panel_api_key` (a new key from the [ESPHome API page](https://esphome.io/components/api/)).
3. Connect the board by USB-C for the first install.
4. In Home Assistant, add the discovered ESPHome device. Then open its options and turn on **Allow the device to perform Home Assistant actions**. Without this, target changes are refused and the screen says so.
5. Check each zone's temperature and target against Home Assistant before mounting the screen.

## How it behaves

- Each tap moves a target by 1 degree. The change is sent one second after the last tap. The number is yellow until Home Assistant confirms it, and goes back to the old target if it is not confirmed within 5 seconds.
- Targets stay between 45 and 80 degrees, and inside the limits set in Home Assistant. Change this at the top of the file.
- "Heating" means the zone's relay is on.
- The temperature shown is the plain average of the zone's available sensors. It does not detect frozen sensors.
- After two minutes the screen shows small, dim numbers. The backlight stays on, because switching it can [crash this board](https://github.com/esphome/esphome/issues/18014).
- If Home Assistant is unreachable, the last readings stay up with a warning and the buttons do nothing.

## Power

Use USB-C, or 7 to 36 V **DC** on the board's power terminals. Do not connect 24 V AC from a doorbell or valve transformer.
