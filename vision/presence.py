"""Turns per-frame guesses into who is actually there.

A name counts once it shows up in RECOG_HITS of the last RECOG_WINDOW frames;
a stranger only after an unknown face fills STRANGER_HITS of the last
STRANGER_WINDOW frames, so a known face at a bad angle doesn't become one.
"""

import time
from collections import Counter, deque

STRANGER = "stranger"


class Presence:
    def __init__(self, window: int, hits: int, s_window: int, s_hits: int, away_minutes: float):
        self.frames: deque[tuple[Counter, int]] = deque(maxlen=max(window, s_window))
        self.window, self.hits = window, hits
        self.s_window, self.s_hits = s_window, s_hits
        self.away = away_minutes * 60
        self.present: set[str] = set()
        self.strangers = 0
        self.last_seen: dict[str, float] = {}  # wall clock

    def clear(self) -> None:
        self.frames.clear()
        self.present = set()
        self.strangers = 0

    def update(self, labels: list[str | None]) -> list[dict]:
        """labels: one per face this frame, None for unknown. Returns 'seen'
        events for people (or a stranger) who just came into view after
        being away at least AWAY_MINUTES."""
        names = Counter(lab for lab in labels if lab)
        self.frames.append((names, sum(1 for lab in labels if lab is None)))
        recent = list(self.frames)[-self.window:]
        hits = Counter()
        for c, _ in recent:
            hits.update(set(c))
        present = {n for n, k in hits.items() if k >= self.hits}

        s_recent = list(self.frames)[-self.s_window:]
        s_frames = [u for _, u in s_recent if u > 0]
        strangers = 0
        if len(s_recent) >= self.s_window and len(s_frames) >= self.s_hits:
            strangers = min(s_frames)

        now = time.time()
        events = []
        for n in sorted(present - self.present):
            last = self.last_seen.get(n)
            if last is None or now - last >= self.away:
                events.append({"name": n, "stranger": False,
                               "away_minutes": None if last is None else round((now - last) / 60)})
        if strangers and not self.strangers:
            last = self.last_seen.get(STRANGER)
            if last is None or now - last >= self.away:
                events.append({"name": STRANGER, "stranger": True,
                               "away_minutes": None if last is None else round((now - last) / 60)})
        for n in present:
            self.last_seen[n] = now
        if strangers:
            self.last_seen[STRANGER] = now
        self.present, self.strangers = present, strangers
        return events

    def state(self) -> str:
        if self.present:
            return ", ".join(sorted(self.present))
        return STRANGER if self.strangers else "nobody"
