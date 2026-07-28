"""Cloud WebSocket client for Powermeter V2 realtime."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import json
import logging
from typing import Any
from urllib.parse import quote

import websockets
from websockets.exceptions import ConnectionClosed, WebSocketException

from .api import CannotConnect, InvalidAuth, PowermeterApiClient, PowermeterApiError
from .const import (
    WS_ACTIVATE_INTERVAL,
    WS_ORIGIN,
    WS_RECONNECT_MAX,
    WS_RECONNECT_MIN,
    WS_URL,
)

_LOGGER = logging.getLogger(__name__)

DataCallback = Callable[[dict[str, Any]], Awaitable[None] | None]


def _ws_connect(uri: str, **kwargs: Any) -> Any:
    import inspect

    params = inspect.signature(websockets.connect).parameters
    headers = {"Origin": WS_ORIGIN}
    if "additional_headers" in params:
        return websockets.connect(uri, additional_headers=headers, **kwargs)
    return websockets.connect(uri, extra_headers=headers, **kwargs)


class PowermeterV2SocketClient:
    """Maintain WSS connection with JWT + activate_realtime."""

    def __init__(
        self,
        api: PowermeterApiClient,
        llave: str,
        producto: str,
    ) -> None:
        """Initialize."""
        self._api = api
        self._llave = llave
        self._producto = producto
        self._ws: Any = None
        self._task: asyncio.Task[None] | None = None
        self._activate_task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()
        self._connected = asyncio.Event()
        self._data_callback: DataCallback | None = None

    def set_data_callback(self, callback: DataCallback) -> None:
        """Register measurement callback."""
        self._data_callback = callback

    @property
    def is_connected(self) -> bool:
        """Return connection state."""
        return self._ws is not None and self._connected.is_set()

    async def async_start(self) -> None:
        """Start background loop."""
        if self._task and not self._task.done():
            return
        self._stop.clear()
        self._task = asyncio.create_task(
            self._connection_loop(),
            name=f"powermeter_v2_ws_{self._llave}",
        )

    async def async_stop(self) -> None:
        """Stop client."""
        self._stop.set()
        self._connected.clear()
        if self._activate_task:
            self._activate_task.cancel()
            try:
                await self._activate_task
            except asyncio.CancelledError:
                pass
            self._activate_task = None
        if self._ws is not None:
            await self._ws.close()
            self._ws = None
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _connection_loop(self) -> None:
        delay = WS_RECONNECT_MIN
        while not self._stop.is_set():
            try:
                jwt = await self._api.async_get_socket_jwt()
                uri = f"{WS_URL}?token={quote(jwt, safe='')}"
                _LOGGER.info("Connecting Powermeter V2 socket for %s", self._llave)
                async with _ws_connect(
                    uri,
                    open_timeout=15,
                    ping_interval=20,
                    ping_timeout=20,
                ) as websocket:
                    self._ws = websocket
                    self._connected.set()
                    delay = WS_RECONNECT_MIN
                    await self._async_send_activate(websocket)
                    self._activate_task = asyncio.create_task(
                        self._activate_loop(websocket),
                        name=f"powermeter_v2_activate_{self._llave}",
                    )
                    try:
                        await self._receive_loop(websocket)
                    finally:
                        if self._activate_task:
                            self._activate_task.cancel()
                            try:
                                await self._activate_task
                            except asyncio.CancelledError:
                                pass
                            self._activate_task = None
            except asyncio.CancelledError:
                raise
            except (InvalidAuth, CannotConnect, PowermeterApiError) as err:
                _LOGGER.error(
                    "Powermeter V2 API/JWT error (%s): %s", self._llave, err
                )
            except (OSError, WebSocketException, TimeoutError, ConnectionError) as err:
                _LOGGER.error("Powermeter V2 WS error (%s): %s", self._llave, err)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Powermeter V2 unexpected WS failure")
            finally:
                self._connected.clear()
                self._ws = None

            if self._stop.is_set():
                break
            _LOGGER.warning(
                "Reconnecting Powermeter V2 WS in %.1fs (%s)", delay, self._llave
            )
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=delay)
            except TimeoutError:
                pass
            delay = min(delay * 2, WS_RECONNECT_MAX)

    async def _activate_loop(self, websocket: Any) -> None:
        """Re-send activate_realtime periodically (time=60)."""
        while not self._stop.is_set():
            await asyncio.sleep(WS_ACTIVATE_INTERVAL)
            if self._stop.is_set():
                break
            try:
                await self._async_send_activate(websocket)
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Activate resend failed: %s", err)
                return

    async def _async_send_activate(self, websocket: Any) -> None:
        payload = {
            "type": "REALTIME",
            "value": {
                "mac": self._llave,
                "time": int(WS_ACTIVATE_INTERVAL),
                "device_type": self._producto,
                "action": "activate_realtime",
            },
        }
        await websocket.send(json.dumps(payload))
        _LOGGER.debug("Sent activate_realtime for %s", self._llave)

    async def _receive_loop(self, websocket: Any) -> None:
        try:
            async for raw in websocket:
                if self._stop.is_set():
                    break
                await self._handle_message(raw)
        except ConnectionClosed as err:
            _LOGGER.warning(
                "Powermeter V2 WS closed (%s): %s %s",
                self._llave,
                err.code,
                err.reason,
            )

    async def _handle_message(self, raw: str | bytes) -> None:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            _LOGGER.error("Invalid JSON from Powermeter V2 WS: %s", raw[:200])
            return
        if not isinstance(data, dict):
            return

        # Ignore activate echoes
        value = data.get("value")
        if isinstance(value, dict) and value.get("action") == "activate_realtime":
            return
        if data.get("type") != "REALTIME":
            return
        if not isinstance(value, dict) or "f" not in value:
            return

        ident = data.get("identificator") or data.get("identifier")
        if ident and ident != self._llave:
            return

        if self._data_callback:
            result = self._data_callback(data)
            if asyncio.iscoroutine(result):
                await result
