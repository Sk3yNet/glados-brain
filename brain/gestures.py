"""Her named gestures and the stage directions that call them.

A line can carry stage directions in square brackets, placed just before the
words they go with:

    [lean_in] Oh. It's you. [slow_shake] I had hoped otherwise.

The brain strips them out before the line is spoken (they are never read
aloud), works out when each one's words are heard, and adds the gesture's
keyframes to the speech-motion timeline. The LLM (or lines.py) only ever picks
a name from GESTURES; the moves themselves, and their limits, live here.

Keyframes are (ms from the cue, channel, value) in the timeline's channels
(see motion.py): n/s/t/p are offsets from her pose, l is lamp % of its
starting brightness. A gesture ends with every axis it used back at 0.
"""

import re
from dataclasses import dataclass

# Biggest offsets a gesture may ask for, in servo units. The base clamps to
# her physical range as well.
LIMITS = {"n": 40, "s": 30, "t": 30, "p": 45}


@dataclass(frozen=True)
class Gesture:
    frames: tuple[tuple[int, str, int], ...]
    # Pan moves that can go either way (look away, glance) pick a side per use.
    either_side: bool = False
    # How long speech motion leaves her alone after the cue, beyond the last frame.
    hold_ms: int = 0
    # Quiet gestures also stop the speech nods on every axis for their length.
    still: bool = False

    @property
    def length(self) -> int:
        return max(t for t, _, _ in self.frames) + self.hold_ms

    def axes(self) -> set[str]:
        return {c for _, c, _ in self.frames}


GESTURES: dict[str, Gesture] = {
    # Agreement and emphasis.
    "nod": Gesture(((0, "n", 20), (250, "n", -4), (450, "n", 14), (700, "n", 0))),
    "slow_nod": Gesture(((0, "n", 10), (300, "n", 22), (650, "n", 26), (1100, "n", 12), (1500, "n", 0))),
    # No, and disappointed no.
    "shake": Gesture(((0, "s", -20), (250, "s", 20), (500, "s", -15), (750, "s", 10), (1000, "s", 0))),
    "slow_shake": Gesture(((0, "s", -16), (600, "s", 16), (1200, "s", -10), (1700, "s", 0))),
    # Curious head tilt, held for a moment.
    "tilt": Gesture(((0, "t", 22), (1400, "t", 22), (1800, "t", 0))),
    # Leaning in close (menace, confidentiality) and pulling back (disgust).
    "lean_in": Gesture(((0, "n", 18), (300, "n", 32), (1600, "n", 30), (2100, "n", 0))),
    "lean_back": Gesture(((0, "n", -25), (1300, "n", -22), (1700, "n", 0))),
    # Dismissive turn away, and a quick sideways glance.
    "look_away": Gesture(((0, "p", 40), (1800, "p", 40), (2400, "p", 0)), either_side=True),
    "glance": Gesture(((0, "p", 25), (600, "p", 25), (900, "p", 0)), either_side=True),
    # Weary sigh: head droops, lamp dims, both come back.
    "sigh": Gesture(((0, "n", 10), (300, "n", 24), (0, "l", 60), (1300, "n", 0), (1300, "l", 100))),
    # Exasperated eye roll: up, around, back.
    "eye_roll": Gesture(((0, "t", 25), (250, "p", 18), (650, "p", -18), (950, "t", 0), (1050, "p", 0))),
    # Dead still and staring: no speech motion for a while.
    "stare": Gesture(((0, "n", 0), (0, "s", 0), (0, "t", 0), (0, "p", 0)), hold_ms=1800, still=True),
    # Lamp effects.
    "flicker": Gesture(((0, "l", 20), (80, "l", 100), (160, "l", 30), (260, "l", 100), (400, "l", 10), (520, "l", 100))),
    "dim": Gesture(((0, "l", 35), (1800, "l", 35), (2300, "l", 100))),
}

# Common ways an LLM writes the same idea, mapped onto her gestures.
ALIASES = {
    "nods": "nod", "nodding": "nod", "shakes_head": "shake", "head_shake": "shake", "shake_head": "shake",
    "tilts_head": "tilt", "head_tilt": "tilt", "leans_in": "lean_in", "lean_forward": "lean_in",
    "leans_back": "lean_back", "recoil": "lean_back", "looks_away": "look_away", "turn_away": "look_away",
    "turns_away": "look_away", "glances": "glance", "sighs": "sigh", "rolls_eyes": "eye_roll",
    "eyeroll": "eye_roll", "stares": "stare", "flickers": "flicker", "dims": "dim",
}

# [cue] anywhere, and *action* that small models like to add. Both are always
# removed from what she says; only known names become moves.
CUE_RE = re.compile(r"\[([^\[\]]{1,40})\]|\*([^*]{1,40})\*")


def name_of(raw: str) -> str | None:
    key = re.sub(r"[^a-z]+", "_", raw.lower()).strip("_")
    key = ALIASES.get(key, key)
    return key if key in GESTURES else None


def split_cues(text: str) -> tuple[str, list[tuple[int, str]]]:
    """Return the line without stage directions, and (char position, gesture)
    for each known cue, positions counted in the cleaned line."""
    out: list[str] = []
    cues: list[tuple[int, str]] = []
    pos = 0
    length = 0
    for m in CUE_RE.finditer(text):
        chunk = text[pos:m.start()]
        out.append(chunk)
        length += len(chunk)
        name = name_of(m.group(1) or m.group(2))
        if name:
            cues.append((length, name))
        pos = m.end()
    out.append(text[pos:])
    clean = re.sub(r"\s{2,}", " ", "".join(out)).strip()
    # Positions moved a little where spaces collapsed; clamp them to the line.
    cues = [(min(p, len(clean)), n) for p, n in cues]
    return clean, cues


def prompt_text() -> str:
    """What to add to her LLM instructions so she uses the gestures."""
    names = " ".join(f"[{n}]" for n in GESTURES)
    return (
        "You can move while you speak. Add at most two stage directions to a reply, in square brackets, "
        "placed right before the words they go with. Use only these: " + names + ". "
        "Example: [lean_in] Oh. It's you. [slow_shake] I had hoped for someone more interesting. "
        "Stage directions are acted out, never spoken, so never describe your movements in words."
    )
