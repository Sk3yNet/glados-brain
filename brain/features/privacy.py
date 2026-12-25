"""Privacy mode: one switch that makes her deaf, mute and still.

While input_boolean.glados_privacy_mode is on:
- the eye's wake word is muted and follow-up listening is off, so she hears nothing
- her speaker is muted and anything playing is stopped
- the eye's camera is off, face tracking is off and she goes to her rest pose
- the brain says nothing, moves nothing and starts no routine

It holds through restarts: whenever the brain connects, or the eye or base
comes back online, or one of those switches gets turned back on, she is put
back into privacy. Turning it off restores what each switch was before.
"""

import asyncio
import json
import logging
import os

from .. import config as C
from .. import lines as L
from ..ha import st
from ..settings import entity

log = logging.getLogger("privacy")

SAVED = os.path.join(C.DATA_DIR, "privacy_saved.json")
# entity -> state it must have during privacy
WANT = {C.MUTE_WAKE: "on", C.FOLLOW_UP: "off", C.TRACKING: "off", C.CAMERA: "off"}
# what to put back if we never saw the real state (device was offline)
FALLBACK = {C.MUTE_WAKE: "off", C.FOLLOW_UP: "on", C.TRACKING: "on", C.CAMERA: "on", "speaker_muted": False}


class Privacy:
    def __init__(self, ha, body, settings, routines, timer):
        self.ha, self.body, self.s, self.routines, self.timer = ha, body, settings, routines, timer
        self.farewell = False  # her speaker may play while she says goodbye
        ha.listen(entity("privacy_mode"), self.on_switch)
        ha.listen([*WANT, C.SPEAKER], self.on_device)
        ha.on_connect(self.on_connect)

    def active(self) -> bool:
        return self.ha.state(entity("privacy_mode")) == "on"

    # ---------- events ----------
    async def on_connect(self):
        if self.active():
            log.info("Privacy mode is on: holding it")
            await self.enforce()

    async def on_switch(self, eid, old, new):
        if st(new) == "on" and st(old) != "on":
            await self.start()
        elif st(new) == "off" and st(old) == "on":
            await self.stop()

    async def on_device(self, eid, old, new):
        if not self.active():
            return
        if eid == C.SPEAKER:
            if self.farewell:
                return
            if self.ha.available(C.SPEAKER) and (
                    not self.ha.attr(C.SPEAKER, "is_volume_muted") or st(new) in ("playing", "buffering")):
                await self.hush()
            return
        if st(new) not in (None, "unavailable", "unknown") and st(new) != WANT[eid]:
            log.info("%s is %s during privacy mode: setting it back", eid, st(new))
            await self.set_switch(eid, WANT[eid])
        if st(old) in (None, "unavailable", "unknown") and eid == C.TRACKING and self.ha.state(C.REST_NOW) not in (None, "unavailable"):
            await self.ha.call("button.press", {}, {"entity_id": C.REST_NOW}, quiet=True)

    # ---------- on / off ----------
    async def start(self):
        log.info("Privacy mode on")
        if not os.path.exists(SAVED):
            saved = {}
            for eid in WANT:
                s = self.ha.state(eid)
                saved[eid] = s if s in ("on", "off") else FALLBACK[eid]
            m = self.ha.attr(C.SPEAKER, "is_volume_muted")
            saved["speaker_muted"] = bool(m) if m is not None else FALLBACK["speaker_muted"]
            with open(SAVED, "w") as f:
                json.dump(saved, f)
        self.routines.cancel()
        await self.timer.cancel(quiet=True)
        if self.s.on("dramatic_shutdown") and self.ha.available(C.SPEAKER):
            # Ears first, so nothing is heard after the switch flips; then the speech.
            for eid in (C.MUTE_WAKE, C.FOLLOW_UP, C.CAMERA):
                await self.set_switch(eid, WANT[eid])
            if self.ha.state(C.SPEAKER) in ("playing", "buffering", "paused"):
                await self.ha.call("media_player.media_stop", {}, {"entity_id": C.SPEAKER}, quiet=True)
            self.farewell = True
            try:
                await self.ha.call("media_player.volume_mute", {"is_volume_muted": False},
                                   {"entity_id": C.SPEAKER}, quiet=True)
                await asyncio.wait_for(self.body.say(L.pick(L.SHUTDOWN), force=True), 25)
            except asyncio.TimeoutError:
                pass
            finally:
                self.farewell = False
            if not self.active():  # turned off again while she was talking
                return
        await self.enforce()

    async def stop(self):
        log.info("Privacy mode off: restoring")
        saved = dict(FALLBACK)
        try:
            with open(SAVED) as f:
                saved.update(json.load(f))
        except (OSError, ValueError):
            pass
        for eid in WANT:
            await self.set_switch(eid, saved[eid])
        if not saved["speaker_muted"]:
            await self.ha.call("media_player.volume_mute", {"is_volume_muted": False},
                               {"entity_id": C.SPEAKER}, quiet=True)
        try:
            os.remove(SAVED)
        except OSError:
            pass
        if self.s.on("dramatic_shutdown"):
            await asyncio.sleep(1)
            await self.body.say(L.pick(L.WAKE_OFFENDED))

    async def enforce(self):
        for eid, want in WANT.items():
            if self.ha.state(eid) != want:
                await self.set_switch(eid, want)
        await self.hush()
        if self.ha.state(C.REST_NOW) not in (None, "unavailable"):
            await self.ha.call("button.press", {}, {"entity_id": C.REST_NOW}, quiet=True)

    async def hush(self):
        if not self.ha.available(C.SPEAKER):
            return
        if self.ha.state(C.SPEAKER) in ("playing", "buffering", "paused"):
            await self.ha.call("media_player.media_stop", {}, {"entity_id": C.SPEAKER}, quiet=True)
        if not self.ha.attr(C.SPEAKER, "is_volume_muted"):
            await self.ha.call("media_player.volume_mute", {"is_volume_muted": True},
                               {"entity_id": C.SPEAKER}, quiet=True)

    async def set_switch(self, eid, state):
        if self.ha.available(eid):
            await self.ha.call(f"switch.turn_{state}", {}, {"entity_id": eid}, quiet=True)
