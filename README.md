# Thirdtrail Tides for Home Assistant

<img src="https://raw.githubusercontent.com/thirdtrail/ha-thirdtrail/main/images/logo.png" alt="Third Trail" width="320">

High and low tides for any coast in the world, including coasts with no tide station nearby. Pick a point on the map and you get sensors for the next high and low tide, their heights, and the height of the water now.

The predictions come from the [Thirdtrail](https://thirdtrail.life/docs/tides/) tide API. The free plan is enough.

> [!WARNING]
> For information only. Do not use these tides for navigation or for any decision where safety depends on them. They come from a computer model and leave out the effect of wind and air pressure. Use official tide tables instead. [Read the safety notice](https://thirdtrail.life/safety).

## Sensors

Each place you add has six sensors:

| Sensor | What it shows |
| --- | --- |
| Next high tide | Date and time |
| Next low tide | Date and time |
| Next high tide height | Metres or feet |
| Next low tide height | Metres or feet |
| Tide height | Predicted height now, updated every minute |
| Tide | `rising` or `falling` |

## Install

You need Home Assistant 2026.11 or later.

1. In Home Assistant, open **Settings > Marketplace**. On your first visit it asks you to accept the risks of community projects, which Home Assistant does not review. It may also ask you to connect a GitHub account.
2. Choose **Add from link** and paste `https://github.com/thirdtrail/ha-thirdtrail`.
3. Search for **Thirdtrail Tides**, open it and choose **Install**, then confirm.
4. Setup opens by itself. If you close it, start it again here:

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=thirdtrail)

## Set up

1. [Sign up](https://thirdtrail.life/accounts/signup/) at thirdtrail.life and open your [API keys page](https://thirdtrail.life/apis/keys/). Activate the free Tides plan there and create a key. If you already use another Thirdtrail API, activate Tides on the [plans page](https://thirdtrail.life/billing/plans/) first.
2. Paste the key into Home Assistant.
3. Move the pin onto the water, name the place and save.

To add another place, open the integration and choose **Add tide location**. All places share one key.

### Where to put the pin

Put it on open water close to your beach. How well the times match official tables depends on the kind of coast. We [compared ours with NOAA's](https://thirdtrail.life/blog/global-tide-model-against-noaa-tide-tables/) at 15 US stations for October 2026:

| Kind of place | Average difference in time |
| --- | --- |
| Open coast or wide harbour, tidal range of about a metre or more (8 stations) | 3 to 7 minutes |
| Tidal range under 40 cm (Honolulu, Key West, San Juan, Galveston) | 18 to 50 minutes |
| Head of a long inlet (Anchorage) | 20 minutes |
| Up a sound or behind a narrow entrance (Seattle, the Battery in New York) | 47 to 58 minutes |

Up an estuary, inside a sound or behind a narrow harbour entrance, use your local tide tables for the times.

### Height offset

Heights are measured from mean sea level, so low tides are often negative. Tide tables can start from a low-water level instead, as [NOAA's do](https://tidesandcurrents.noaa.gov/datum_options.html). To match yours, look up how far mean sea level is above the zero of that table and enter it as the height offset. The offset is always in metres, even if your sensors show feet (1 ft is 0.3048 m).

## Example: remind me before low tide

For a place named Beach:

```yaml
triggers:
  - trigger: time
    at:
      entity_id: sensor.beach_next_low_tide
      offset: "-01:00:00"
actions:
  - action: notify.notify
    data:
      message: >
        Low tide at {{ as_timestamp(states('sensor.beach_next_low_tide'))
        | timestamp_custom('%H:%M') }}
```

## When the connection drops

Home Assistant keeps up to two weeks of tides on its own disk, so the sensors carry on if your internet connection or our site is down.

Filling the two weeks takes 14 API calls per place, spread over several minutes. After that each place needs about two calls every other day. The free plan includes 100 calls a day.

## What is sent

The integration sends your API key and the coordinates of each pin to thirdtrail.life. Diagnostics you download for a bug report leave out both.

## Problems

Please [open an issue](https://github.com/thirdtrail/ha-thirdtrail/issues) and attach the diagnostics file from the integration's page. If the times look wrong, include the place and the tide table you compared with.

## Credits

FES2022 was produced by LEGOS, NOVELTIS and CLS, funded by CNES, and is distributed by AVISO. This integration is not made or endorsed by them or by Home Assistant.

The code is under the [MIT licence](LICENSE).
