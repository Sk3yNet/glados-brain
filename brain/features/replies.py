"""Acted replies: her conversation answers go through the brain.

The eye fires `esphome.glados_reply` with the reply text as soon as Home
Assistant has it (before the audio is made). The brain claims the reply by
turning on the eye's "Brain voices reply" switch, so the eye doesn't play the
pipeline's own audio, then speaks the line itself: stage directions such as
[lean_in] are stripped and acted out, and the rest gets speech motion.

If the brain is down or doesn't claim a reply within a second or so, the eye
plays the pipeline audio as before. Switch: input_boolean.glados_acted_replies
(also flips the eye's "Replies through brain", so the eye stops waiting).
"""

import logging
import time

from .. import config as C
from ..ha import st

log = logging.getLogger("replies")

CLAIM_DEADLINE = 1.2  # seconds; the eye's own wait is 1.5 s


class ActedReplies:
    def __init__(self, ha, body, settings):
        self.ha, self.body, self.s = ha, body, settings
        ha.listen_event(C.REPLY_EVENT, self.on_reply)
        ha.listen("input_boolean.glados_acted_replies", self.on_switch)
        ha.listen(C.REPLY_VIA_BRAIN, self.on_eye_switch)
        ha.on_connect(self.sync)

    def wanted(self) -> bool:
        return self.s.on("acted_replies") and not self.body.private()

    async def sync(self) -> None:
        """Keep the eye's waiting switch matching ours (the eye restores it after a reboot)."""
        if not self.ha.available(C.REPLY_VIA_BRAIN):
            return
        want = "on" if self.s.on("acted_replies") else "off"
        if self.ha.state(C.REPLY_VIA_BRAIN) != want:
            await self.ha.call(f"switch.turn_{want}", target={"entity_id": C.REPLY_VIA_BRAIN}, quiet=True)

    async def on_switch(self, eid, old, new):
        if st(new) in ("on", "off"):
            await self.sync()

    async def on_eye_switch(self, eid, old, new):
        if st(old) in (None, "unavailable", "unknown") and st(new) in ("on", "off"):
            await self.sync()

    async def on_reply(self, data: dict) -> None:
        text = (data.get("text") or "").strip()
        if not text or not self.wanted():
            return
        # A voice trigger already took this one over (test chamber, song...).
        if self.ha.is_on(C.SKIP_REPLY):
            return
        t0 = time.monotonic()
        if not await self.ha.call("switch.turn_on", target={"entity_id": C.BRAIN_REPLY}, quiet=True):
            return  # the eye will play its own audio
        # The eye waits 1.5 s after its audio is ready; a claim slower than this
        # may have missed it, and speaking too would make her say it twice.
        if time.monotonic() - t0 > CLAIM_DEADLINE:
            log.warning("Claim took %.1f s, letting the eye play this reply", time.monotonic() - t0)
            return
        log.info("Voicing reply: %s", text)
        await self.body.say(text, reply=True)
