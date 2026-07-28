"""Constants for Powermeter V2 (cloud)."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "powermeter_v2"

CONF_USERNAME: Final = "username"
CONF_PASSWORD: Final = "password"
CONF_TOKEN: Final = "token"
CONF_USER_ID: Final = "user_id"
CONF_EMAIL: Final = "email"
CONF_METER_KEY: Final = "meter_key"
CONF_MEDIDOR_ID: Final = "medidor_id"
CONF_NODE_ID: Final = "node_id"
CONF_NOMBRE: Final = "nombre"
CONF_LLAVE: Final = "llave"
CONF_PRODUCTO: Final = "producto"
CONF_ES_TRIFASICO: Final = "es_trifasico"

API_BASE: Final = "https://api.powermeter.io"
API_AUTH: Final = "/auth/api-token/"
API_TREE: Final = "/hierarchy/nodes/tree/"
API_SOCKET_TOKEN: Final = "/socket/get-token/"
API_INSTANT_V2: Final = "/meters/electric/energy/instant-v2"
API_ENERGY_HISTORY: Final = "/meters/electric/energy/history"
API_ENERGY_FORECAST: Final = "/meters/electric/energy/forecast"

RANGE_LAST_7_DAYS: Final = "ULTIMOS_7_DIAS"
RANGE_THIS_MONTH: Final = "ESTE_MES"
RANGE_THIS_YEAR: Final = "ESTE_ANO"
PERIOD_DAILY: Final = "DAILY"
PERIOD_MONTHLY: Final = "MONTHLY"
FIELD_POWER: Final = "p"
FIELD_KWH: Final = "kwh"
FIELD_COS_FI: Final = "cos_fi"

WS_URL: Final = "wss://powermate-socket.powermeter.com.ar/ws"
WS_ORIGIN: Final = "https://powermate.powermeter.io"
WS_ACTIVATE_INTERVAL: Final = 60.0
WS_JWT_REFRESH_MARGIN: Final = 120.0
WS_RECONNECT_MIN: Final = 1.0
WS_RECONNECT_MAX: Final = 60.0
WS_FIRST_DATA_TIMEOUT: Final = 30.0

HISTORY_SYNC_INTERVAL_HOURS: Final = 6
SERVICE_SYNC_HISTORY: Final = "sync_history"

MANUFACTURER: Final = "Powermeter"
MODEL: Final = "PowerMate Cloud"

SENSOR_VOLTAGE: Final = "voltage"
SENSOR_CURRENT: Final = "current"
SENSOR_POWER: Final = "power"
SENSOR_REACTIVE_POWER: Final = "reactive_power"
SENSOR_CLOUD_ENERGY_DAILY: Final = "cloud_energy_daily"
SENSOR_CLOUD_ENERGY_MONTHLY: Final = "cloud_energy_monthly"
SENSOR_CLOUD_ENERGY_YEARLY: Final = "cloud_energy_yearly"
SENSOR_FORECAST_KWH: Final = "forecast_kwh"
SENSOR_FORECAST_PREVIOUS_KWH: Final = "forecast_previous_kwh"
SENSOR_FORECAST_DELTA_PERCENT: Final = "forecast_delta_percent"
SENSOR_POWER_FACTOR: Final = "power_factor"
