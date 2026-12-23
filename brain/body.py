"""Her voice, head and lights, plus the shared rules for when she may speak."""

import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from . import config as C
from .ha import HomeAssistant
from .settings import Settings

log = logging.getLogger("body")

ACTIVE = ("playing", "buffering")


class Body:
    def __init__(self, ha: HomeAssistant, settings: Settings):
        self.ha = ha
        self.s = settings
        self.tz = ZoneInfo(C.TZ)
        self._speech = asyncio.Lock()
        # Name of the routine (test, song) that owns her right now, if any.
        self.routine: str | None = None
        self._saved: tuple[bool, int, bool] | None = None

    # ---------- rules ----------
    def private(self) -> bool:
        """Privacy mode: she does nothing at all on her own."""
        return self.s.on("privacy")

    def now(self) -> datetime:
        return datetime.now(self.tz)

    def quiet(self) -> bool:
        if not self.s.on("quiet_hours"):
            return False
        start, end, h = int(self.s.num("quiet_hours_start")), int(self.s.num("quiet_hours_end")), self.now().hour
        if start == end:
            return False
        return start <= h < end if start < end else (h >= start or h < end)

    def may_chat(self) -> bool:
        """Spontaneous remarks: not in quiet hours, not during a routine."""
        return not self.private() and not self.quiet() and self.routine is None and self.ha.available(C.SPEAKER)

    def eye_busy(self) -> bool:
        return self.ha.state(C.SATELLITE) not in (None, "idle", "unavailable", "unknown")

    def speaker_busy(self) -> bool:
        return self.ha.state(C.SPEAKER) in ACTIVE

    # ---------- speech ----------
    async def say(self, text: str) -> None:
        """Speak through the base speaker. Lines queue up and never overlap,
        and she waits for any conversation with the eye to finish first."""
        if self.private():
            log.info("Privacy mode, not saying: %s", text)
            return
        async with self._speech:
            if self.private():
                return
            log.info("Says: %s", text)
            await self.ha.wait_for(lambda: not self.eye_busy(), 30)
            await self.ha.wait_for(lambda: not self.speaker_busy(), 60)
            data = {"media_player_entity_id": C.SPEAKER, "message": text, "cache": True}
            if C.TTS_VOICE:
                data["options"] = {"voice": C.TTS_VOICE}
            if not await self.ha.call("tts.speak", data, {"entity_id": C.TTS_ENTITY}):
                return
            await self.ha.wait_for(self.speaker_busy, 8)
            await self.ha.wait_for(lambda: not self.speaker_busy(), 90)

    # ---------- movement ----------
    async def servo(self, entity_id: str, value: float) -> None:
        if self.private():
            return
        await self.ha.call("number.set_value", {"value": round(max(-100, min(100, value)))},
                           {"entity_id": entity_id}, quiet=True)

    async def look(self, pan: float) -> None:
        await self.servo(C.PAN, pan)

    # ---------- lights ----------
    async def lamp(self, pct: int) -> None:
        if self.private():
            return
        if pct > 0:
            await self.ha.call("light.turn_on", {"brightness_pct": pct, "transition": 0.3},
                               {"entity_id": C.LAMP}, quiet=True)
        else:
            await self.ha.call("light.turn_off", {}, {"entity_id": C.LAMP}, quiet=True)

    async def rope(self, on: bool) -> None:
        if self.private():
            return
        await self.ha.call("light.turn_on" if on else "light.turn_off", {},
                           {"entity_id": C.ROPE}, quiet=True)

    def save_lights(self) -> None:
        bri = self.ha.attr(C.LAMP, "brightness") or 255
        self._saved = (self.ha.is_on(C.LAMP), max(1, round(bri * 100 / 255)), self.ha.is_on(C.ROPE))

    async def restore_lights(self) -> None:
        if not self._saved:
            return
        lamp_on, pct, rope_on = self._saved
        self._saved = None
        # Putting her lights back is allowed even in privacy mode.
        if lamp_on:
            await self.ha.call("light.turn_on", {"brightness_pct": pct}, {"entity_id": C.LAMP}, quiet=True)
        else:
            await self.ha.call("light.turn_off", {}, {"entity_id": C.LAMP}, quiet=True)
        await self.ha.call("light.turn_on" if rope_on else "light.turn_off", {},
                           {"entity_id": C.ROPE}, quiet=True)
