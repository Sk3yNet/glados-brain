"""Minimal Home Assistant websocket client.

Keeps a live copy of every entity's state, lets features subscribe to state
changes, and calls actions. Reconnects by itself.
"""

import asyncio
import itertools
import logging
from typing import Any, Awaitable, Callable

import aiohttp

log = logging.getLogger("ha")

Listener = Callable[[str, dict | None, dict | None], Awaitable[None] | None]


class HomeAssistant:
    def __init__(self, url: str, token: str):
        self.url = url
        self.token = token
        self.states: dict[str, dict] = {}
        self.connected = asyncio.Event()
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future] = {}
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._session: aiohttp.ClientSession | None = None
        self._listeners: list[tuple[Callable[[str], bool], Listener]] = []
        self._event_listeners: dict[str, list] = {}
        self._on_connect: list[Callable[[], Awaitable[None]]] = []

    # ---------- public API ----------
    def state(self, entity_id: str) -> str | None:
        s = self.states.get(entity_id)
        return s["state"] if s else None

    def attr(self, entity_id: str, key: str, default: Any = None) -> Any:
        s = self.states.get(entity_id)
        return (s.get("attributes") or {}).get(key, default) if s else default

    def num(self, entity_id: str, default: float | None = None) -> float | None:
        try:
            return float(self.state(entity_id))
        except (TypeError, ValueError):
            return default

    def is_on(self, entity_id: str) -> bool:
        return self.state(entity_id) == "on"

    def available(self, entity_id: str) -> bool:
        return self.state(entity_id) not in (None, "unavailable", "unknown")

    def listen(self, match: str | list[str] | Callable[[str], bool], cb: Listener) -> None:
        """cb(entity_id, old_state, new_state) on every state change."""
        if isinstance(match, str):
            ids = {match}
            fn = lambda e: e in ids  # noqa: E731
        elif isinstance(match, list):
            ids = set(match)
            fn = lambda e: e in ids  # noqa: E731
        else:
            fn = match
        self._listeners.append((fn, cb))

    def listen_event(self, event_type: str, cb) -> None:
        """cb(data) whenever Home Assistant fires event_type."""
        self._event_listeners.setdefault(event_type, []).append(cb)

    def on_connect(self, cb: Callable[[], Awaitable[None]]) -> None:
        self._on_connect.append(cb)

    async def command(self, msg: dict, timeout: float = 15) -> Any:
        if self._ws is None or self._ws.closed:
            raise ConnectionError("not connected to Home Assistant")
        mid = next(self._ids)
        fut = asyncio.get_running_loop().create_future()
        self._pending[mid] = fut
        await self._ws.send_json({"id": mid, **msg})
        try:
            return await asyncio.wait_for(fut, timeout)
        finally:
            self._pending.pop(mid, None)

    async def call(self, action: str, data: dict | None = None, target: dict | None = None,
                   quiet: bool = False) -> bool:
        domain, service = action.split(".", 1)
        msg = {"type": "call_service", "domain": domain, "service": service,
               "service_data": data or {}}
        if target:
            msg["target"] = target
        try:
            await self.command(msg)
            return True
        except Exception as e:  # unavailable entity, HA restarting...
            if not quiet:
                log.warning("%s failed: %s", action, e)
            return False

    async def set_state(self, entity_id: str, state: Any, attributes: dict | None = None) -> None:
        """Write a state through the REST API (for sensors the brain owns)."""
        if self._session is None:
            return
        try:
            async with self._session.post(
                f"{self.url}/api/states/{entity_id}",
                json={"state": str(state), "attributes": attributes or {}},
                headers={"Authorization": f"Bearer {self.token}"},
                timeout=aiohttp.ClientTimeout(total=10),
            ) as r:
                if r.status >= 300:
                    log.warning("set_state %s -> HTTP %s", entity_id, r.status)
        except Exception as e:
            log.debug("set_state %s failed: %s", entity_id, e)

    async def rest(self, method: str, path: str, body: dict | None = None) -> Any:
        """JSON REST call; None on any failure."""
        if self._session is None:
            return None
        try:
            async with self._session.request(
                method, f"{self.url}{path}", json=body,
                headers={"Authorization": f"Bearer {self.token}"},
                timeout=aiohttp.ClientTimeout(total=15),
            ) as r:
                if r.status >= 300:
                    log.debug("%s %s -> HTTP %s", method, path, r.status)
                    return None
                return await r.json(content_type=None)
        except Exception as e:
            log.debug("%s %s failed: %s", method, path, e)
            return None

    async def rest_bytes(self, path: str, limit: int = 8 * 1024 * 1024) -> bytes | None:
        """GET a file from HA (path, or a full URL on the same host)."""
        if self._session is None:
            return None
        url = path if path.startswith("http") else f"{self.url}{path}"
        try:
            async with self._session.get(url, headers={"Authorization": f"Bearer {self.token}"},
                                         timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status >= 300:
                    log.debug("GET %s -> HTTP %s", path, r.status)
                    return None
                if (r.content_length or 0) > limit:
                    return None
                data = bytearray()
                async for chunk in r.content.iter_chunked(64 * 1024):
                    data += chunk
                    if len(data) > limit:
                        return None
                return bytes(data)
        except Exception as e:
            log.debug("GET %s failed: %s", path, e)
            return None

    async def wait_for(self, cond: Callable[[], bool], timeout: float, poll: float = 0.25) -> bool:
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while loop.time() < end:
            if cond():
                return True
            await asyncio.sleep(poll)
        return cond()

    # ---------- connection ----------
    async def run(self) -> None:
        backoff = 2
        async with aiohttp.ClientSession() as session:
            self._session = session
            while True:
                try:
                    await self._connect_once(session)
                    backoff = 2
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    log.warning("Home Assistant connection lost: %s", e)
                self.connected.clear()
                for fut in self._pending.values():
                    if not fut.done():
                        fut.set_exception(ConnectionError("disconnected"))
                self._pending.clear()
                await asyncio.sleep(backoff)
                backoff = min(60, backoff * 2)

    async def _safe_event(self, cb, data):
        try:
            await cb(data)
        except Exception:
            log.exception("event handler failed")

    async def _connect_once(self, session: aiohttp.ClientSession) -> None:
        ws_url = self.url.replace("http", "ws", 1) + "/api/websocket"
        async with session.ws_connect(ws_url, heartbeat=30, max_msg_size=64 * 1024 * 1024) as ws:
            msg = await ws.receive_json()
            if msg.get("type") != "auth_required":
                raise ConnectionError(f"unexpected hello {msg}")
            await ws.send_json({"type": "auth", "access_token": self.token})
            msg = await ws.receive_json()
            if msg.get("type") != "auth_ok":
                raise PermissionError("Home Assistant rejected HA_TOKEN")
            self._ws = ws
            reader = asyncio.create_task(self._read(ws))
            try:
                await self.command({"type": "subscribe_events", "event_type": "state_changed"})
                for et in self._event_listeners:
                    await self.command({"type": "subscribe_events", "event_type": et})
                states = await self.command({"type": "get_states"}, timeout=60)
                self.states = {s["entity_id"]: s for s in states}
                log.info("Connected to Home Assistant (%d entities)", len(self.states))
                self.connected.set()
                for cb in self._on_connect:
                    try:
                        await cb()
                    except Exception:
                        log.exception("on_connect handler failed")
                await reader
            finally:
                reader.cancel()
                self._ws = None

    async def _read(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        async for raw in ws:
            if raw.type != aiohttp.WSMsgType.TEXT:
                if raw.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                    break
                continue
            data = raw.json()
            for msg in data if isinstance(data, list) else [data]:
                self._handle(msg)
        raise ConnectionError("websocket closed")

    def _handle(self, msg: dict) -> None:
        t = msg.get("type")
        if t == "result":
            fut = self._pending.get(msg.get("id"))
            if fut and not fut.done():
                if msg.get("success"):
                    fut.set_result(msg.get("result"))
                else:
                    fut.set_exception(RuntimeError(str(msg.get("error"))))
        elif t == "event":
            ev = msg.get("event", {})
            if ev.get("event_type") in self._event_listeners:
                for cb in self._event_listeners[ev["event_type"]]:
                    asyncio.create_task(self._safe_event(cb, ev.get("data") or {}))
                return
            if ev.get("event_type") != "state_changed":
                return
            d = ev.get("data", {})
            eid, old, new = d.get("entity_id"), d.get("old_state"), d.get("new_state")
            if new is None:
                self.states.pop(eid, None)
            else:
                self.states[eid] = new
            for match, cb in self._listeners:
                if match(eid):
                    try:
                        res = cb(eid, old, new)
                        if asyncio.iscoroutine(res):
                            asyncio.create_task(_guard(res, eid))
                    except Exception:
                        log.exception("listener for %s failed", eid)


async def _guard(coro, eid):
    try:
        await coro
    except Exception:
        log.exception("listener for %s failed", eid)


def st(s: dict | None) -> str | None:
    """State string of an event's old/new state."""
    return s.get("state") if s else None
