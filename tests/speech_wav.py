"""A fake spoken line: syllable-shaped bursts of tone with pauses, as 16-bit WAV."""

import io
import math
import wave


def fake_speech(rate: int = 22050) -> bytes:
    # (syllables, pause after in ms) per phrase: "Oh. It's you. ..."
    phrases = [(1, 500), (3, 300), (6, 700), (4, 0)]
    out = bytearray()
    t = 0
    for n, (syl, pause) in enumerate(phrases):
        for k in range(syl):
            loud = 1.0 if k % 3 == 0 else 0.55
            dur = int(rate * 0.18)
            for i in range(dur):
                env = math.sin(math.pi * i / dur) * loud
                v = int(12000 * env * math.sin(2 * math.pi * 180 * t / rate))
                out += int.to_bytes(v & 0xFFFF, 2, "little")
                t += 1
            gap = int(rate * 0.04)
            out += b"\0\0" * gap
            t += gap
        out += b"\0\0" * int(rate * pause / 1000)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(out))
    return buf.getvalue()
