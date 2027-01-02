"""The cat: a viable test subject, and absolutely not someone she is fond of.

Switch: input_boolean.glados_cat_greetings. It also turns the cat detector in
glados-vision on and off. That service fires glados_cat_seen when a cat comes
into view; she remarks on it at most once per "GLaDOS Cat greeting gap".
"GLaDOS Cat name" is what she calls it (blank = "the cat").
"""

import json
import logging
import os
import time

from .. import config as C
from .. import lines as L

log = logging.getLogger("cat")


class CatGreetings:
    def __init__(self, ha, body, settings):
        self.ha, self.body, self.s = ha, body, settings
        self.file = os.path.join(C.DATA_DIR, "cat.json")
        try:
            with open(self.file) as f:
                self.last = float(json.load(f)["greeted"])
        except Exception:
            self.last = None  # never met
        ha.listen_event(C.CAT_SEEN_EVENT, self.on_seen)

    async def on_seen(self, data: dict):
        log.info("Sees the cat (out of view %s min)", data.get("away_minutes"))
        if not self.s.on("cat_greetings") or not self.body.may_chat():
            return
        if self.last is not None and time.time() - self.last < self.s.num("cat_greeting_gap") * 60:
            return
        lines = L.CAT_FIRST if self.last is None else L.CAT
        self.last = time.time()
        try:
            os.makedirs(C.DATA_DIR, exist_ok=True)
            with open(self.file, "w") as f:
                json.dump({"greeted": self.last}, f)
        except OSError as e:
            log.debug("can't save %s: %s", self.file, e)
        name = self.s.text("cat_name").strip()
        cat = name or "the cat"
        await self.body.say(L.pick(lines, cat=cat, Cat=cat[0].upper() + cat[1:], you=name or "cat"))
