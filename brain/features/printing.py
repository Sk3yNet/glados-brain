"""Print supervisor: comments on the Voron (Moonraker) and on Obico's
failure detection. Switch: input_boolean.glados_print_supervisor."""

import asyncio
import logging
import re

import aiohttp

from .. import config as C
from .. import lines as L
from ..ha import st

log = logging.getLogger("printing")

IGNORE = (None, "unavailable", "unknown", "")


def part_in(filename: str) -> str:
    f = (filename or "").lower()
    mine = "glados" in f or "plate" in f
    for key, name in L.MY_PARTS:
        if key in f and (mine or key in L.MY_PARTS_ALWAYS):
            return name
    return ""


class PrintSupervisor:
    def __init__(self, ha, body, settings):
        self.ha, self.body, self.s = ha, body, settings
        self.state_eid = f"{C.VORON}_current_print_state"
        self.file_eid = f"{C.VORON}_filename"
        self.progress_eid = f"{C.VORON}_progress"
        self.last: str | None = None
        self.part = ""
        self.half_said = False
        self.obico_alert = False
        self.obico_paused = False
        ha.listen(self.state_eid, self.on_state)
        ha.listen(self.progress_eid, self.on_progress)

    def enabled(self) -> bool:
        return self.s.on("print_supervisor") and self.body.may_chat()

    async def on_state(self, eid, old, new):
        s = st(new)
        if s in IGNORE:
            return  # printer off: remember the last real state
        prev, self.last = self.last or st(old), s
        if prev in IGNORE or prev == s:
            return
        if s == "printing" and prev != "paused":
            self.part = part_in(self.ha.state(self.file_eid))
            self.half_said = False
        if not self.enabled():
            return
        part = self.part
        kw = {"part": part, "Part": part[:1].upper() + part[1:]}
        if s == "printing" and prev != "paused":
            line = L.pick(L.PRINT_START_MINE, **kw) if part else L.pick(L.PRINT_START)
        elif s == "complete":
            line = L.pick(L.PRINT_DONE_MINE, **kw) if part else L.pick(L.PRINT_DONE)
        elif s == "error":
            line = L.pick(L.PRINT_ERROR)
        elif s == "cancelled":
            line = L.pick(L.PRINT_CANCELLED)
        elif s == "paused" and not self.obico_alert:
            line = L.pick(L.PRINT_PAUSED)
        else:
            return
        await self.body.say(line)

    async def on_progress(self, eid, old, new):
        try:
            p = float(st(new))
        except (TypeError, ValueError):
            return
        if self.last != "printing" or self.half_said or not 50 <= p <= 60:
            return
        self.half_said = True
        if self.enabled():
            await self.body.say(L.pick(L.PRINT_HALF))

    # ---------- Obico ----------
    async def run_obico(self):
        if not (C.OBICO_URL and C.OBICO_EMAIL and C.OBICO_PASSWORD):
            log.info("OBICO_URL / OBICO_EMAIL / OBICO_PASSWORD not set: Obico link off")
            await asyncio.Event().wait()
        jar = aiohttp.CookieJar(unsafe=True)
        async with aiohttp.ClientSession(cookie_jar=jar, timeout=aiohttp.ClientTimeout(total=15)) as http:
            logged_in = False
            while True:
                try:
                    if not logged_in:
                        await self._obico_login(http, jar)
                        logged_in = True
                    await self._obico_poll(http)
                except PermissionError as e:
                    log.warning("%s", e)
                    logged_in = False
                    await self._publish(False, 0, False)
                    await asyncio.sleep(300)
                except Exception as e:
                    log.warning("Obico unreachable: %s", e)
                    logged_in = False
                    await self._publish(False, 0, False)
                    await asyncio.sleep(60)
                await asyncio.sleep(C.OBICO_POLL)

    async def _obico_login(self, http, jar):
        url = f"{C.OBICO_URL}/accounts/login/"
        async with http.get(url) as r:
            page = await r.text()
            got = r.status
        m = (re.search(r'name="csrfmiddlewaretoken"\s+value="([^"]+)"', page)
             or re.search(r'value="([^"]+)"\s+name="csrfmiddlewaretoken"', page))
        csrf = m.group(1) if m else next((c.value for c in jar if c.key == "csrftoken"), "")
        data = {"login": C.OBICO_EMAIL, "email": C.OBICO_EMAIL, "password": C.OBICO_PASSWORD,
                "csrfmiddlewaretoken": csrf}
        headers = {"Referer": url, "Origin": C.OBICO_URL, "X-CSRFToken": csrf}
        async with http.post(url, data=data, headers=headers) as r:
            body = await r.text()
            status, final = r.status, str(r.url)
        async with http.get(f"{C.OBICO_URL}/api/v1/printers/", headers={"Accept": "application/json"}) as r:
            ok = r.status == 200 and "json" in r.headers.get("Content-Type", "")
        if not ok:
            errs = re.findall(r'class="[^"]*(?:errorlist|alert)[^"]*"[^>]*>(.*?)</', body, re.S)
            errs = [re.sub(r"<[^>]+>|\s+", " ", e).strip() for e in errs if e.strip()]
            pw = C.OBICO_PASSWORD
            log.warning("Obico login details: login page %s, csrf %s, post %s -> %s, cookies %s, form says %s, "
                        "password as received is %d characters with %d single quotes",
                        got, "found" if csrf else "MISSING", status, final,
                        sorted(c.key for c in jar), errs[:3] or "nothing", len(pw), pw.count("'"))
            raise PermissionError("Obico login failed: check OBICO_EMAIL / OBICO_PASSWORD")
        log.info("Logged in to Obico at %s", C.OBICO_URL)

    async def _obico_poll(self, http):
        async with http.get(f"{C.OBICO_URL}/api/v1/printers/", headers={"Accept": "application/json"}) as r:
            if r.status in (401, 403):
                raise PermissionError(f"Obico said {r.status}; logging in again")
            r.raise_for_status()
            plist = await r.json()
        if isinstance(plist, dict):
            plist = plist.get("results", [])
        pr = next((p for p in plist if not C.OBICO_PRINTER or str(p.get("name", "")).lower() == C.OBICO_PRINTER), None)
        if pr is None:
            await self._publish(False, 0, False)
            return
        flags = ((pr.get("status") or {}).get("state") or {}).get("flags") or {}
        cur = pr.get("current_print") or {}
        alert = bool(cur.get("alerted_at")) and not cur.get("alert_acknowledged_at") and not cur.get("alert_muted_at")
        self.obico_paused = bool(flags.get("paused"))
        await self._publish(bool(pr.get("status")), float(pr.get("normalized_p") or 0), alert)

    async def _publish(self, online: bool, p: float, alert: bool):
        rising = alert and not self.obico_alert
        self.obico_alert = alert
        await self.ha.set_state("binary_sensor.glados_obico_alert", "on" if alert else "off",
                                {"friendly_name": "GLaDOS Obico failure alert", "device_class": "problem"})
        await self.ha.set_state("sensor.glados_obico_failure_risk", round(p * 100),
                                {"friendly_name": "GLaDOS Obico failure risk", "unit_of_measurement": "%",
                                 "icon": "mdi:chart-bell-curve"})
        await self.ha.set_state("binary_sensor.glados_obico_watching", "on" if online else "off",
                                {"friendly_name": "GLaDOS Obico watching", "device_class": "connectivity"})
        if rising and self.enabled():
            await self.body.say(L.pick(L.OBICO_ALERT) + (L.OBICO_PAUSED if self.obico_paused else ""))
