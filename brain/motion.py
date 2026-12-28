"""Speech-driven motion: she moves with her own voice.

Before a line is spoken, the brain fetches the exact audio Home Assistant is
about to play (same TTS cache entry as tts.speak), measures its loudness and
pauses, and turns that into a short motion timeline: small nods on stressed
syllables, a new head pose for each phrase, and the lamp glowing with her
voice. The timeline goes to the base firmware (an ESPHome action), which holds
it until her speaker actually starts playing and then runs it on its own clock,
so network delays can't make the moves drift from the sound.

Timeline format (version 1), plain ASCII so the base can parse it with sscanf:

    G1,<duration_ms>,<speed>;<t_ms>,<ch>,<value>;<t_ms>,<ch>,<value>;...

- speed: smoothing factor x0.01 used while the timeline plays (0 = keep hers).
- ch n/s/t/p: nod/shake/tilt/pan as an OFFSET from her pose when it started,
  in the same units as her servo controls (-100..100).
- ch N/S/T/P: the same axes as an ABSOLUTE position.
- ch l: lamp at <value>% of the brightness it had when the timeline started.
- Events are sorted by time. At the end (or when playback stops) the base puts
  every offset back to 0 and the lamp back to where it was.

Stage directions in a line ("[lean_in] Oh. It's you.") name gestures from
gestures.py; they expand into the same keyframes, so the base never needs to
know what a gesture is, and nothing can ask the servos for more than the
clamps here and in the firmware allow.
"""

import asyncio
import io
import logging
import random
import time
import wave
from array import array
from dataclasses import dataclass, field

from . import config as C
from . import gestures as G

log = logging.getLogger("motion")

FRAME_MS = 20
MAX_EVENTS = 180         # the base keeps at most 200
MAX_CHARS = 1900         # keep the API message small on the no-PSRAM base
SPEED = 28               # snappier than her usual 15 so nods land on syllables
CHANNELS = "nstpNSTPl"
# Safety clamps for speech motion, in servo units (offsets from her pose).
LIMITS = {"n": 25, "s": 12, "t": 12, "p": 15}


@dataclass
class Timeline:
    duration_ms: int
    speed: int = SPEED
    events: list[tuple[int, str, int]] = field(default_factory=list)

    def add(self, t_ms: float, ch: str, value: float, limits: dict | None = None) -> None:
        if ch not in CHANNELS:
            raise ValueError(f"unknown channel {ch!r}")
        lim = (limits or LIMITS).get(ch.lower(), 100) if ch != "l" else 100
        lo = 0 if ch == "l" else -lim
        v = int(round(max(lo, min(lim, value))))
        self.events.append((max(0, int(round(t_ms))), ch, v))

    def encode(self) -> str:
        ev = sorted(self.events, key=lambda e: e[0])
        head = f"G1,{int(self.duration_ms)},{int(self.speed)}"
        return head + "".join(f";{t},{c},{v}" for t, c, v in ev)


def parse(s: str) -> Timeline:
    """Inverse of encode (used by the tests, mirrors the firmware's parser)."""
    parts = s.split(";")
    g, dur, speed = parts[0].split(",")
    if g != "G1":
        raise ValueError("not a v1 timeline")
    tl = Timeline(int(dur), int(speed))
    for p in parts[1:]:
        t, c, v = p.split(",")
        tl.events.append((int(t), c, int(v)))
    return tl


# ---------------- audio analysis ----------------

def fix_streamed_header(wav: bytes) -> bytes:
    """Streamed WAV (Piper through HA) says its audio is 0 or 4 GB long, because
    the length wasn't known yet. Write in the real sizes so wave can read it."""
    if wav[:4] != b"RIFF" or wav[8:12] != b"WAVE":
        return wav
    pos = 12
    while pos + 8 <= len(wav):
        size = int.from_bytes(wav[pos + 4:pos + 8], "little")
        rest = len(wav) - pos - 8
        if wav[pos:pos + 4] == b"data":
            if size == 0 or size > rest:
                size = rest
            return b"RIFF" + (len(wav) - 8).to_bytes(4, "little") + wav[8:pos + 4] + size.to_bytes(4, "little") + wav[pos + 8:]
        pos += 8 + size + (size & 1)
    return wav


