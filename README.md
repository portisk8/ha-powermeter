# Powermeter V2 for Home Assistant

Unofficial [Home Assistant](https://www.home-assistant.io/) custom integration for [PowerMate / Powermeter](https://powermate.powermeter.io) cloud meters: live WebSocket data plus history and forecast from the REST API.

| | |
|---|---|
| Domain | `powermeter_v2` |
| Version | **1.1.5** |
| Type | Cloud (WebSocket + REST API) |
| Languages | English · Español |

> Not affiliated with Powermeter. Use at your own risk.

---

## Features

- Sign in with your PowerMate account
- Live sensors: voltage, current, power, reactive power
- Cloud sensors: daily / monthly / yearly energy, monthly forecast, power factor
- Imports history into the Home Assistant **Recorder** (charts and Energy dashboard)
- Optional Lovelace dashboard and helpers (tariff, local kWh, costs)

---

## Requirements

1. Home Assistant 2024 or newer (Recorder enabled)
2. A PowerMate meter with active cloud access
3. (Optional, for the sample dashboard) [ApexCharts Card](https://github.com/RomRider/apexcharts-card) via HACS

---

## Installation

### Option A — Manual (recommended)

1. Download or clone this repository.
2. Copy the folder:
   ```text
   custom_components/powermeter_v2
   ```
   into your Home Assistant config:
   ```text
   /config/custom_components/powermeter_v2
   ```
3. Restart Home Assistant.
4. Go to **Settings → Devices & services → Add integration**.
5. Search for **Powermeter V2** and follow the setup flow.

### Option B — HACS (custom repository)

1. HACS → ⋮ → Custom repositories  
2. URL: `https://github.com/portisk8/ha-powermeter`  
3. Category: **Integration**  
4. Download **Powermeter V2**, then restart HA  
5. Add the integration as in steps 4–5 above  

---

## Configuration

1. Enter your PowerMate **username and password** (same as the web app).
2. Enter the meter **hardware key** shown on the device / in PowerMate.  
   Example format: `AABBCCDDEEFF` — **without** a `-0` suffix if present.

You will get a device with live sensors and cloud sensors.

The password is **not** stored in the config entry; it is only used to obtain an API token.

---

## Sensors

### Live (WebSocket)

Entity IDs depend on the **device name** and Home Assistant **language**.

Example if the device is named **Casa AP** and HA is in Spanish:

| Sensor | Example entity ID |
|--------|-------------------|
| Voltage | `sensor.casa_ap_voltaje` |
| Current | `sensor.casa_ap_corriente` |
| Power (W) | `sensor.casa_ap_potencia` |
| Reactive power | `sensor.casa_ap_potencia_reactiva` |

Find yours under **Settings → Devices & services → Powermeter V2 → entities**.

### Cloud (stable IDs)

These IDs do not change with language:

| Sensor | Entity ID |
|--------|-----------|
| Cloud energy today | `sensor.powermeter_v2_cloud_energy_daily` |
| Cloud energy this month | `sensor.powermeter_v2_cloud_energy_monthly` |
| Cloud energy this year | `sensor.powermeter_v2_cloud_energy_yearly` |
| Forecast energy | `sensor.powermeter_v2_forecast_kwh` |
| Previous month energy | `sensor.powermeter_v2_forecast_previous_kwh` |
| Forecast delta % | `sensor.powermeter_v2_forecast_delta_percent` |
| Power factor | `sensor.powermeter_v2_power_factor` |

---

## Automatic history sync

Shortly after startup, and every **6 hours**, the integration:

1. Calls the PowerMate cloud API  
2. Updates cloud sensors  
3. Writes statistics into the Recorder (~7 days of power, plus month/year energy)

### Force a sync

**Settings → Automations & scenes → Actions** (or Developer tools → Actions):

```yaml
action: powermeter_v2.sync_history
```

Optional field `entry_id` if you have more than one configured meter.

---

## Home Assistant Energy dashboard

Under **Settings → Dashboards → Energy** you can add grid consumption from:

- `sensor.powermeter_v2_cloud_energy_daily` or `…_monthly` (cloud data + imported statistics), or  
- the local Riemann / utility-meter sensors from the helpers package (below)

---

## Optional dashboard and costs

Files in [`dashboard/`](dashboard/):

| File | Purpose |
|------|---------|
| `helpers_v2.yaml` | Tariff helper, local energy integral, cost sensors |
| `powermeter_v2.yaml` | Lovelace view (gauges + ApexCharts) |

### Helpers

1. In `configuration.yaml`:
   ```yaml
   homeassistant:
     packages: !include_dir_named packages
   ```
2. Copy `dashboard/helpers_v2.yaml` to:
   ```text
   /config/packages/powermeter_v2_energy.yaml
   ```
3. Edit the file and replace `sensor.casa_ap_potencia` with **your** live power entity (W).
4. Restart Home Assistant.
5. Set your rate on `input_number.powermeter_v2_tarifa_kwh`.

> The local integral accumulates kWh **only while HA is online**.  
> Cloud history backfills earlier periods via the API.

### Dashboard

1. Install ApexCharts Card (HACS).
2. Create a new dashboard → paste the YAML from `dashboard/powermeter_v2.yaml`.
3. Replace `sensor.casa_ap_*` with your live entity IDs.  
   Cloud entities `sensor.powermeter_v2_*` already use fixed IDs.

---

## Repository layout

```text
ha-powermeter/
├── README.md
├── custom_components/
│   └── powermeter_v2/          ← integration
└── dashboard/
    ├── helpers_v2.yaml         ← package (tariff / costs)
    └── powermeter_v2.yaml      ← Lovelace
```

---

## Troubleshooting

| Symptom | What to try |
|---------|-------------|
| Live sensors show `—` / unavailable | Wait for the WebSocket; check logs for `powermeter_v2` |
| Cloud sensors empty | Run `powermeter_v2.sync_history`; verify login/token |
| “Entity not found” on the dashboard | Update `sensor.casa_ap_*` to your real live IDs |
| Charts missing past data | ApexCharts needs `statistics:`; force sync and wait a few minutes |
| Old “unavailable” entities | 1.1.5+ migrates IDs on startup; delete leftover orphans manually |

**Logs:** Settings → System → Logs → filter `powermeter_v2`.

---

## Privacy

- Credentials and API tokens stay in your Home Assistant storage only.
- Do not commit API captures that include `Authorization: Token …`.

---

## License / disclaimer

Community project. No warranty. PowerMate and Powermeter are trademarks of their respective owners.
