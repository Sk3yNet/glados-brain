"""Moods and idle mutterings.

Moods (switch input_boolean.glados_moods, picker input_select.glados_mood):
Auto follows the clock, sleepy 5-11, smug 11-17, neutral 17-21, menacing
21-5. A mood sets how fast she moves (the base's Move Speed), the lamp's
brightness if it's already on, and which mutterings she picks.

Idle mutterings (switch input_boolean.glados_idle_mutterings): when she sees
a face and at least "Muttering gap" minutes have passed, a 1 in 3 chance
each minute of a suspicious glance and a remark. Quiet hours apply.
"""

import asyncio
import logging
import random
import time

from .. import config as C
from .. import lines as L
from ..ha import st
from ..settings import entity

log = logging.getLogger("moods")

MOODS = ["sleepy", "neutral", "smug", "menacing"]
SPEED = {"sleepy": 6, "neutral": 15, "smug": 12, "menacing": 25}
BRIGHTNESS = {"sleepy": 35, "neutral": 80, "smug": 100, "menacing": 20}


class Moods:
    def __init__(self, ha, body, settings):
        self.ha, self.body, self.s = ha, body, settings
        self.mood: str | None = None
        self.last_mutter = time.monotonic()
        ha.listen([entity("moods"), entity("mood")], self.on_setting)
        ha.listen(entity("mutter_now"), self.on_mutter_button)
        ha.on_connect(self.on_connect)

    def current(self) -> str:
        if not self.s.on("moods"):
            return "neutral"
        pick = (self.ha.state(entity("mood")) or "Auto").lower()
        if pick in MOODS:
            return pick
        h = self.body.now().hour
        return "sleepy" if 5 <= h < 11 else "smug" if 11 <= h < 17 else "neutral" if 17 <= h < 21 else "menacing"

    async def on_connect(self):
        await self.apply(touch_lamp=False, force=True)

    async def on_setting(self, eid, old, new):
        if old is None or self.mood is None:  # helper just created / not started
            return
        await self.apply(touch_lamp=True, force=False)

    async def apply(self, touch_lamp: bool, force: bool):
        m = self.current()
        if m == self.mood and not force:
            return
        self.mood = m
        log.info("Mood: %s", m)
        await self.body.servo(C.MOVE_SPEED, SPEED[m])
        if touch_lamp and self.s.on("moods") and self.ha.is_on(C.LAMP) and self.body.routine is None:
            await self.body.lamp(BRIGHTNESS[m])

    async def run(self):
        while True:
            await asyncio.sleep(60)
            if not self.ha.connected.is_set():
                continue
            await self.apply(touch_lamp=True, force=False)
            if (self.s.on("idle_mutterings") and self.body.may_chat() and self.ha.is_on(C.FACE)
                    and not self.body.eye_busy()
                    and time.monotonic() - self.last_mutter > self.s.num("muttering_gap") * 60
                    and random.random() < 1 / 3):
                await self.mutter()

    async def on_mutter_button(self, eid, old, new):
        if old is not None and st(old) != st(new) and st(new) not in (None, "unavailable", "unknown"):
            await self.mutter()

    async def mutter(self):
        self.last_mutter = time.monotonic()
        start = self.ha.num(C.PAN, 0.0)
        await self.body.look(start + random.choice([-25, 25]))
        await asyncio.sleep(0.7)
        await self.body.say(L.pick(L.MUTTER[self.mood or "neutral"]))
        await asyncio.sleep(1)
        await self.body.look(start)
