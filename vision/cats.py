"""Spots a cat in a frame (YOLOX-S from OpenCV Zoo, Apache 2.0).

Much slower than face detection (about 1.5 s on the server's old CPU), so it
looks every few seconds on its own thread and never holds up face tracking.
It knows "a cat", not which cat.
"""

import time
from collections import deque

import cv2
import numpy as np

SIZE = 640
CAT = 15  # COCO class


class CatDetector:
    def __init__(self, model: str):
        self.net = cv2.dnn.readNet(model)

    def score(self, jpeg: bytes) -> float:
        """Best "this is a cat" score in the picture, 0..1."""
        img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return 0.0
        h, w = img.shape[:2]
        r = SIZE / max(h, w)
        small = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2RGB), (int(w * r), int(h * r)))
        frame = np.full((SIZE, SIZE, 3), 114, np.float32)
        frame[:small.shape[0], :small.shape[1]] = small
        self.net.setInput(frame.transpose(2, 0, 1)[None])
        out = self.net.forward(self.net.getUnconnectedOutLayersNames())[0][0]
        # Each row: box (4), objectness, 80 class scores. Count a row only when
        # cat is its best class, so a dog that looks a bit like a cat doesn't.
        cats = out[out[:, 5:].argmax(axis=1) == CAT]
        return float((cats[:, 4] * cats[:, 5 + CAT]).max()) if len(cats) else 0.0


class CatPresence:
    """Turns single looks into "the cat is here": needs 2 hits close together."""

    def __init__(self, threshold: float, window: float, away_minutes: float, clock=time.monotonic):
        self.threshold, self.window, self.away, self.clock = threshold, window, away_minutes * 60, clock
        self.hits: deque[float] = deque()
        self.last: float | None = None  # last confirmed sighting
        self.here = False

    def clear(self) -> None:
        self.hits.clear()
        self.here = False

    def update(self, score: float) -> dict | None:
        """Returns an event when the cat arrives in view after being away."""
        now = self.clock()
        if score >= self.threshold:
            self.hits.append(now)
        while self.hits and now - self.hits[0] > self.window:
            self.hits.popleft()
        self.here = len(self.hits) >= 2
        if not self.here:
            return None
        gone = None if self.last is None else now - self.last
        self.last = now
        if gone is None or gone >= self.away:
            return {"away_minutes": None if gone is None else round(gone / 60, 1)}
        return None
