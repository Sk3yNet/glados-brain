"""Face greetings: she greets the people she recognises, each by name, and
treats unknown faces as new test subjects. Uses face recognition from the
glados-vision stack (sensor.glados_sees + the glados_person_seen event).

- Someone who just came home (arrival greeting pending) gets that greeting
  the moment their own face is seen, instead of whenever any face shows up.
- A known face back in view after "GLaDOS Face greeting gap" minutes gets a
  line with their name and how long they were gone. The very first time she
  sees someone, she introduces herself.
- A stranger gets a test-subject line, at most once every 10 minutes.
Names come from face recognition (what you typed in Home Assistant).
"""

import json
import logging
import os
import time

from .. import config as C
from .. import lines as L
from .arrival import duration

log = logging.getLogger("faces")


class FaceGreetings:
    def __init__(self, ha, body, settings, arrival):
        self.ha, self.body, self.s, self.arrival = ha, body, settings, arrival
        self.file = os.path.join(C.DATA_DIR, "people_met.json")
        self.met = self._load()
        self.last_stranger = 0.0
        ha.listen_event(C.PERSON_SEEN_EVENT, self.on_seen)

    def _load(self) -> dict:
        try:
            with open(self.file) as f:
                return json.load(f)
        except Exception:
            return {}

    def _save(self):
        try:
            os.makedirs(C.DATA_DIR, exist_ok=True)
            with open(self.file, "w") as f:
                json.dump(self.met, f)
        except Exception as e:
            log.debug("can't save %s: %s", self.file, e)

    async def on_seen(self, data: dict):
        name = (data.get("name") or "").strip()
        away = data.get("away_minutes")
        stranger = bool(data.get("stranger")) or name.lower() == "stranger"
        log.info("Sees %s (out of view %s min)", "a stranger" if stranger else name, away)
        if not stranger:
            pending = self.arrival.pending_name(name)
            if pending:
                await self.arrival.greet(saw_face=True, only=pending)
                self._remember(name)
                return
        if not self.s.on("face_greetings") or not self.body.may_chat():
            return
        if stranger:
            if time.time() - self.last_stranger >= 600:
                self.last_stranger = time.time()
                await self.body.say(L.pick(L.STRANGER))
            return
        first = name.lower() not in self.met
        if first:
            line = L.pick(L.MEET_FIRST, name=name)
        elif away is not None and away >= self.s.num("face_greeting_gap"):
            line = L.pick(L.SEEN_AGAIN, name=name, away=duration(away * 60))
        else:
            return
        self._remember(name)
        await self.body.say(line)

    def _remember(self, name: str):
        rec = self.met.setdefault(name.lower(), {"first": time.time(), "count": 0})
        rec["count"] += 1
        self._save()