def envelope(wav_bytes: bytes) -> tuple[list[float], int]:
    """Loudness per 20 ms frame (0..~1.5, 1 = a loud syllable) and the length in ms."""
    with wave.open(io.BytesIO(fix_streamed_header(wav_bytes))) as w:
        ch, width, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width != 2:
        raise ValueError(f"{width * 8}-bit audio not supported")
    samples = array("h")
    samples.frombytes(raw[: len(raw) // 2 * 2])
    if ch > 1:
        samples = samples[::ch]
    step = max(1, rate * FRAME_MS // 1000)
    rms = []
    for i in range(0, len(samples), step):
        chunk = samples[i:i + step]
        if not chunk:
            break
        rms.append((sum(x * x for x in chunk) / len(chunk)) ** 0.5)
    if not rms:
        return [], 0
    ref = sorted(rms)[int(len(rms) * 0.95)] or 1.0
    env, prev = [], 0.0
    for r in rms:
        v = min(1.5, r / ref)
        # Fast attack, slower release, like a VU meter.
        prev = v if v > prev else prev + (v - prev) * 0.35
        env.append(prev)
    return env, int(len(samples) * 1000 / rate)


def segments(env: list[float], on: float = 0.18, min_gap: int = 6) -> list[tuple[int, int]]:
    """Voiced stretches as (start, end) frame indexes; gaps under min_gap frames merge."""
    segs: list[list[int]] = []
    for i, v in enumerate(env):
        if v >= on:
            if segs and i - segs[-1][1] <= min_gap:
                segs[-1][1] = i
            else:
                segs.append([i, i])
    return [(a, b) for a, b in segs if b - a >= 3]


def peaks(env: list[float], a: int, b: int, min_dist: int = 9) -> list[tuple[int, float]]:
    """Syllable-ish peaks inside a segment: local maxima that stand out from the dip before."""
    out: list[tuple[int, float]] = []
    low = env[a]
    for i in range(a + 1, b):
        low = min(low, env[i])
        if env[i] >= env[i - 1] and env[i] > env[i + 1] and env[i] > 0.45 and low < env[i] * 0.75:
            if out and i - out[-1][0] < min_dist:
                if env[i] > out[-1][1]:
                    out[-1] = (i, env[i])
            else:
                out.append((i, env[i]))
            low = env[i]
    return out


def cue_times(env: list[float], text_len: int, cues: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """When each cue's words are heard: its share of the line's characters,
    mapped onto the voiced part of the audio, snapped to a phrase start nearby."""
    if not env or not cues:
        return []
    segs = segments(env)
    voiced = [i for a, b in segs for i in range(a, b + 1)] or list(range(len(env)))
    out = []
    for pos, name in cues:
        frac = pos / text_len if text_len else 0.0
        i = voiced[min(len(voiced) - 1, int(frac * len(voiced)))]
        near = [a for a, _ in segs if abs(a - i) <= 12]
        if near:
            i = min(near, key=lambda a: abs(a - i))
        out.append((i * FRAME_MS, name))
    return out


def add_gestures(tl: Timeline, placed: list[tuple[int, str]], amount: float, lead_ms: int,
                 seed: int | None = None) -> None:
    """Lay gestures over the speech motion: each one takes over the axes it
    uses for its length, then hands them back at 0."""
    rng = random.Random(seed)
    for start, name in placed:
        g = G.GESTURES[name]
        begin = start - 150  # anticipate the word a little, like a person does
        end = begin + g.length
        axes = {"n", "s", "t", "p"} if g.still else g.axes()
        tl.events = [e for e in tl.events
                     if not (e[1] in axes and begin - lead_ms <= e[0] <= end + 200)]
        side = rng.choice((-1, 1)) if g.either_side else 1
        for t, ch, v in g.frames:
            if ch == "l":
                tl.add(begin + t, ch, v)
            else:
                val = v * amount * (side if ch == "p" else 1)
                tl.add(begin + t - lead_ms, ch, val, G.LIMITS)


def build(env: list[float], duration_ms: int, amount: float = 1.0, lead_ms: int = 100,
          seed: int | None = None, gestures: list[tuple[int, str]] | None = None) -> Timeline:
    """Turn a loudness envelope into nods, phrase poses and a lamp glow, plus
    any gestures, given as (ms into the line, gesture name)."""
    rng = random.Random(seed)
    tl = Timeline(duration_ms)
    if not env or amount <= 0:
        return tl
    ms = lambda i: i * FRAME_MS  # noqa: E731
    servo_t = lambda i: ms(i) - lead_ms  # servos lag (smoothing), so move them early  # noqa: E731
    segs = segments(env)
    side = rng.choice((-1, 1))
    strong = sorted((v for a, b in segs for _, v in peaks(env, a, b)), reverse=True)
    cut = strong[max(0, len(strong) // 3 - 1)] if strong else 1.0
    for n, (a, b) in enumerate(segs):
        # A fresh head pose for each phrase, alternating sides.
        side = -side
        tl.add(servo_t(a), "p", side * rng.uniform(4, 9) * amount)
        tl.add(servo_t(a), "t", rng.uniform(-4, 5) * amount)
        for i, v in peaks(env, a, b):
            big = v >= cut
            depth = (12 if big else 6) * min(1.2, v) * amount
            tl.add(servo_t(i), "n", depth)
            tl.add(servo_t(i) + 140, "n", -depth * 0.15)
            if big and rng.random() < 0.5:
                tl.add(servo_t(i), "s", rng.choice((-1, 1)) * 5 * amount)
                tl.add(servo_t(i) + 220, "s", 0)
        tl.add(servo_t(b) + 160, "n", 0)
        # A long pause: drift back toward centre while she "thinks".
        nxt = segs[n + 1][0] if n + 1 < len(segs) else None
        if nxt is None or nxt - b > 25:
            tl.add(servo_t(b) + 250, "p", 0)
            tl.add(servo_t(b) + 250, "t", 0)
    # Lamp follows her voice, sampled every 80 ms, only when it changes visibly.
    lamp_step = 8
    last = None
    for i in range(0, len(env), 4):
        v = max(env[i:i + 4])
        pct = 55 + 45 * min(1.0, v) if v >= 0.18 else 70
        if last is None or abs(pct - last) >= lamp_step:
            tl.add(ms(i), "l", pct)
            last = pct
    tl.add(duration_ms, "l", 100)
    if gestures:
        add_gestures(tl, gestures, amount, lead_ms, seed)
        # A gesture may run past the last word: keep the timeline long enough.
        tl.duration_ms = max(tl.duration_ms, max(e[0] for e in tl.events) + 100)
    # Stay within the base's limits: drop lamp detail first, then small nods.
    if len(tl.events) > MAX_EVENTS or len(tl.encode()) > MAX_CHARS:
        servo = [e for e in tl.events if e[1] != "l"]
        lamp = [e for e in tl.events if e[1] == "l"]
        while lamp and (len(servo) + len(lamp) > MAX_EVENTS or len(Timeline(duration_ms, tl.speed, servo + lamp).encode()) > MAX_CHARS):
            lamp = lamp[::2]
        tl.events = servo + lamp
        while len(tl.events) > MAX_EVENTS or len(tl.encode()) > MAX_CHARS:
            tl.events = sorted(tl.events, key=lambda e: e[0])[:-1]
    return tl


def from_wav(wav_bytes: bytes, amount: float = 1.0, lead_ms: int = 100, seed: int | None = None,
             text_len: int = 0, cues: list[tuple[int, str]] | None = None) -> Timeline:
    env, dur = envelope(wav_bytes)
    placed = cue_times(env, text_len, cues or [])
    return build(env, dur, amount, lead_ms, seed, placed)


# ---------------- talking to HA and the base ----------------

class SpeechMotion:
    """Builds and sends a timeline for each line, if the base firmware can play one."""

    RECHECK = 300  # seconds between checks for the base's play_motion action

    def __init__(self, ha):
        self.ha = ha
        self._supported: bool | None = None
        self._checked = 0.0
        ha.on_connect(self._reset)

    async def _reset(self) -> None:
        self._supported, self._checked = None, 0.0

    async def supported(self) -> bool:
        if not C.MOTION_ACTION:
            return False
        if self._supported is None or (not self._supported and time.monotonic() - self._checked > self.RECHECK):
            self._checked = time.monotonic()
            domain, service = C.MOTION_ACTION.split(".", 1)
            try:
                services = await self.ha.command({"type": "get_services"}, timeout=10)
                self._supported = service in (services.get(domain) or {})
            except Exception as e:
                log.debug("get_services failed: %s", e)
                self._supported = False
            log.info("Base %s speech motion (%s)", "supports" if self._supported else "doesn't support yet",
                     C.MOTION_ACTION)
        return bool(self._supported)

    async def prepare(self, tts_entity: str, data: dict, amount: float,
                      cues: list[tuple[int, str]] | None = None) -> bool:
        """Fetch the line's audio, build its timeline and hand it to the base.
        Returns True if the base got one. Never raises: speech must not depend on this."""
        try:
            if not await self.supported():
                return False
            wav = await asyncio.wait_for(self._fetch_audio(tts_entity, data), 15)
            if not wav or wav[:4] != b"RIFF":
                log.info("TTS audio isn't WAV, speaking without motion")
                return False
            tl = from_wav(wav, amount, C.MOTION_LEAD_MS, seed=hash(data.get("message")),
                          text_len=len(data.get("message") or ""), cues=cues)
            if not tl.events:
                log.info("No motion made from %d bytes of audio, speaking without it", len(wav))
                return False
            text = tl.encode()
            ok = await self.ha.call(C.MOTION_ACTION, {"timeline": text}, quiet=True)
            if not ok:
                log.warning("The base didn't take the motion timeline (%d events)", len(tl.events))
                self._supported = False  # firmware rolled back? check again later
                return False
            log.info("Motion: %d events over %.1f s", len(tl.events), tl.duration_ms / 1000)
            return True
        except Exception as e:
            log.warning("Speech motion skipped: %s", e)
            return False

    async def _fetch_audio(self, tts_entity: str, data: dict) -> bytes | None:
        """Same request tts.speak makes, so both share HA's cached audio."""
        body = {"engine_id": tts_entity, "message": data["message"], "cache": data.get("cache", True)}
        if data.get("language"):
            body["language"] = data["language"]
        if data.get("options"):
            body["options"] = data["options"]
        res = await self.ha.rest("POST", "/api/tts_get_url", body)
        if not res or not (res.get("path") or res.get("url")):
            return None
        path = res.get("path") or res["url"]
        return await self.ha.rest_bytes(path)
