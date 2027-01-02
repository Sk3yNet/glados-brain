"""GLaDOS brain: her personality, running next to Home Assistant.

The ESP32s keep the fast, safety-related jobs (wake word, microphone,
camera, servo motion, lights and speaker). Everything here talks to them
through Home Assistant, so changing a feature never needs a firmware build.
"""

import asyncio
import logging
import signal
import sys

import aiohttp

from . import config as C
from .body import Body
from .features.announce import Announcements
from .features.arrival import Arrival
from .features.bootup import BootUp
from .features.cat import CatGreetings
from .features.faces import FaceGreetings
from .features.moods import Moods
from .features.printing import PrintSupervisor
from .features.replies import ActedReplies
from .features.privacy import Privacy
from .features.routines import Routines
from .features.timer import ReluctantTimer
from .features.voice import VoiceTriggers
from .ha import HomeAssistant
from .settings import Settings
from .tts_filter import TtsFilter

log = logging.getLogger("brain")


async def watch_for_updates():
    """Exit when the GitHub branch moves; the stack restarts us and the
    bootstrap downloads the new code."""
    if not (C.GITHUB_REPO and C.CODE_SHA):
        await asyncio.Event().wait()  # self-update off
    url = f"https://api.github.com/repos/{C.GITHUB_REPO}/commits/{C.GITHUB_REF}"
    headers = {"Accept": "application/vnd.github.sha"}
    if C.GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {C.GITHUB_TOKEN}"
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as http:
        while True:
            await asyncio.sleep(C.UPDATE_CHECK_MINUTES * 60)
            try:
                async with http.get(url, headers=headers) as r:
                    if r.status != 200:
                        log.debug("update check: HTTP %s", r.status)
                        continue
                    sha = (await r.text()).strip()
            except Exception as e:
                log.debug("update check failed: %s", e)
                continue
            if sha and sha != C.CODE_SHA:
                log.info("New code on %s (%s), restarting to load it", C.GITHUB_REF, sha[:7])
                return "update"


async def main():
    logging.basicConfig(level=C.LOG_LEVEL, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
    if not (C.HA_URL and C.HA_TOKEN):
        log.error("HA_URL and HA_TOKEN must both be set")
        sys.exit(2)
    log.info("GLaDOS brain starting (code %s)", (C.CODE_SHA or "local")[:7])
    ha = HomeAssistant(C.HA_URL, C.HA_TOKEN)
    settings = Settings(ha)
    body = Body(ha, settings)
    printing = PrintSupervisor(ha, body, settings)
    Announcements(ha, body, settings)
    arrival = Arrival(ha, body, settings)
    FaceGreetings(ha, body, settings, arrival)
    routines = Routines(ha, body, settings)
    moods = Moods(ha, body, settings)
    timer = ReluctantTimer(ha, body, settings)
    VoiceTriggers(ha, body, settings, routines, timer)
    Privacy(ha, body, settings, routines, timer)
    ActedReplies(ha, body, settings)
    BootUp(ha, body, settings)
    CatGreetings(ha, body, settings)
    voice = TtsFilter(ha, body)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass

    tasks = [asyncio.create_task(c) for c in (ha.run(), printing.run_obico(), moods.run(), voice.run())]
    updater = asyncio.create_task(watch_for_updates())
    stopper = asyncio.create_task(stop.wait())
    done, _ = await asyncio.wait([*tasks, updater, stopper], return_when=asyncio.FIRST_COMPLETED)
    for t in done:
        if t in tasks and t.exception():
            log.error("task crashed", exc_info=t.exception())
    for t in [*tasks, updater, stopper]:
        t.cancel()
    log.info("Stopping")


if __name__ == "__main__":
    asyncio.run(main())
