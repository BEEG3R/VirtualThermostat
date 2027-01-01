# VirtualThermostat
A HomeAssistant AppDaemon application used to simulate a multi-zone thermostat.

## When a sensor fails
A reading is ignored when it is missing, implausible, or when its device has been silent for too long. The zone
averages the sensors that are left. If none are left, it stays as it is for a grace period, then heats for part of
every hour until a sensor returns. Alerts use each entity's Home Assistant name, and go to `notify_target` and to Home Assistant's own notifications.

If a target or the heat mode becomes unavailable, the last good value is used. If there has been none since the app
started, the zone stays as it is for the grace period, then uses `fallback_target_temp` and Heat mode.

All of these settings are optional, and go under `virtual_thermostat` in `virtual_thermostat.yaml`:

| Setting | Default | Meaning |
| --- | --- | --- |
| `notify_target` | `notify.notify` | Where alerts go: a notify entity or a notify action |
| `alert_repeat_hours` | 12 | How often to repeat an alert while the problem lasts |
| `stale_after_hours` | 3 | How long a sensor's device can be silent before its reading is ignored |
| `grace_minutes` | 10 | How long a problem must last before timed heat starts or an alert is sent |
| `fallback_heat_minutes` | 20 | Minutes of heat in each cycle for a zone with no good readings |
| `fallback_cycle_minutes` | 60 | Length of that cycle |
| `fallback_target_temp` | 60 | Target to use when none has been read since the app started |
| `min_plausible_temp`, `max_plausible_temp` | 20, 110 | Readings outside this range (F) are ignored |

This can't help when Home Assistant, the Zigbee radio or a relay fails, because the app can't switch the heat then.

## Tests
`python3 -m unittest discover tests` (AppDaemon isn't needed)
