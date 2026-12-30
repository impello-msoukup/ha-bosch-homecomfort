# Bosch Home Comfort (Open Web API) for Home Assistant

[Česky](README.cs.md)

Shows a Bosch heating system in Home Assistant. The integration uses the official [Bosch Open Web API](https://developer.bosch-homecomfortgroup.com/developer/k40/open-web-api/) and only reads values. It cannot change any setting of your heating.

This is a community project. It is not affiliated with or endorsed by Bosch.

## Supported systems

- **Gateways:** K 30 RF, and K 40 RF according to the Bosch documentation.
- **Tested with:** a Bosch 6000 AW air-to-water heat pump with a K 30 RF gateway, firmware 16.00.01.
- **Home Assistant:** 2026.11.0 or newer.

Other systems with these gateways should work too. The integration creates only the entities your system provides.

## Installation

### HACS

1. In HACS, open the menu and select **Custom repositories**.
2. Add `https://github.com/impello-msoukup/ha-bosch-homecomfort` as an **Integration**.
3. Download **Bosch Home Comfort (Open Web API)** and restart Home Assistant.

### Manual

1. Copy the folder `custom_components/bosch_homecomfort` to `custom_components` in your Home Assistant configuration folder.
2. Restart Home Assistant.

## Setup

1. Create an API key in the [Bosch developer portal](https://developer.bosch-homecomfortgroup.com/console/api-keys/). Sign in with the SingleKey ID you use in the mobile app. A **read-only** key is enough.
2. In Home Assistant, go to **Settings → Devices & services → Add integration** and search for **Bosch Home Comfort (Open Web API)**.
3. Enter the key.

Keys expire after 90 days unless you choose another period. Home Assistant then asks you for a new key. You can also replace it earlier with **Reconfigure** in the menu of the integration. Entities and their history are kept.

## Entities

| Device | Entities |
| --- | --- |
| Heat pump | Outdoor, supply and return temperature, supply target, heat demand, compressor status, output, power, starts and operating time, electric heater status and power, active faults |
| Heat pump, energy | Electricity used by the compressor (total, heating, hot water) and electric heater, heat produced (total, heating, hot water), performance factor |
| Heating circuit | Room target temperature, room temperature, mode, season |
| Hot water | Temperature, target temperature, mode, one-time charge |

- The room temperature is disabled if no room sensor was connected during setup.
- Eleven diagnostic sensors, mainly refrigerant temperatures, are disabled by default.
- The performance factor covers the whole time since the heat pump was commissioned.

For the Energy dashboard, add **Compressor energy** and **Electric heater energy** as individual devices.

## How often data is read

Bosch allows 1,000 requests per gateway and day, shared by all your API keys. The integration reads operating values every 5 minutes and counters at 25 and 55 minutes past every hour, about 625 requests a day. The second time is shortly before Home Assistant closes its hourly statistics, so they stay accurate. If reading the counters fails, it is repeated up to two times, one minute apart. If you enable many entities, it reads less often to stay within the limit.

## Known limitations

- There is no local access. Without the internet or the Bosch cloud the entities are unavailable.
- Compressor data covers the first heat source only. Cascades are not supported yet.

## Removal

Go to **Settings → Devices & services**, open the integration and select **Delete** in its menu. Then remove it in HACS, or delete the folder you copied, and restart Home Assistant. You can revoke the API key in the Bosch developer portal.

## Troubleshooting

Download the diagnostics from the menu of the integration and attach them to an [issue](https://github.com/impello-msoukup/ha-bosch-homecomfort/issues). They do not contain the API key or the gateway ID.

## Development

The tests need Python 3.14 and use recorded answers, so they do not need an API key.

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pip install --no-deps pytest-homeassistant-custom-component==0.13.375
.venv/bin/python tests/run.py
```

To add a language, copy `translations/en.json` to a file named after the language code and translate the texts.

## License

[MIT](LICENSE)
