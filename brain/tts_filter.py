"""Her voice for Assist, with the stage directions taken out.

Her LLM writes stage directions ("[lean_in] Oh. It's you."). When the eye
runs the conversation, the brain voices the reply and acts them out. Every
other way of talking to her (the Assist chat in the app or browser, or the
eye's own fallback when the brain doesn't claim a reply) sends the reply
straight to Piper, which reads "lean in" aloud.

This is a Wyoming text-to-speech server. Add it in Home Assistant (Wyoming
Protocol, host = the docker host, port TTS_FILTER_PORT) and pick it as the
text-to-speech engine of her Assist pipeline. It strips the cues and asks
Home Assistant's real engine (TTS_ENTITY, tts.piper) for the audio, so her
voice and HA's TTS cache are the same as before.
"""

import asyncio
import io
import logging
import wave

from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.error import Error
from wyoming.event import async_read_event, async_write_event
from wyoming.info import Attribution, Describe, Info, TtsProgram, TtsVoice
from wyoming.tts import Synthesize

from . import config as C
from . import gestures as G
from .motion import fix_streamed_header

log = logging.getLogger("tts-filter")

SAMPLES_PER_CHUNK = 1024
ATTRIBUTION = Attribution(name="glados-brain", url="https://github.com/Sk3yNet/glados-brain")


class TtsFilter:
    def __init__(self, ha, body):
        self.ha, self.body = ha, body

    async def run(self) -> None:
        if not C.TTS_FILTER_PORT:
            await asyncio.Event().wait()  # off
        server = await asyncio.start_server(self._client, "0.0.0.0", C.TTS_FILTER_PORT)
        log.info("Stage-direction filter voice listening on port %s (engine %s)", C.TTS_FILTER_PORT, C.TTS_ENTITY)
        async with server:
            await server.serve_forever()

    # ---------- Wyoming ----------
    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                event = await async_read_event(reader)
                if event is None:
                    break
                if Describe.is_type(event.type):
                    await async_write_event((await self.info()).event(), writer)
                elif Synthesize.is_type(event.type):
                    await self.synthesize(Synthesize.from_event(event), writer)
                # Streaming events aren't offered (see info), so nothing else is expected.
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        except Exception:
            log.exception("TTS client failed")
        finally:
            writer.close()

    async def info(self) -> Info:
        voices = await self.voices()
        return Info(tts=[TtsProgram(
            name=C.TTS_FILTER_NAME,
            description="GLaDOS voice without stage directions",
            attribution=ATTRIBUTION, installed=True, version="1",
            voices=voices,
            # One whole reply at a time: a cue could be split across stream chunks.
            supports_synthesize_streaming=False,
        )])

    async def voices(self) -> list[TtsVoice]:
        """The real engine's voices for her language, so the pipeline can pick the same one."""
        lang = self.body.tts_language or C.TTS_FILTER_LANGUAGE
        names: list[str] = []
        try:
            res = await self.ha.command({"type": "tts/engine/voices", "engine_id": C.TTS_ENTITY, "language": lang})
            names = [v.get("voice_id") for v in (res or {}).get("voices") or [] if v.get("voice_id")]
        except Exception as e:
            log.debug("Can't list %s voices: %s", C.TTS_ENTITY, e)
        if self.body.tts_voice and self.body.tts_voice not in names:
            names.insert(0, self.body.tts_voice)
        if not names:
            names = ["default"]
        return [TtsVoice(name=n, description=n, attribution=ATTRIBUTION, installed=True,
                         version=None, languages=[lang]) for n in names]

    async def synthesize(self, req: Synthesize, writer: asyncio.StreamWriter) -> None:
        clean, _ = G.split_cues(req.text or "")
        if clean != (req.text or "").strip():
            log.info("Speaking without cues: %s", clean)
        wav = await self.fetch(clean, req) if clean else None
        if clean and not wav:
            await async_write_event(Error(text=f"No audio from {C.TTS_ENTITY}").event(), writer)
            return
        try:
            with wave.open(io.BytesIO(fix_streamed_header(wav) if wav else _silence()), "rb") as w:
                rate, width, channels = w.getframerate(), w.getsampwidth(), w.getnchannels()
                frames = w.readframes(w.getnframes())
        except (wave.Error, EOFError) as e:
            await async_write_event(Error(text=f"Bad audio from {C.TTS_ENTITY}: {e}").event(), writer)
            return
        await async_write_event(AudioStart(rate=rate, width=width, channels=channels).event(), writer)
        step = SAMPLES_PER_CHUNK * width * channels
        for i in range(0, len(frames), step):
            await async_write_event(AudioChunk(rate=rate, width=width, channels=channels,
                                               audio=frames[i:i + step]).event(), writer)
        await async_write_event(AudioStop().event(), writer)

    async def fetch(self, text: str, req: Synthesize) -> bytes | None:
        voice = (req.voice.name if req.voice else None) or self.body.tts_voice
        if voice == "default":
            voice = None
        lang = (req.voice.language if req.voice else None) or self.body.tts_language
        body = {"engine_id": C.TTS_ENTITY, "message": text, "cache": True,
                "options": {"preferred_format": "wav"}}
        if voice:
            body["options"]["voice"] = voice
        if lang:
            body["language"] = lang
        res = await self.ha.rest("POST", "/api/tts_get_url", body)
        if not res or not (res.get("path") or res.get("url")):
            log.warning("HA gave no TTS audio for: %s", text)
            return None
        wav = await self.ha.rest_bytes(res.get("path") or res["url"])
        if not wav or wav[:4] != b"RIFF":
            log.warning("TTS audio isn't WAV (%s bytes)", len(wav or b""))
            return None
        return wav


def _silence() -> bytes:
    """A tenth of a second of quiet, for a reply that was nothing but cues."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        w.writeframes(b"\0\0" * 2205)
    return buf.getvalue()
