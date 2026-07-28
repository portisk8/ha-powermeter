"""Powermeter V2 Home Assistant integration (cloud)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.typing import ConfigType

from .const import (
    DOMAIN,
    SENSOR_CLOUD_ENERGY_DAILY,
    SENSOR_CLOUD_ENERGY_MONTHLY,
    SENSOR_CLOUD_ENERGY_YEARLY,
    SENSOR_CURRENT,
    SENSOR_FORECAST_DELTA_PERCENT,
    SENSOR_FORECAST_KWH,
    SENSOR_FORECAST_PREVIOUS_KWH,
    SENSOR_POWER,
    SENSOR_POWER_FACTOR,
    SENSOR_REACTIVE_POWER,
    SENSOR_VOLTAGE,
    SERVICE_SYNC_HISTORY,
)
from .coordinator import PowermeterV2Coordinator
from .history import PowermeterV2HistoryCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]

_REALTIME_ENTITY_KEYS = (
    SENSOR_VOLTAGE,
    SENSOR_CURRENT,
    SENSOR_POWER,
    SENSOR_REACTIVE_POWER,
)

# Stable entity_ids used by the dashboard
_CLOUD_ENTITY_KEYS = (
    SENSOR_CLOUD_ENERGY_DAILY,
    SENSOR_CLOUD_ENERGY_MONTHLY,
    SENSOR_CLOUD_ENERGY_YEARLY,
    SENSOR_FORECAST_KWH,
    SENSOR_FORECAST_PREVIOUS_KWH,
    SENSOR_FORECAST_DELTA_PERCENT,
    SENSOR_POWER_FACTOR,
)

SERVICE_SYNC_SCHEMA = vol.Schema(
    {
        vol.Optional("entry_id"): cv.string,
    }
)


@dataclass(slots=True)
class PowermeterV2RuntimeData:
    """Runtime data."""

    coordinator: PowermeterV2Coordinator
    history_coordinator: PowermeterV2HistoryCoordinator


type PowermeterV2ConfigEntry = ConfigEntry[PowermeterV2RuntimeData]


def _async_register_services(hass: HomeAssistant) -> None:
    """Register domain services once."""
    if hass.services.has_service(DOMAIN, SERVICE_SYNC_HISTORY):
        return

    async def async_sync_history(call: ServiceCall) -> None:
        """Force cloud history sync for one or all entries."""
        entry_id = call.data.get("entry_id")
        entries = hass.config_entries.async_entries(DOMAIN)
        targets = [e for e in entries if entry_id is None or e.entry_id == entry_id]
        for entry in targets:
            runtime = getattr(entry, "runtime_data", None)
            if runtime is None:
                continue
            await runtime.history_coordinator.async_request_refresh()

    hass.services.async_register(
        DOMAIN,
        SERVICE_SYNC_HISTORY,
        async_sync_history,
        schema=SERVICE_SYNC_SCHEMA,
    )


def _async_normalize_cloud_entity_ids(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    """Force cloud sensors to sensor.powermeter_v2_<key> for the dashboard.

    Earlier releases used other unique_id/entity_id schemes, leaving unavailable
    duplicates behind. Those are purged so the wanted entity_id is free.
    """
    registry = er.async_get(hass)
    valid_unique_ids = {f"{entry.entry_id}_{key}" for key in _REALTIME_ENTITY_KEYS}
    valid_unique_ids |= {
        f"{entry.entry_id}_cloud_{key}" for key in _CLOUD_ENTITY_KEYS
    }

    for registry_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        if registry_entry.unique_id not in valid_unique_ids:
            _LOGGER.info(
                "Removing stale Powermeter V2 entity %s (unique_id=%s)",
                registry_entry.entity_id,
                registry_entry.unique_id,
            )
            registry.async_remove(registry_entry.entity_id)

    for key in _CLOUD_ENTITY_KEYS:
        desired = f"sensor.powermeter_v2_{key}"
        current_id = registry.async_get_entity_id(
            "sensor", DOMAIN, f"{entry.entry_id}_cloud_{key}"
        )
        if not current_id or current_id == desired:
            continue
        if (blocking := registry.async_get(desired)) is not None:
            _LOGGER.warning(
                "Cannot rename %s → %s, id taken by %s",
                current_id,
                desired,
                blocking.platform,
            )
            continue
        try:
            registry.async_update_entity(current_id, new_entity_id=desired)
            _LOGGER.info("Renamed %s → %s", current_id, desired)
        except ValueError as err:
            _LOGGER.warning("Could not rename %s → %s: %s", current_id, desired, err)


async def async_setup(hass: HomeAssistant, _config: ConfigType) -> bool:
    """Set up domain services."""
    _async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: PowermeterV2ConfigEntry) -> bool:
    """Set up from config entry."""
    _async_register_services(hass)

    coordinator = PowermeterV2Coordinator(hass, entry)
    history_coordinator = PowermeterV2HistoryCoordinator(
        hass, entry, coordinator.api
    )
    entry.runtime_data = PowermeterV2RuntimeData(
        coordinator=coordinator,
        history_coordinator=history_coordinator,
    )
    await coordinator.async_config_entry_first_refresh()

    # Migrate ids from older releases before the platform adds the entities
    _async_normalize_cloud_entity_ids(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def _async_bootstrap_history() -> None:
        # Let the entity registry settle so statistics target the final ids
        await asyncio.sleep(2)
        await history_coordinator.async_config_entry_first_refresh()

    hass.async_create_task(
        _async_bootstrap_history(),
        f"{DOMAIN}_history_bootstrap_{entry.entry_id}",
    )
    _LOGGER.info("Powermeter V2 set up for %s", entry.title)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PowermeterV2ConfigEntry) -> bool:
    """Unload entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        await entry.runtime_data.history_coordinator.async_shutdown()
        await entry.runtime_data.coordinator.async_shutdown()
    return unload_ok
