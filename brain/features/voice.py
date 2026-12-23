"""Voice triggers. The eye publishes what it heard (sensor ..._heard); when
it's one of these phrases the brain flips the eye's "Skip next reply" switch
so her normal Assist answer is dropped, then runs the routine itself."""

import logging
import re

from .. import config as C
from ..ha import st
from .timer import parse_duration

log = logging.getLogger("voice")

TEST = ["test chamber", "start a test", "begin a test", "begin testing", "run a test", "give me a test", "test me"]
STOP = ["stop the test", "abort the test", "end the test", "cancel the test"]
TIMER_CANCEL = ["cancel the timer", "stop the timer", "cancel timer", "cancel my timer", "delete the timer", "end the timer"]
TIMER_LEFT = ["time left", "time is left", "time remaining", "how long left", "how long is left", "how much longer", "how much time"]
ALARM_STOP = ["stop", "ok", "okay", "thanks", "thank you", "i know", "shut up", "got it", "enough", "quiet"]
SING = ["still alive", "sing a song", "sing something", "sing for me", "sing me a song"]


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", "", (text or "").lower().replace("'", ""))).strip()


def match(text: str, phrases: list[str]) -> bool:
    t = norm(text)
    return any(p in t for p in phrases)


class VoiceTriggers:
    def __init__(self, ha, body, settings, routines, timer):
        self.ha, self.body, self.s, self.routines, self.timer = ha, body, settings, routines, timer
        ha.listen(C.HEARD, self.on_heard)

    async def on_heard(self, eid, old, new):
        text = st(new)
        if text in (None, "", "unknown", "unavailable"):
            return
        t = norm(text)
        if self.timer.ringing and any(re.search(rf"\b{p}\b", t) for p in ALARM_STOP):
            await self.skip_reply()
            await self.timer.cancel()
        elif self.s.on("reluctant_timer") and "timer" in t and match(text, TIMER_CANCEL):
            await self.skip_reply()
            await self.timer.cancel()
        elif self.s.on("reluctant_timer") and "timer" in t and parse_duration(text):
            await self.skip_reply()
            await self.timer.start(parse_duration(text))
        elif self.s.on("reluctant_timer") and self.timer.running() and match(text, TIMER_LEFT):
            await self.skip_reply()
            await self.timer.tell_left()
        elif self.ha.is_on("input_boolean.glados_test_running") and match(text, STOP):
            await self.skip_reply()
            await self.routines.stop_test()
        elif self.s.on("test_chamber") and not self.routines.busy() and match(text, TEST):
            await self.skip_reply()
            await self.routines.start_test()
        elif self.s.on("sings_still_alive") and not self.routines.busy() and match(text, SING):
            await self.skip_reply()
            self.routines.sing()
        else:
            return
        log.info("Voice trigger: %r", text)

    async def skip_reply(self):
        await self.ha.call("switch.turn_on", target={"entity_id": C.SKIP_REPLY}, quiet=True)
