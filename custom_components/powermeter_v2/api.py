"""HTTP API client for Powermeter cloud."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import aiohttp

from .const import (
    API_AUTH,
    API_BASE,
    API_ENERGY_FORECAST,
    API_ENERGY_HISTORY,
    API_INSTANT_V2,
    API_SOCKET_TOKEN,
    API_TREE,
    FIELD_COS_FI,
    FIELD_KWH,
    FIELD_POWER,
    PERIOD_DAILY,
    PERIOD_MONTHLY,
    RANGE_LAST_7_DAYS,
    RANGE_THIS_MONTH,
    RANGE_THIS_YEAR,
    WS_ORIGIN,
)


class PowermeterApiError(Exception):
    """Base API error."""


class InvalidAuth(PowermeterApiError):
    """Invalid credentials or token."""


class CannotConnect(PowermeterApiError):
    """Network / connection failure."""


@dataclass(slots=True, frozen=True)
class TimeSeriesPoint:
    """One valor/timestamp sample."""

    value: float
    timestamp: str


class PowermeterApiClient:
    """Async client for api.powermeter.io."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        token: str | None = None,
    ) -> None:
        """Initialize."""
        self._session = session
        self.token = token

    def _headers(self, *, with_auth: bool = True) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": WS_ORIGIN,
            "Referer": f"{WS_ORIGIN}/",
        }
        if with_auth and self.token:
            headers["Authorization"] = f"Token {self.token}"
        return headers

    async def async_login(self, username: str, password: str) -> dict[str, Any]:
        """POST /auth/api-token/ → token, user_id, email."""
        url = f"{API_BASE}{API_AUTH}"
        try:
            async with self._session.post(
                url,
                json={"username": username, "password": password},
                headers=self._headers(with_auth=False),
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status in (401, 403):
                    raise InvalidAuth("Invalid username or password")
                if resp.status >= 400:
                    text = await resp.text()
                    raise CannotConnect(f"Login failed HTTP {resp.status}: {text[:200]}")
                data = await resp.json()
        except (TimeoutError, aiohttp.ClientError) as err:
            raise CannotConnect(str(err)) from err

        token = data.get("token")
        if not token:
            raise InvalidAuth("No token in login response")
        self.token = str(token)
        return {
            "token": self.token,
            "user_id": data.get("user_id"),
            "email": data.get("email") or username,
        }

    async def async_get_tree(self) -> list[dict[str, Any]]:
        """GET /hierarchy/nodes/tree/."""
        return await self._async_get_json(API_TREE)

    async def async_get_socket_jwt(self) -> str:
        """GET /socket/get-token/ → JWT for WebSocket."""
        data = await self._async_get_json(API_SOCKET_TOKEN)
        token = data.get("token")
        if not token:
            raise CannotConnect("No socket JWT in response")
        return str(token)

    async def async_get_instant_power(
        self,
        node_id: int,
        *,
        range_: str = RANGE_LAST_7_DAYS,
        granularity: int = 5,
    ) -> list[TimeSeriesPoint]:
        """GET instant-v2 power series (W)."""
        params = {
            "filter": str(node_id),
            "range": range_,
            "granularity": str(granularity),
            "fields": FIELD_POWER,
            "response_format": "v2",
        }
        payload = await self._async_get_json(API_INSTANT_V2, params=params, timeout=60)
        return extract_series(payload, "P")

    async def async_get_energy_history(
        self,
        node_id: int,
        *,
        range_: str,
        period: str,
        fields: str,
    ) -> list[TimeSeriesPoint]:
        """GET energy/history v2 series (kwh, cos_fi, …)."""
        params = {
            "filter": str(node_id),
            "range": range_,
            "period": period,
            "fields": fields,
            "response_format": "v2",
        }
        payload = await self._async_get_json(API_ENERGY_HISTORY, params=params, timeout=60)
        key = fields
        if fields == FIELD_COS_FI:
            key = "cos_fi"
        elif fields == FIELD_KWH:
            key = "kwh"
        return extract_series(payload, key)

    async def async_get_daily_kwh(self, node_id: int) -> list[TimeSeriesPoint]:
        """Daily kWh for current month."""
        return await self.async_get_energy_history(
            node_id,
            range_=RANGE_THIS_MONTH,
            period=PERIOD_DAILY,
            fields=FIELD_KWH,
        )

    async def async_get_monthly_kwh(self, node_id: int) -> list[TimeSeriesPoint]:
        """Monthly kWh for current year."""
        return await self.async_get_energy_history(
            node_id,
            range_=RANGE_THIS_YEAR,
            period=PERIOD_MONTHLY,
            fields=FIELD_KWH,
        )

    async def async_get_cos_fi(self, node_id: int) -> list[TimeSeriesPoint]:
        """Power factor series for current month."""
        return await self.async_get_energy_history(
            node_id,
            range_=RANGE_THIS_MONTH,
            period=PERIOD_MONTHLY,
            fields=FIELD_COS_FI,
        )

    async def async_get_forecast(self, node_id: int) -> dict[str, float | None]:
        """Monthly energy forecast."""
        params = {
            "filter": str(node_id),
            "fields": FIELD_KWH,
            "period": PERIOD_MONTHLY,
        }
        payload = await self._async_get_json(API_ENERGY_FORECAST, params=params, timeout=30)
        data = _first_data_block(payload) or {}
        return {
            "kwh_forecast": _as_float(data.get("kwh_forecast")),
            "kwh_previous": _as_float(data.get("kwh_previous")),
            "kwh_delta": _as_float(data.get("kwh_delta")),
        }

    async def _async_get_json(
        self,
        path: str,
        *,
        params: dict[str, str] | None = None,
        timeout: float = 20,
    ) -> Any:
        if not self.token:
            raise InvalidAuth("Not authenticated")
        url = f"{API_BASE}{path}"
        try:
            async with self._session.get(
                url,
                headers=self._headers(),
                params=params,
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                if resp.status in (401, 403):
                    raise InvalidAuth("API token rejected")
                if resp.status >= 400:
                    text = await resp.text()
                    raise CannotConnect(f"GET {path} HTTP {resp.status}: {text[:200]}")
                return await resp.json()
        except (TimeoutError, aiohttp.ClientError) as err:
            raise CannotConnect(str(err)) from err


def extract_series(payload: Any, key: str) -> list[TimeSeriesPoint]:
    """Parse data.<key>[] of {valor, timestamp} from API list response."""
    data = _first_data_block(payload)
    if not data:
        return []
    raw = data.get(key)
    if not isinstance(raw, list):
        return []
    points: list[TimeSeriesPoint] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        value = _as_float(item.get("valor"))
        ts = item.get("timestamp")
        if value is None or ts is None:
            continue
        points.append(TimeSeriesPoint(value=value, timestamp=str(ts)))
    return points


def _first_data_block(payload: Any) -> dict[str, Any] | None:
    if not isinstance(payload, list) or not payload:
        return None
    first = payload[0]
    if not isinstance(first, dict):
        return None
    data = first.get("data")
    return data if isinstance(data, dict) else None


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
