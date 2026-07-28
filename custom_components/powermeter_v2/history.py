"""Cloud history sync + statistics import for Powermeter V2."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
import logging
from typing import Any

from homeassistant.components.recorder.models import StatisticData, StatisticMetaData
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import PowermeterApiClient, TimeSeriesPoint
from .const import (
    CONF_NODE_ID,
    DOMAIN,
    HISTORY_SYNC_INTERVAL_HOURS,
    SENSOR_CLOUD_ENERGY_DAILY,
    SENSOR_CLOUD_ENERGY_MONTHLY,
    SENSOR_POWER,
)

_LOGGER = logging.getLogger(__name__)

try:
    from homeassistant.components.recorder.models import StatisticMeanType
except ImportError:  # pragma: no cover - older HA
    StatisticMeanType = None  # type: ignore[misc, assignment]


@dataclass(slots=True)
class CloudHistoryData:
    """Latest cloud history snapshot for sensors."""

    energy_daily: float | None = None
    energy_monthly: float | None = None
    energy_yearly: float | None = None
    forecast_kwh: float | None = None
    forecast_previous_kwh: float | None = None
    forecast_delta_percent: float | None = None
    power_factor: float | None = None
    daily_series: list[TimeSeriesPoint] = field(default_factory=list)
    monthly_series: list[TimeSeriesPoint] = field(default_factory=list)
    last_sync: str | None = None


class PowermeterV2HistoryCoordinator(DataUpdateCoordinator[CloudHistoryData]):
    """Fetch cloud history, update sensors, import Recorder statistics."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        api: PowermeterApiClient,
    ) -> None:
        """Initialize."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_history",
            update_interval=timedelta(hours=HISTORY_SYNC_INTERVAL_HOURS),
        )
        self.entry = entry
        self.api = api

    async def _async_update_data(self) -> CloudHistoryData:
        node_id = int(self.entry.data[CONF_NODE_ID])
        try:
            power_series, daily, monthly, forecast, cos_fi = await _gather_history(
                self.api, node_id
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception("Powermeter V2 history API sync failed: %s", err)
            if self.data is not None:
                return self.data
            raise UpdateFailed(str(err)) from err

        data = _build_cloud_data(daily, monthly, forecast, cos_fi)
        _LOGGER.info(
            "Powermeter V2 history fetched (node=%s, power=%s, daily=%s, monthly=%s, "
            "forecast=%s, cos_fi=%s)",
            node_id,
            len(power_series),
            len(daily),
            len(monthly),
            forecast,
            cos_fi[-1].value if cos_fi else None,
        )

        # Never block sensor updates if statistics import fails (HA version APIs).
        try:
            await self._async_import_statistics(power_series, daily, monthly)
        except Exception:  # noqa: BLE001
            _LOGGER.exception(
                "Powermeter V2 statistics import failed; cloud sensors still updated"
            )

        return data

    async def _async_import_statistics(
        self,
        power_series: list[TimeSeriesPoint],
        daily: list[TimeSeriesPoint],
        monthly: list[TimeSeriesPoint],
    ) -> None:
        """Import power/energy statistics into Recorder."""
        registry = er.async_get(self.hass)
        power_entity = registry.async_get_entity_id(
            "sensor", DOMAIN, f"{self.entry.entry_id}_{SENSOR_POWER}"
        )
        daily_entity = registry.async_get_entity_id(
            "sensor", DOMAIN, f"{self.entry.entry_id}_cloud_{SENSOR_CLOUD_ENERGY_DAILY}"
        )
        monthly_entity = registry.async_get_entity_id(
            "sensor",
            DOMAIN,
            f"{self.entry.entry_id}_cloud_{SENSOR_CLOUD_ENERGY_MONTHLY}",
        )

        _LOGGER.debug(
            "History import targets power=%s daily=%s monthly=%s",
            power_entity,
            daily_entity,
            monthly_entity,
        )

        if power_entity and power_series:
            stats = _power_statistics(power_series)
            if stats:
                async_import_statistics(
                    self.hass,
                    _statistic_metadata(
                        statistic_id=power_entity,
                        name="Power",
                        unit_of_measurement=UnitOfPower.WATT,
                        unit_class="power",
                        has_sum=False,
                        has_mean=True,
                    ),
                    stats,
                )

        if daily_entity and daily:
            stats = _energy_period_statistics(daily, period="day")
            if stats:
                async_import_statistics(
                    self.hass,
                    _statistic_metadata(
                        statistic_id=daily_entity,
                        name="Cloud energy daily",
                        unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
                        unit_class="energy",
                        has_sum=True,
                        has_mean=False,
                    ),
                    stats,
                )

        if monthly_entity and monthly:
            stats = _energy_period_statistics(monthly, period="month")
            if stats:
                async_import_statistics(
                    self.hass,
                    _statistic_metadata(
                        statistic_id=monthly_entity,
                        name="Cloud energy monthly",
                        unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
                        unit_class="energy",
                        has_sum=True,
                        has_mean=False,
                    ),
                    stats,
                )


def _statistic_metadata(
    *,
    statistic_id: str,
    name: str,
    unit_of_measurement: str,
    unit_class: str | None,
    has_sum: bool,
    has_mean: bool,
) -> StatisticMetaData:
    """Build StatisticMetaData compatible with HA 2024–2025+."""
    meta: dict[str, Any] = {
        "has_sum": has_sum,
        "name": name,
        "source": "recorder",
        "statistic_id": statistic_id,
        "unit_of_measurement": unit_of_measurement,
    }
    # HA 2025.11+ requires unit_class and mean_type
    meta["unit_class"] = unit_class
    if StatisticMeanType is not None:
        meta["mean_type"] = (
            StatisticMeanType.ARITHMETIC if has_mean else StatisticMeanType.NONE
        )
    else:
        meta["has_mean"] = has_mean
    return meta  # type: ignore[return-value]


async def _gather_history(
    api: PowermeterApiClient,
    node_id: int,
) -> tuple[
    list[TimeSeriesPoint],
    list[TimeSeriesPoint],
    list[TimeSeriesPoint],
    dict[str, float | None],
    list[TimeSeriesPoint],
]:
    """Fetch history endpoints; keep going if one call fails."""
    power_series: list[TimeSeriesPoint] = []
    daily: list[TimeSeriesPoint] = []
    monthly: list[TimeSeriesPoint] = []
    forecast: dict[str, float | None] = {
        "kwh_forecast": None,
        "kwh_previous": None,
        "kwh_delta": None,
    }
    cos_fi: list[TimeSeriesPoint] = []

    try:
        power_series = await api.async_get_instant_power(node_id)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("instant-v2 failed: %s", err)

    try:
        daily = await api.async_get_daily_kwh(node_id)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("daily kwh history failed: %s", err)

    try:
        monthly = await api.async_get_monthly_kwh(node_id)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("monthly kwh history failed: %s", err)

    try:
        forecast = await api.async_get_forecast(node_id)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("forecast failed: %s", err)

    try:
        cos_fi = await api.async_get_cos_fi(node_id)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("cos_fi history failed: %s", err)

    if not any(
        [
            power_series,
            daily,
            monthly,
            forecast.get("kwh_forecast") is not None,
            cos_fi,
        ]
    ):
        raise UpdateFailed("All Powermeter V2 history API calls failed or returned empty")

    return power_series, daily, monthly, forecast, cos_fi


def _build_cloud_data(
    daily: list[TimeSeriesPoint],
    monthly: list[TimeSeriesPoint],
    forecast: dict[str, float | None],
    cos_fi: list[TimeSeriesPoint],
) -> CloudHistoryData:
    # Prefer today's bucket; fall back to the last non-zero sample.
    today = dt_util.now().strftime("%Y-%m-%d")
    energy_daily = None
    for point in daily:
        if point.timestamp.startswith(today):
            energy_daily = point.value
            break
    if energy_daily is None:
        for point in reversed(daily):
            if point.value is not None and point.value > 0:
                energy_daily = point.value
                break
    if energy_daily is None and daily:
        energy_daily = daily[-1].value
    # Current month: last non-zero monthly point, else sum of daily
    energy_monthly = None
    for point in reversed(monthly):
        if point.value and point.value > 0:
            energy_monthly = point.value
            break
    if energy_monthly is None and daily:
        energy_monthly = sum(p.value for p in daily)

    energy_yearly = sum(p.value for p in monthly if p.value and p.value > 0) or None

    return CloudHistoryData(
        energy_daily=energy_daily,
        energy_monthly=energy_monthly,
        energy_yearly=energy_yearly,
        forecast_kwh=forecast.get("kwh_forecast"),
        forecast_previous_kwh=forecast.get("kwh_previous"),
        forecast_delta_percent=forecast.get("kwh_delta"),
        power_factor=cos_fi[-1].value if cos_fi else None,
        daily_series=daily,
        monthly_series=monthly,
        last_sync=dt_util.utcnow().isoformat(),
    )


def _parse_timestamp(raw: str) -> datetime | None:
    """Parse API timestamps to UTC-aware datetime.

    Date-only values ("2026-07-01") are calendar days in the meter's timezone, so
    they are anchored to local midnight; full timestamps come as UTC.
    """
    text = raw.strip()
    if not text:
        return None
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        try:
            year, month, day = (int(x) for x in text.split("-"))
        except ValueError:
            return None
        local = datetime(year, month, day, tzinfo=dt_util.get_default_time_zone())
        return dt_util.as_utc(local)
    parsed = dt_util.parse_datetime(text)
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=dt_timezone.utc)
    return dt_util.as_utc(parsed)


def _power_statistics(series: list[TimeSeriesPoint]) -> list[StatisticData]:
    """Build hourly mean statistics for power (W).

    `async_import_statistics` writes to the long-term (hourly) table, so the
    5-minute samples are averaged into whole hours.
    """
    buckets: dict[datetime, list[float]] = {}
    for point in series:
        start = _parse_timestamp(point.timestamp)
        if start is None or point.value is None:
            continue
        hour = start.replace(minute=0, second=0, microsecond=0)
        buckets.setdefault(hour, []).append(float(point.value))

    stats: list[StatisticData] = []
    for hour in sorted(buckets):
        values = buckets[hour]
        stats.append(
            StatisticData(
                start=hour,
                mean=sum(values) / len(values),
                min=min(values),
                max=max(values),
            )
        )
    return stats


def _energy_period_statistics(
    series: list[TimeSeriesPoint],
    *,
    period: str,
) -> list[StatisticData]:
    """Build sum statistics for daily/monthly energy (kWh).

    Buckets are anchored to local midnight (day) or the 1st of the local month so
    HA groups them on the right calendar day. `sum` is cumulative from the first
    sample so the Energy dashboard and charts can diff periods.
    """
    totals: dict[datetime, float] = {}
    for point in series:
        start = _parse_timestamp(point.timestamp)
        if start is None or point.value is None:
            continue
        local = dt_util.as_local(start)
        local = local.replace(hour=0, minute=0, second=0, microsecond=0)
        if period == "month":
            local = local.replace(day=1)
        bucket = dt_util.as_utc(local)
        totals[bucket] = totals.get(bucket, 0.0) + float(point.value)

    stats: list[StatisticData] = []
    cumulative = 0.0
    for bucket in sorted(totals):
        cumulative += totals[bucket]
        stats.append(
            StatisticData(
                start=bucket,
                sum=cumulative,
                state=totals[bucket],
            )
        )
    return stats
