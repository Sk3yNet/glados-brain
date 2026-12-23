"""Test chamber and Still Alive: the two routines that take over her voice,
lights and head for a while.

Test chamber: switch input_boolean.glados_test_chamber enables it; turning
input_boolean.glados_test_running on starts a test and off aborts it (so
Assist can do it too); button input_button.glados_start_test.
Still Alive: switch input_boolean.glados_sings_still_alive; button
input_button.glados_sing_still_alive; the song file is in
input_text.glados_still_alive_media.
"""

import asyncio
import logging
import random

from .. import config as C
from .. import lines as L
from ..ha import st
from ..settings import entity

log = logging.getLogger("routines")


class Routines:
    def __init__(self, ha, body, settings):
        self.ha, self.body, self.s = ha, body, settings
        self.task: asyncio.Task | None = None
        ha.listen(entity("test_running"), self.on_test_switch)
        ha.listen(entity("start_test"), self.on_button)
        ha.listen(entity("sing_still_alive"), self.on_button)

    def busy(self) -> bool:
        return self.task is not None and not self.task.done()

    async def on_button(self, eid, old, new):
        # input_button state is the time it was last pressed.
        if old is None or st(new) in (None, "unavailable", "unknown") or st(old) == st(new):
            return
        if eid == entity("start_test"):
            await self.start_test()
        else:
            self.sing()

    async def on_test_switch(self, eid, old, new):
        if st(new) == "on" and st(old) != "on":
            if self.busy() and self.body.routine == "test":
                return
            if self.busy() or not self.s.on("test_chamber") or self.body.private():
                await self._test_switch(False)
                return
            self.task = asyncio.create_task(self._test())
        elif st(new) == "off" and st(old) == "on" and self.busy() and self.body.routine == "test":
            self.task.cancel()

    async def start_test(self):
        if not self.busy():
            await self.ha.call("input_boolean.turn_on", target={"entity_id": entity("test_running")})

    async def stop_test(self):
        await self.ha.call("input_boolean.turn_off", target={"entity_id": entity("test_running")})

    async def _test_switch(self, on: bool):
        await self.ha.call("input_boolean.turn_on" if on else "input_boolean.turn_off",
                           target={"entity_id": entity("test_running")}, quiet=True)

    def cancel(self):
        """Stop whatever routine is running (privacy mode)."""
        if self.busy():
            self.task.cancel()

    def sing(self):
        if not self.busy() and not self.body.private():
            self.task = asyncio.create_task(self._sing())

    # ---------- test chamber ----------
    async def _test(self):
        self.body.routine = "test"
        self.body.save_lights()
        blink = None
        finished = False
        try:
            secs = int(self.s.num("test_length"))
            t = f"{secs // 60} minute{'s' if secs != 60 else ''}" if secs % 60 == 0 else f"{secs} seconds"
            await self.body.lamp(100)
            blink = asyncio.create_task(self._blink())
            await self.body.say(L.pick(L.TEST_INTRO, task=random.choice(L.TEST_TASKS), time=t))
            await asyncio.sleep(secs / 2)
            asyncio.create_task(self.body.say(L.pick(L.TEST_HALF)))
            await asyncio.sleep(secs / 2)
            blink.cancel()
            await self.body.rope(True)
            await self.body.say(L.pick(L.TEST_PASS if random.random() < 0.6 else L.TEST_FAIL))
            finished = True
        except asyncio.CancelledError:
            if blink:
                blink.cancel()
            asyncio.create_task(self.body.say(L.pick(L.TEST_ABORT)))
        finally:
            await self.body.restore_lights()
            self.body.routine = None
            if finished:
                await self._test_switch(False)

    async def _blink(self):
        while True:
            await self.body.rope(False)
            await asyncio.sleep(1.5)
            await self.body.rope(True)
            await asyncio.sleep(1.5)

    # ---------- Still Alive ----------
    async def _sing(self):
        self.body.routine = "song"
        self.body.save_lights()
        try:
            await self.body.say(L.pick(L.SING_INTRO))
            await self.ha.call("media_player.play_media",
                               {"media_content_id": self.s.text("still_alive_media"), "media_content_type": "music"},
                               {"entity_id": C.SPEAKER})
            if not await self.ha.wait_for(self.body.speaker_busy, 15):
                await self.body.say(L.pick(L.SING_MISSING))
                return
            loop = asyncio.get_running_loop()
            end = loop.time() + 420
            side = 1
            while self.body.speaker_busy() and loop.time() < end:
                await asyncio.gather(
                    self.body.servo(C.PAN, 20 * side),
                    self.body.servo(C.NOD, 10 if side > 0 else -5),
                    self.body.lamp(100 if side > 0 else 35),
                    self.body.rope(side > 0),
                )
                side = -side
                await asyncio.sleep(1.3)
        finally:
            await asyncio.gather(self.body.servo(C.PAN, 0), self.body.servo(C.NOD, 0))
            await self.body.restore_lights()
            self.body.routine = None
