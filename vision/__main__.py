"""GLaDOS vision: face tracking and face recognition, server side.

Every frame: pull a JPEG snapshot from glados-eye, find faces (YuNet), and
send the biggest face's offset to glados-base over UDP for tracking. That part
works with or without Home Assistant.

When recognition is on, each face is also matched against the people she has
learned (SFace), and who she sees is published to Home Assistant:
    sensor.glados_sees          "Joe" / "Joe, Kelly" / "stranger" / "nobody" / "off"
    event  glados_person_seen   {name, stranger, away_minutes} on arrival in view
    sensor.glados_face_learning progress of learning a face
With the brain's "GLaDOS Cat greetings" switch on, it also looks for a cat:
    sensor.glados_sees_cat      "yes" / "no" / "off"
    event  glados_cat_seen      {away_minutes} when the cat comes into view
Tracking packet (one UDP datagram):
    GLV1 <token> <present 0|1> <x -1..1> <y -1..1> <size 0..1>
"""

import asyncio
import logging
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import aiohttp
import cv2
import numpy as np

from brain.ha import HomeAssistant, st

from . import config as C
from .cats import CatDetector, CatPresence
from .faces import Gallery, Learner, Recognizer
from .presence import Presence

log = logging.getLogger("vision")

PRIVACY = "input_boolean.glados_privacy_mode"  # owned by glados-brain
CAT_SWITCH = "input_boolean.glados_cat_greetings"  # owned by glados-brain
SEES_CAT = "sensor.glados_sees_cat"
SWITCH = "input_boolean.glados_face_recognition"
NAME = "input_text.glados_face_name"
LEARN = "input_button.glados_face_learn"
FORGET = "input_button.glados_face_forget"
THRESHOLD = "input_number.glados_face_match_threshold"
SEES = "sensor.glados_sees"
LEARNING = "sensor.glados_face_learning"

HELPERS = [
    ("input_boolean", {"name": "GLaDOS Face recognition", "icon": "mdi:face-recognition"}, True),
    ("input_text", {"name": "GLaDOS Face name", "icon": "mdi:account", "min": 0, "max": 40, "mode": "text"}, None),
    ("input_button", {"name": "GLaDOS Face learn", "icon": "mdi:face-man-shimmer"}, None),
    ("input_button", {"name": "GLaDOS Face forget", "icon": "mdi:account-remove"}, None),
    # SFace cosine similarity needed to call a name. Higher = fewer wrong names,
    # more "stranger". OpenCV suggests 0.363.
    ("input_number", {"name": "GLaDOS Face match threshold", "icon": "mdi:tune", "min": 0.25,
                      "max": 0.7, "step": 0.01, "initial": 0.42, "mode": "box"}, None),
]
DEFAULT_THRESHOLD = 0.42


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")


