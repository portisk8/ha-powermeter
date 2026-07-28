"""DataUpdateCoordinator for Powermeter V2."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .api import PowermeterApiClient
from .const import (
    CONF_LLAVE,
    CONF_PRODUCTO,
    CONF_TOKEN,
    DOMAIN,
    WS_FIRST_DATA_TIMEOUT,
)
from .websocket_client import PowermeterV2SocketClient

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class PhaseReading:
    """One phase sample from f[]."""

    voltage: float | None = None
    current: float | None = None
    power: float | None = None
    reactive_power: float | None = None


@dataclass(slots=True)
class PowermeterV2Data:
    """Latest realtime snapshot."""

    identificator: str | None = None
    channel_id: int | None = None
    timestamp: str | None = None
    phases: list[PhaseReading] = field(default_factory=list)

    @property
    def primary(self) -> PhaseReading | None:
        """First phase (mono) or None."""
        return self.phases[0] if self.phases else None


class PowermeterV2Coordinator(DataUpdateCoordinator[PowermeterV2Data]):
    """Push coordinator fed by cloud WebSocket."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=None,
        )
        self.entry = entry
        session = async_get_clientsession(hass)
        self.api = PowermeterApiClient(session, token=entry.data[CONF_TOKEN])
        self.client = PowermeterV2SocketClient(
            api=self.api,
            llave=entry.data[CONF_LLAVE],
            producto=entry.data.get(CONF_PRODUCTO, "home"),
        )
        self._first_data = asyncio.Event()
        self.client.set_data_callback(self._async_on_message)

    async def _async_setup(self) -> None:
        await self.client.async_start()

    async def _async_update_data(self) -> PowermeterV2Data:
        if self.data is not None:
            return self.data
        try:
            await asyncio.wait_for(
                self._first_data.wait(),
                timeout=WS_FIRST_DATA_TIMEOUT,
            )
        except TimeoutError:
            _LOGGER.warning(
                "No Powermeter V2 realtime data yet; will update when WebSocket connects"
            )
            return PowermeterV2Data()
        if self.data is None:
            return PowermeterV2Data()
        return self.data

    async def async_shutdown(self) -> None:
        """Stop websocket."""
        await super().async_shutdown()
        await self.client.async_stop()

    async def _async_on_message(self, payload: dict[str, Any]) -> None:
        parsed = self._parse(payload)
        self.async_set_updated_data(parsed)
        if not self._first_data.is_set():
            self._first_data.set()

    def _parse(self, payload: dict[str, Any]) -> PowermeterV2Data:
        value = payload.get("value") or {}
        phases_raw = value.get("f") if isinstance(value, dict) else None
        phases: list[PhaseReading] = []
        if isinstance(phases_raw, list):
            for item in phases_raw:
                if not isinstance(item, dict):
                    continue
                phases.append(
                    PhaseReading(
                        voltage=_as_float(item.get("v")),
                        current=_as_float(item.get("i")),
                        power=_as_float(item.get("p")),
                        reactive_power=_as_float(item.get("q")),
                    )
                )
        channel_id = None
        timestamp = None
        if isinstance(value, dict):
            try:
                channel_id = int(value["id"]) if value.get("id") is not None else None
            except (TypeError, ValueError):
                channel_id = None
            timestamp = value.get("t")
            if timestamp is not None:
                timestamp = str(timestamp)

        return PowermeterV2Data(
            identificator=str(payload.get("identificator") or ""),
            channel_id=channel_id,
            timestamp=timestamp,
            phases=phases,
        )


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
