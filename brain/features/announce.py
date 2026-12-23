"""Sarcastic announcements: water leak, laundry, doorbell, door left open,
low printer ink. Switch: input_boolean.glados_announcements.
The water alert is the one thing that ignores quiet hours."""

import asyncio
import logging

from .. import config as C
from .. import lines as L
from ..ha import st

log = logging.getLogger("announce")


def num(s):
    try:
        return float(st(s))
    except (TypeError, ValueError):
        return None


class Announcements:
    def __init__(self, ha, body, settings):
        self.ha, self.body, self.s = ha, body, settings
        self._door_task: asyncio.Task | None = None
        ha.listen(C.WATER, self.on_water)
        ha.listen(C.LAUNDRY, self.on_laundry)
        ha.listen(C.DOORBELL, self.on_doorbell)
        ha.listen(C.DOOR, self.on_door)
        ha.listen(C.INK, self.on_ink)

    def on(self) -> bool:
        return self.s.on("announcements")

    async def on_water(self, eid, old, new):
        if st(old) == "off" and st(new) == "on" and self.on():
            await self.body.say(L.pick(L.WATER))

    async def on_laundry(self, eid, old, new):
        if st(old) == "on" and st(new) == "off" and self.on() and self.body.may_chat():
            await self.body.say(L.pick(L.LAUNDRY_DONE))

    async def on_doorbell(self, eid, old, new):
        if st(old) == "off" and st(new) == "on" and self.on() and self.body.may_chat():
            await self.body.look(self.s.num("front_door_direction"))
            await self.body.say(L.pick(L.DOORBELL))

    async def on_door(self, eid, old, new):
        if st(new) == "on" and st(old) != "on":
            if self._door_task is None or self._door_task.done():
                self._door_task = asyncio.create_task(self._door_timer())
        elif st(new) == "off" and self._door_task:
            self._door_task.cancel()
            self._door_task = None

    async def _door_timer(self):
        minutes = int(self.s.num("door_left_open_after"))
        await asyncio.sleep(minutes * 60)
        if self.ha.is_on(C.DOOR) and self.on() and self.body.may_chat():
            await self.body.say(L.pick(L.DOOR_OPEN, minutes=minutes))

    async def on_ink(self, eid, old, new):
        a, b = num(old), num(new)
        if a is not None and b is not None and a > 10 >= b and self.on() and self.body.may_chat():
            await self.body.say(L.pick(L.INK_LOW))
