"""Reluctant timer: "Hey GLaDOS, set a timer for 10 minutes".

She counts it herself (one timer at a time), mirrors it on the
timer.glados_timer helper so it shows on a dashboard, gets increasingly
impatient along the way, and keeps nagging when it's done until you say
"stop" or the nags run out. "How much time is left" and "cancel the timer"
work too.
"""

import asyncio
import logging
import re

from .. import lines as L
from ..settings import entity

log = logging.getLogger("timer")

WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty".split())}
WORDS.update({"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90, "a": 1, "an": 1})
UNIT = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600}


def parse_duration(text: str) -> int | None:
    """Seconds in "5 minutes", "an hour and a half", "twenty five minutes"..."""
    t = text.lower().replace("-", " ")
    t = re.sub(r"half an hour", "30 minutes", t)
    t = re.sub(r"\b(\d+|an?|one) (and a )?half hours?", lambda m: f"{m.group(1)} hours 30 minutes", t)
    t = re.sub(r"\b(\d+|an?|one) hours? and a half", lambda m: f"{m.group(1)} hours 30 minutes", t)
    t = re.sub(r"\b(\d+|an?|one) (and a )?half minutes?", lambda m: f"{m.group(1)} minutes 30 seconds", t)
    t = re.sub(r"\b(\d+|an?|one) minutes? and a half", lambda m: f"{m.group(1)} minutes 30 seconds", t)
    total, found = 0, False
    for m in re.finditer(r"((?:\d+(?:\.\d+)?|[a-z]+)(?: [a-z]+)?) (seconds?|secs?|minutes?|mins?|hours?|hrs?)\b", t):
        words, unit = m.group(1).split(), m.group(2).rstrip("s")
        n = None
        if re.fullmatch(r"\d+(?:\.\d+)?", words[-1]):
            n = float(words[-1])
        elif len(words) == 2 and words[0] in WORDS and words[1] in WORDS and WORDS[words[0]] >= 20:
            n = WORDS[words[0]] + WORDS[words[1]]
        elif words[-1] in WORDS:
            n = WORDS[words[-1]]
        if n is None:
            continue
        total += n * UNIT[unit]
        found = True
    return int(total) if found and total > 0 else None


def spoken(sec: float) -> str:
    sec = int(round(sec))
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    p = lambda n, w: f"{n} {w}{'' if n == 1 else 's'}"  # noqa: E731
    parts = [p(h, "hour")] if h else []
    if m:
        parts.append(p(m, "minute"))
    if s and not h:
        parts.append(p(s, "second"))
    return " and ".join(parts) or "0 seconds"


class ReluctantTimer:
    def __init__(self, ha, body, settings):
        self.ha, self.body, self.s = ha, body, settings
        self.task: asyncio.Task | None = None
        self.ends = 0.0
        self.ringing = False

    def running(self) -> bool:
        return self.task is not None and not self.task.done()

    def left(self) -> float:
        return max(0.0, self.ends - asyncio.get_running_loop().time())

    async def start(self, sec: int):
        replaced = self.running() and not self.ringing
        await self.cancel(quiet=True)
        self.ends = asyncio.get_running_loop().time() + sec
        await self.ha.call("timer.start", {"duration": sec}, {"entity_id": entity("timer")}, quiet=True)
        self.task = asyncio.create_task(self._run(sec))
        line = L.TIMER_REPLACE if replaced else L.TIMER_START
        await self.body.say(L.pick(line, time=spoken(sec)))

    async def cancel(self, quiet=False):
        was_ringing = self.ringing
        if self.running():
            self.task.cancel()
            await self.ha.call("timer.cancel", {}, {"entity_id": entity("timer")}, quiet=True)
            if not quiet:
                await self.body.say(L.pick(L.TIMER_STOPPED if was_ringing else L.TIMER_CANCEL))
        elif not quiet:
            await self.body.say(L.pick(L.TIMER_NONE))
        self.ringing = False

    async def tell_left(self):
        if self.running() and not self.ringing:
            await self.body.say(L.pick(L.TIMER_LEFT, time=spoken(self.left())))
        else:
            await self.body.say(L.pick(L.TIMER_NONE))

    async def _until(self, remaining: float):
        wait = self.left() - remaining
        if wait > 0:
            await asyncio.sleep(wait)

    async def _run(self, sec: int):
        try:
            if sec >= 120:
                await self._until(sec / 2)
                if not self.body.quiet():
                    await self.body.say(L.pick(L.TIMER_HALF))
            if sec >= 180:
                await self._until(60)
                if not self.body.quiet():
                    await self.body.say(L.pick(L.TIMER_MINUTE))
            await self._until(0)
            self.ringing = True
            await self.body.say(L.pick(L.TIMER_END))
            for nag in L.TIMER_NAG:
                await asyncio.sleep(20)
                await self.body.say(nag)
        finally:
            self.ringing = False