class Vision:
    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.pool = ThreadPoolExecutor(max_workers=1)  # all OpenCV + face files on one thread
        self.rec = Recognizer(C.RECOG_MODEL)
        self.gallery = Gallery(C.DATA_DIR, self.rec)
        self.presence = Presence(C.RECOG_WINDOW, C.RECOG_HITS, C.STRANGER_WINDOW,
                                 C.STRANGER_HITS, C.AWAY_MINUTES)
        self.cat_pool = ThreadPoolExecutor(max_workers=1)  # slow, so kept off the face thread
        self.cat_detector: CatDetector | None = None
        self.cat = CatPresence(C.CAT_THRESHOLD, C.CAT_WINDOW, C.CAT_AWAY_MINUTES)
        self.cat_task: asyncio.Task | None = None
        self.cat_next = 0.0
        self.cat_published: tuple[str, float] | None = None
        self.detector = None
        self.det_size = None
        self.learner: Learner | None = None
        self.learn_status = "Idle"
        self.learn_hint = ""
        self.ha = HomeAssistant(C.HA_URL, C.HA_TOKEN) if C.HA_URL and C.HA_TOKEN else None
        self.published: tuple | None = None
        self.published_at = 0.0
        self.faces_now = 0
        self.ha_loaded = False  # HA's states have been read at least once
        self.private: bool | None = None  # last known Privacy mode
        if self.ha:
            self.ha.on_connect(self.on_connect)
            self.ha.listen(LEARN, self.on_learn)
            self.ha.listen(FORGET, self.on_forget)
            self.ha.listen(SWITCH, self.on_switch)

    # ---------- Home Assistant ----------
    async def on_connect(self) -> None:
        self.ha_loaded = True
        for domain, cfg, initial in HELPERS:
            eid = f"{domain}." + cfg["name"].lower().replace(" ", "_")
            if eid in self.ha.states:
                continue
            try:
                await self.ha.command({"type": f"{domain}/create", **cfg})
                log.info("Created helper %s", eid)
                if initial is True:
                    await self.ha.call(f"{domain}.turn_on", target={"entity_id": eid}, quiet=True)
            except Exception as e:
                log.warning("Couldn't create %s (is HA_TOKEN an admin's?): %s", eid, e)
        self.cat_published = None
        self.published = None  # republish: REST states don't survive an HA restart
        await self.publish_learning(self.learn_status)

    def enabled(self) -> bool:
        if not self.ha:
            return False
        return self.ha.state(SWITCH) != "off"  # missing helper = on

    def privacy(self) -> bool:
        """True = don't touch the camera.

        With HA configured, stay private until its states have been read, and
        keep the last known answer while HA is down or restarting.
        """
        if not self.ha:
            return False
        if not self.ha_loaded:
            return True
        s = self.ha.state(PRIVACY)
        if s in ("on", "off"):
            self.private = s == "on"
        elif self.private is None:
            return s is not None  # no such helper (no brain) = off; not ready yet = private
        return self.private

    def threshold(self) -> float:
        return self.ha.num(THRESHOLD, DEFAULT_THRESHOLD) if self.ha else DEFAULT_THRESHOLD

    async def on_switch(self, eid, old, new) -> None:
        if st(new) == "off":
            self.presence.clear()
            self.learner = None

    async def on_learn(self, eid, old, new) -> None:
        if not old or st(new) in (None, "unavailable", "unknown"):
            return
        name = (self.ha.state(NAME) or "").strip()
        if name in ("", "unknown", "unavailable"):
            await self.publish_learning("Type a name in GLaDOS Face name first.")
            return
        if not self.enabled():
            await self.publish_learning("Turn on GLaDOS Face recognition first.")
            return
        self.learner = Learner(name, C.LEARN_SAMPLES, C.LEARN_SECONDS, C.LEARN_MIN_FACE)
        log.info("Learning a face (%d samples)", C.LEARN_SAMPLES)
        await self.publish_learning(f"Learning {name}: 0/{C.LEARN_SAMPLES}. {self.learner.note}")

    async def on_forget(self, eid, old, new) -> None:
        if not old or st(new) in (None, "unavailable", "unknown"):
            return
        name = (self.ha.state(NAME) or "").strip()
        loop = asyncio.get_running_loop()
        ok = await loop.run_in_executor(self.pool, self.gallery.forget, name)
        self.presence.clear()
        await self.publish_learning(f"Forgot {name}." if ok else f"She doesn't know anyone called {name!r}.")
        self.published = None

    async def publish_learning(self, text: str) -> None:
        self.learn_status = text
        if self.ha and self.ha.connected.is_set():
            await self.ha.set_state(LEARNING, text[:250], {
                "friendly_name": "GLaDOS Face learning", "icon": "mdi:face-man-shimmer",
                "known_faces": self.gallery.names()})

    async def publish(self, state: str, force: bool = False) -> None:
        if not (self.ha and self.ha.connected.is_set()):
            return
        p = self.presence
        key = (state, tuple(sorted(p.present)), p.strangers, tuple(self.gallery.names()))
        now = time.monotonic()
        if not force and key == self.published and now - self.published_at < 300:
            return
        self.published, self.published_at = key, now
        await self.ha.set_state(SEES, state, {
            "friendly_name": "GLaDOS Sees", "icon": "mdi:eye",
            "people": sorted(p.present), "strangers": p.strangers, "faces": self.faces_now,
            "known_faces": self.gallery.names(),
            "last_seen": {n: iso(t) for n, t in p.last_seen.items()},
        })

    # ---------- the cat ----------
    def cat_enabled(self) -> bool:
        return bool(self.ha) and self.ha.state(CAT_SWITCH) == "on"

    async def publish_cat(self, state: str) -> None:
        if not (self.ha and self.ha.connected.is_set()):
            return
        now = time.monotonic()
        if self.cat_published and self.cat_published[0] == state and now - self.cat_published[1] < 300:
            return
        self.cat_published = (state, now)
        await self.ha.set_state(SEES_CAT, state, {"friendly_name": "GLaDOS Sees cat", "icon": "mdi:cat"})

    def cat_score(self, jpeg: bytes) -> float:
        if self.cat_detector is None:
            self.cat_detector = CatDetector(C.CAT_MODEL)
        return self.cat_detector.score(jpeg)

    async def look_for_cat(self, jpeg: bytes) -> None:
        try:
            score = await asyncio.get_running_loop().run_in_executor(self.cat_pool, self.cat_score, jpeg)
            if self.privacy() or not self.cat_enabled():
                return  # switched off while looking
            was = self.cat.here
            ev = self.cat.update(score)
            if self.cat.here != was:
                log.info("Cat %s (score %.2f)", "in view" if self.cat.here else "gone", score)
            await self.publish_cat("yes" if self.cat.here else "no")
            if ev:
                await self.fire(ev, "glados_cat_seen")
        except Exception as e:
            self.cat_next = time.monotonic() + 300
            log.warning("Cat check failed, trying again in 5 minutes: %s", e)

    async def step_cat(self, jpeg: bytes) -> None:
        if not self.cat_enabled():
            await self.cat_off()
            return
        now = time.monotonic()
        if now < self.cat_next or (self.cat_task and not self.cat_task.done()):
            return
        self.cat_next = now + C.CAT_EVERY
        self.cat_task = asyncio.create_task(self.look_for_cat(jpeg))

    async def cat_off(self) -> None:
        self.cat.clear()
        await self.publish_cat("off")

    async def fire(self, ev: dict, event: str = "glados_person_seen") -> None:
        if self.ha and self.ha.connected.is_set():
            try:
                await self.ha.command({"type": "fire_event", "event_type": event,
                                       "event_data": ev})
            except Exception as e:
                log.warning("fire_event failed: %s", e)

    # ---------- per frame (runs on the worker thread) ----------
    def process(self, data: bytes, recognize: bool, threshold: float):
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError(f"not a JPEG ({len(data)} bytes)")
        h, w = img.shape[:2]
        if self.detector is None or self.det_size != (w, h):
            self.detector = cv2.FaceDetectorYN.create(C.DETECT_MODEL, "", (w, h), C.SCORE, 0.3, 5000)
            self.det_size = (w, h)
            log.info("Detector ready for %dx%d frames", w, h)
        _, found = self.detector.detect(img)
        faces = [] if found is None else [f for f in found if f[2] / w >= C.MIN_FACE]
        faces.sort(key=lambda f: -f[2] * f[3])
        labels, crops, embs, best_score = [], [], [], None
        if recognize:
            for f in faces[:C.MAX_FACES]:
                c = self.rec.crop(img, f)
                v = self.rec.embed_crop(c)
                name, score = self.gallery.match(v, threshold, C.MATCH_MARGIN)
                labels.append(name)
                crops.append(c)
                embs.append(v)
                if best_score is None:
                    best_score = score
        return w, h, faces, labels, crops, embs, best_score

    def finish_learning(self, lr: Learner, threshold: float) -> str:
        if len(lr.crops) < 5:
            return f"Gave up on {lr.name}: only {len(lr.crops)} good shots. Try again closer, facing her."
        mean = np.mean(lr.embs, axis=0)
        mean /= np.linalg.norm(mean) + 1e-9
        same = self.gallery.find(lr.name)
        for other, score in self.gallery.scores(mean):
            if (not same or other != same.name) and score >= threshold + 0.05:
                return f"Not saved: that face looks like {other} ({score:.2f}). Forget {other} first if that's wrong."
        total = self.gallery.save(lr.name, lr.crops, lr.embs)
        return f"Learned {lr.name} ({total} samples). She knows: {', '.join(self.gallery.names())}."

    # ---------- main loop ----------
    def send(self, present: int, x: float = 0.0, y: float = 0.0, size: float = 0.0) -> None:
        msg = f"GLV1 {C.TOKEN} {present} {x:.3f} {y:.3f} {size:.3f}"
        try:
            self.sock.sendto(msg.encode(), (C.BASE_HOST, C.BASE_PORT))
        except OSError as e:
            log.debug("UDP send failed: %s", e)

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        period = 1.0 / C.FPS
        n = errors = 0
        last_present = None
        mode = None
        log.info("Eye -> base:%d at %.1f fps, detect score >= %.2f, Home Assistant %s",
                 C.BASE_PORT, C.FPS, C.SCORE, "on" if self.ha else "off (no HA_URL/HA_TOKEN)")
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=3)) as http:
            while True:
                t0 = time.monotonic()
                if self.privacy():
                    if not self.ha_loaded:
                        if mode != "waiting":
                            log.info("Waiting for Home Assistant's Privacy mode before using the camera")
                            mode = "waiting"
                        await asyncio.sleep(0.25)
                        continue
                    # Privacy mode: don't even look.
                    if mode != "privacy":
                        log.info("Privacy mode: camera ignored")
                        mode = "privacy"
                        self.send(0)
                        last_present = 0
                        self.presence.clear()
                        self.learner = None
                    await self.publish("off")
                    await self.cat_off()
                    await asyncio.sleep(1)
                    continue
                recognize = self.enabled()
                new_mode = "recognize" if recognize else "track"
                if mode != new_mode:
                    log.info("Mode: %s", "tracking + recognition" if recognize else "tracking only")
                    mode = new_mode
                    if not recognize:
                        self.presence.clear()
                        await self.publish("off")
                try:
                    async with http.get(C.EYE_URL) as r:
                        data = await r.read()
                    w, h, faces, labels, crops, embs, score = await loop.run_in_executor(
                        self.pool, self.process, data, recognize, self.threshold())
                    errors = 0
                except Exception as e:  # eye offline, rebooting, busy
                    errors += 1
                    if errors in (1, 10) or errors % 100 == 0:
                        log.warning("Frame failed (%d in a row): %s", errors, e or type(e).__name__)
                    if last_present != 0:
                        self.send(0)
                        last_present = 0
                    if recognize:
                        for ev in self.presence.update([]):
                            await self.fire(ev)
                        await self.publish(self.presence.state())
                    await asyncio.sleep(min(5.0, period * errors))
                    continue

                await self.step_cat(data)
                n += 1
                if not faces:
                    self.send(0)
                    if last_present != 0 or n % C.LOG_EVERY == 0:
                        log.info("#%d no face", n)
                    last_present = 0
                else:
                    fx, fy, fw, fh = faces[0][:4]
                    cx = max(-1.0, min(1.0, ((fx + fw / 2) - w / 2) / (w / 2)))
                    cy = max(-1.0, min(1.0, ((fy + fh / 2) - h / 2) / (h / 2)))
                    self.send(1, cx, cy, fw / w)
                    if last_present != 1 or n % C.LOG_EVERY == 0:
                        who = ""
                        if recognize:
                            # Logs say "known"/"unknown" only: names stay out of logs.
                            who = " " + ",".join("known" if lab else "unknown" for lab in labels)
                            who += f" match={score:.2f}" if score is not None else ""
                        log.info("#%d face x=%+.2f y=%+.2f size=%.2f score=%.2f%s",
                                 n, cx, cy, fw / w, faces[0][14], who)
                    last_present = 1

                if recognize:
                    self.faces_now = len(faces)
                    for ev in self.presence.update(labels):
                        log.info("Seen: %s", "stranger" if ev["stranger"] else "known person")
                        await self.fire(ev)
                    await self.publish(self.presence.state())
                    await self.step_learning(faces[:C.MAX_FACES], w, crops, embs)

                dt = time.monotonic() - t0
                if dt < period:
                    await asyncio.sleep(period - dt)

    async def step_learning(self, faces, w, crops, embs) -> None:
        lr = self.learner
        if not lr:
            return
        before = len(lr.crops)
        lr.offer(faces, w, crops, embs)
        if lr.done() or lr.expired():
            self.learner = None
            msg = await asyncio.get_running_loop().run_in_executor(
                self.pool, self.finish_learning, lr, self.threshold())
            log.info("Learning finished: %d samples", len(lr.crops))
            self.presence.clear()
            await self.publish_learning(msg)
            self.published = None
        elif len(lr.crops) != before or lr.note != self.learn_hint:
            self.learn_hint = lr.note
            await self.publish_learning(f"Learning {lr.name}: {len(lr.crops)}/{lr.want}. {lr.note}")


async def main() -> None:
    logging.basicConfig(level=C.LOG_LEVEL, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
    logging.getLogger("aiohttp").setLevel(logging.WARNING)
    missing = [k for k, v in (("EYE_SNAPSHOT_URL", C.EYE_URL), ("BASE_HOST", C.BASE_HOST),
                              ("GLADOS_VISION_TOKEN", C.TOKEN)) if not v]
    if missing:
        log.error("Set %s in the stack's environment variables", ", ".join(missing))
        sys.exit(2)
    v = Vision()
    tasks = [asyncio.create_task(v.run())]
    if v.ha:
        tasks.append(asyncio.create_task(v.ha.run()))
    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
    for t in done:
        t.result()


if __name__ == "__main__":
    asyncio.run(main())
