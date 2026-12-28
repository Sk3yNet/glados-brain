"""Boot-up lines: she complains when her base has just been powered on.

Switch: input_boolean.glados_boot_lines.

The base's "Performing" sensor has no value until she first speaks after a
boot, so coming back from unavailable as "unknown" means a real reboot. A
Wi-Fi dropout brings its old value back and stays silent, and so does a
restart of this service (every update restarts it).
"""

import asyncio
import logging
import time

from .. import config as C
from .. import lines as L
from ..ha import st

log = logging.getLogger("bootup")

SETTLE = 5  # seconds for her other entities and speaker to come back
GAP = 600  # a base stuck in a reboot loop shouldn't keep talking


class BootUp:
    def __init__(self, ha, body, settings):
        self.ha, self.body, self.s = ha, body, settings
        self.last: float | None = None
        ha.listen(C.PERFORMING, self.on_base)

    async def on_base(self, eid, old, new):
        if st(old) != "unavailable" or st(new) != "unknown":
            return
        log.info("The base has booted")
        if self.last is not None and time.monotonic() - self.last < GAP:
            return
        await asyncio.sleep(SETTLE)
        if self.s.on("boot_lines") and self.body.may_chat():
            self.last = time.monotonic()
            await self.body.say(L.pick(L.BOOT))
