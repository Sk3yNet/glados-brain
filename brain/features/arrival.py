"""Arrival greeting: when someone's tracker comes home she greets them,
with how long they were gone, once she sees a face (or after a short wait,
turning toward the front door). Switch: input_boolean.glados_arrival_greeting."""

import asyncio
import json
import logging
import os
import time
from datetime import datetime

from .. import config as C
from .. import lines as L
from ..ha import st

log = logging.getLogger("arrival")

AWAY_STATES = (None, "unavailable", "unknown", "")


def ts(state: dict | None) -> float | None:
    try:
        return datetime.fromisoformat(state["last_changed"]).timestamp()
    except Exception:
        return None


def duration(sec: float) -> str:
    h, m = int(sec // 3600), int(sec % 3600 // 60)
    plural = lambda n, w: f"{n} {w}{'' if n == 1 else 's'}"  # noqa: E731
    if h >= 24:
        return f"{plural(h // 24, 'day')} and {plural(h % 24, 'hour')}"
    if h:
        return f"{plural(h, 'hour')} and {plural(m, 'minute')}"
    return plural(m, "minute")


class Arrival:
    def __init__(self, ha, body, settings):
        self.ha, self.body, self.s = ha, body, settings
        self.names = {eid: name for name, eid in C.PEOPLE}
        self.file = os.path.join(C.DATA_DIR, "left_home.json")
        self.left = self._load()
        self.pending: dict[str, float | None] = {}  # name -> seconds away
        self._wait: asyncio.Task | None = None
        ha.listen(list(self.names), self.on_tracker)
        ha.listen(C.FACE, self.on_face)

    def _load(self) -> dict:
        try:
            with open(self.file) as f:
                return json.load(f)
        except Exception:
            return {}

    def _save(self):
        try:
            os.makedirs(C.DATA_DIR, exist_ok=True)
            with open(self.file, "w") as f:
                json.dump(self.left, f)
        except Exception as e:
            log.debug("can't save %s: %s", self.file, e)

    async def on_tracker(self, eid, old, new):
        a, b = st(old), st(new)
        if a in AWAY_STATES or b in AWAY_STATES or a == b:
            return
        name = self.names[eid]
        if a == "home":
            self.left[name] = ts(new) or time.time()
            self._save()
            return
        if b != "home":
            return
        left = self.left.pop(name, None)
        self._save()
        away = (ts(new) or time.time()) - left if left else None
        if not self.s.on("arrival_greeting"):
            return
        if away is not None and away < self.s.num("arrival_minimum_away") * 60:
            return
        log.info("%s arrived after %s", name, duration(away) if away else "an unknown time")
        self.pending[name] = away
        if self._wait is None or self._wait.done():
            self._wait = asyncio.create_task(self._fallback())

    def recognising(self) -> bool:
        """Face recognition is running, so greet people when *they* are seen."""
        return self.ha.state(C.SEES) not in (None, "unavailable", "unknown", "off")

    async def on_face(self, eid, old, new):
        if st(new) == "on" and self.pending and not self.recognising():
            await self.greet(saw_face=True)

    def pending_name(self, name: str) -> str | None:
        return next((n for n in self.pending if n.lower() == (name or "").lower()), None)

    async def _fallback(self):
        await asyncio.sleep(self.s.num("arrival_greeting_wait") * 60)
        if self.pending:
            await self.greet(saw_face=False)

    async def greet(self, saw_face: bool, only: str | None = None):
        if only:
            who = {only: self.pending.pop(only)}
        else:
            who, self.pending = self.pending, {}
        if self._wait and self._wait is not asyncio.current_task() and not self.pending:
            self._wait.cancel()
        if not who or not self.s.on("arrival_greeting") or not self.body.may_chat():
            return
        names = list(who)
        known = [a for a in who.values() if a]
        if len(names) > 1:
            name = ", ".join(names[:-1]) + " and " + names[-1]
            line = L.pick(L.ARRIVE_TOGETHER, name=name, away=duration(max(known))) if known else f"{name}. Both of you. How wonderful."
        elif known:
            line = L.pick(L.ARRIVE, name=names[0], away=duration(known[0]))
        else:
            line = L.pick(L.ARRIVE_NO_TIME, name=names[0])
        if not saw_face:
            await self.body.look(self.s.num("front_door_direction"))
        await self.body.say(line)
