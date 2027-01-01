"""Her voice, head and lights, plus the shared rules for when she may speak."""

import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from . import config as C
from . import gestures as G
from .ha import HomeAssistant
from .motion import SpeechMotion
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
        # Her voice: copied from her Assist pipeline so every line sounds the same.
        self.tts_entity = C.TTS_ENTITY
        self.tts_language: str | None = None
        self.tts_voice: str | None = C.TTS_VOICE or None
        self.motion = SpeechMotion(ha)
        ha.on_connect(self.load_voice)

    async def load_voice(self) -> None:
        try:
            res = await self.ha.command({"type": "assist_pipeline/pipeline/list"})
        except Exception as e:
            log.warning("Can't read Assist pipelines, using %s default voice: %s", self.tts_entity, e)
            return
        pipes = res.get("pipelines") or []
        want = C.PIPELINE or self.ha.state(C.ASSISTANT_SELECT) or ""
        pipe = next((p for p in pipes if p.get("name", "").lower() == want.lower()), None)
        if pipe is None:
            pipe = next((p for p in pipes if p.get("id") == res.get("preferred_pipeline")), None)
        if not pipe or not pipe.get("tts_engine"):
            log.warning("No Assist pipeline with a voice found (wanted %r)", want)
            return
        engine = pipe["tts_engine"]
        engine = engine if engine.startswith("tts.") else f"tts.{engine}"
        # Her pipeline may speak through the brain's own filter voice; the brain
        # strips cues itself, so it keeps using the real engine behind it.
        if C.TTS_FILTER_NAME.replace("-", "_") not in engine:
            self.tts_entity = engine
        self.tts_language = pipe.get("tts_language")
        if not C.TTS_VOICE:
            self.tts_voice = pipe.get("tts_voice")
        log.info("Voice from pipeline %r: %s, language %s, voice %s", pipe.get("name"),
                 self.tts_entity, self.tts_language, self.tts_voice)

    # ---------- rules ----------
    def private(self) -> bool:
        """Privacy mode: she does nothing at all on her own."""
        return self.s.on("privacy_mode")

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
    async def say(self, text: str, force: bool = False, reply: bool = False) -> None:
        """Speak through the base speaker. Lines queue up and never overlap,
        and she waits for any conversation with the eye to finish first.
        Stage directions in the text ("[nod] Fine.") are acted out, never spoken.
        reply=True: this is her answer in a conversation the eye is still
        running, so don't wait for the eye to go idle."""
        clean, cues = G.split_cues(text)
        if not clean:
            return
        if self.private() and not force:
            log.info("Privacy mode, not saying: %s", clean)
            return
        async with self._speech:
            if self.private() and not force:
                return
            log.info("Says: %s", text)
            if not force:
                if not reply:
                    await self.ha.wait_for(lambda: not self.eye_busy(), 30)
                await self.ha.wait_for(lambda: not self.speaker_busy(), 60 if not reply else 15)
            data = {"media_player_entity_id": C.SPEAKER, "message": clean, "cache": True}
            if self.tts_language:
                data["language"] = self.tts_language
            # HA sends MP3 unless asked; speech motion can only read WAV.
            data["options"] = {"preferred_format": "wav"}
            if self.tts_voice:
                data["options"]["voice"] = self.tts_voice
            # Routines script their own moves; privacy-mode farewells stay still.
            if not force and self.routine is None and self.s.on("speech_motion"):
                await self.motion.prepare(self.tts_entity, data, self.s.num("speech_motion_amount") / 100, cues)
            if not await self.ha.call("tts.speak", data, {"entity_id": self.tts_entity}):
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
