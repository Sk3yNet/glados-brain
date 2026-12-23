"""Face recognition: the people she knows, and how she learns a new one.

Detection is OpenCV's YuNet (also used for tracking); recognition is OpenCV's
SFace, which turns an aligned 112x112 face into a 128-number fingerprint.
Two fingerprints of the same person have a high cosine similarity.

Everything she knows lives under DATA_DIR/faces/<slug>/ on this server:
    meta.json       {"name": "..."}
    face_NN.jpg     the aligned face crops she learned from
    embeddings.npy  their fingerprints (rebuilt from the crops if missing)
"""

import json
import logging
import os
import re
import shutil
import time

import cv2
import numpy as np

log = logging.getLogger("faces")


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return s or "person"


class Recognizer:
    def __init__(self, model_path: str):
        self.net = cv2.FaceRecognizerSF.create(model_path, "")

    def crop(self, img: np.ndarray, face: np.ndarray) -> np.ndarray:
        return self.net.alignCrop(img, face)

    def embed_crop(self, crop: np.ndarray) -> np.ndarray:
        v = self.net.feature(crop).flatten().astype(np.float32)
        return v / (np.linalg.norm(v) + 1e-9)


class Person:
    def __init__(self, name: str, folder: str, emb: np.ndarray):
        self.name = name
        self.folder = folder
        self.emb = emb  # (n, 128), unit length


class Gallery:
    def __init__(self, root: str, rec: Recognizer):
        self.root = os.path.join(root, "faces")
        self.rec = rec
        self.people: list[Person] = []
        os.makedirs(self.root, exist_ok=True)
        self.load()

    # ---------- storage ----------
    def load(self) -> None:
        self.people = []
        for d in sorted(os.listdir(self.root)):
            folder = os.path.join(self.root, d)
            if not os.path.isdir(folder):
                continue
            try:
                with open(os.path.join(folder, "meta.json")) as f:
                    name = json.load(f)["name"]
            except Exception:
                name = d
            emb = None
            path = os.path.join(folder, "embeddings.npy")
            if os.path.exists(path):
                emb = np.load(path)
            crops = sorted(p for p in os.listdir(folder) if p.endswith(".jpg"))
            if emb is None or len(emb) != len(crops):
                # Rebuild fingerprints from the saved crops (model change, hand edits).
                vecs = []
                for p in crops:
                    c = cv2.imread(os.path.join(folder, p))
                    if c is not None and c.shape[:2] == (112, 112):
                        vecs.append(self.rec.embed_crop(c))
                emb = np.array(vecs, np.float32).reshape(-1, 128)
                if len(emb):
                    np.save(path, emb)
            if len(emb):
                self.people.append(Person(name, folder, emb))
        log.info("Knows %d face(s), %s", len(self.people),
                 ", ".join(f"{len(p.emb)} samples" for p in self.people) or "none yet")

    def names(self) -> list[str]:
        return [p.name for p in self.people]

    def find(self, name: str) -> Person | None:
        s = slug(name)
        for p in self.people:
            if slug(p.name) == s:
                return p
        return None

    def save(self, name: str, crops: list[np.ndarray], embs: list[np.ndarray]) -> int:
        """Add samples to a person (new or existing). Returns their total."""
        p = self.find(name)
        folder = p.folder if p else os.path.join(self.root, slug(name))
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "meta.json"), "w") as f:
            json.dump({"name": name.strip()}, f)
        existing = sorted(x for x in os.listdir(folder) if x.endswith(".jpg"))
        start = len(existing)
        for i, c in enumerate(crops):
            cv2.imwrite(os.path.join(folder, f"face_{start + i:03d}.jpg"), c,
                        [cv2.IMWRITE_JPEG_QUALITY, 92])
        old = p.emb if p else np.zeros((0, 128), np.float32)
        emb = np.concatenate([old, np.array(embs, np.float32).reshape(-1, 128)])
        np.save(os.path.join(folder, "embeddings.npy"), emb)
        self.load()
        return len(emb)

    def forget(self, name: str) -> bool:
        p = self.find(name)
        if not p:
            return False
        shutil.rmtree(p.folder, ignore_errors=True)
        self.load()
        return True

    # ---------- matching ----------
    def scores(self, v: np.ndarray) -> list[tuple[str, float]]:
        """Each person's similarity to v (mean of their 3 closest samples), best first."""
        out = []
        for p in self.people:
            sims = p.emb @ v
            k = min(3, len(sims))
            out.append((p.name, float(np.mean(np.sort(sims)[-k:]))))
        return sorted(out, key=lambda t: -t[1])

    def match(self, v: np.ndarray, threshold: float, margin: float) -> tuple[str | None, float]:
        s = self.scores(v)
        if not s or s[0][1] < threshold:
            return None, s[0][1] if s else 0.0
        if len(s) > 1 and s[0][1] - s[1][1] < margin:
            return None, s[0][1]  # too close to call between two people
        return s[0][0], s[0][1]


class Learner:
    """Collects samples of the one face in view, then saves them under a name."""

    def __init__(self, name: str, want: int, seconds: float, min_face: float):
        self.name = name.strip()
        self.want = want
        self.deadline = time.monotonic() + seconds
        self.min_face = min_face
        self.crops: list[np.ndarray] = []
        self.embs: list[np.ndarray] = []
        self.last = 0.0
        self.note = "Look at her. Only one face in view, please."

    def expired(self) -> bool:
        return time.monotonic() > self.deadline

    def done(self) -> bool:
        return len(self.crops) >= self.want

    def offer(self, faces: list, frame_w: int, crops: list, embs: list) -> None:
        """faces: YuNet rows for this frame (already size-filtered)."""
        if len(faces) != 1:
            self.note = "Too many faces. One at a time." if faces else "Can't see a face."
            return
        f = faces[0]
        if f[2] / frame_w < self.min_face:
            self.note = "Come closer."
            return
        if f[14] < 0.8:
            self.note = "Face the camera."
            return
        now = time.monotonic()
        if now - self.last < 0.6:
            return
        v = embs[0]
        if self.embs and max(float(e @ v) for e in self.embs) > 0.97:
            self.note = "Turn your head a little, or change your expression."
            return
        self.crops.append(crops[0])
        self.embs.append(v)
        self.last = now
        self.note = "Hold still. Now turn slightly."
