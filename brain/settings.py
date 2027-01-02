"""Her on/off switches and settings, as Home Assistant helpers.

The brain creates any that are missing when it connects, so they show up in
Settings > Devices & services > Helpers (search "GLaDOS") and in HA backups.
Edit or delete them there like any helper; a deleted one comes back with its
default the next time the brain starts.
"""

import logging
import re

from .ha import HomeAssistant

log = logging.getLogger("settings")

# key -> (domain, name, extra config). The entity id is <domain>.glados_<key>.
HELPERS: dict[str, tuple[str, str, dict]] = {
    # Master off switch: no listening, speaking, moving or personality at all.
    "privacy_mode": ("input_boolean", "GLaDOS Privacy mode", {"icon": "mdi:eye-off", "initial": False}),
    # One switch per feature.
    "print_supervisor": ("input_boolean", "GLaDOS Print supervisor", {"icon": "mdi:printer-3d-nozzle-alert", "initial": True}),
    "announcements": ("input_boolean", "GLaDOS Announcements", {"icon": "mdi:bullhorn", "initial": True}),
    "arrival_greeting": ("input_boolean", "GLaDOS Arrival greeting", {"icon": "mdi:home-import-outline", "initial": True}),
    "test_chamber": ("input_boolean", "GLaDOS Test chamber", {"icon": "mdi:flask", "initial": True}),
    "moods": ("input_boolean", "GLaDOS Moods", {"icon": "mdi:emoticon-devil-outline", "initial": True}),
    "idle_mutterings": ("input_boolean", "GLaDOS Idle mutterings", {"icon": "mdi:comment-eye-outline", "initial": True}),
    "sings_still_alive": ("input_boolean", "GLaDOS Sings Still Alive", {"icon": "mdi:music-note", "initial": True}),
    "face_greetings": ("input_boolean", "GLaDOS Face greetings", {"icon": "mdi:face-recognition", "initial": True}),
    # Also switches the cat detector in glados-vision.
    "cat_greetings": ("input_boolean", "GLaDOS Cat greetings", {"icon": "mdi:cat", "initial": True}),
    "cat_name": ("input_text", "GLaDOS Cat name", {"min": 0, "max": 40, "mode": "text", "icon": "mdi:cat"}),
    "cat_greeting_gap": ("input_number", "GLaDOS Cat greeting gap", {"min": 10, "max": 720, "step": 5, "initial": 120, "mode": "box", "unit_of_measurement": "min", "icon": "mdi:cat"}),
    "dramatic_shutdown": ("input_boolean", "GLaDOS Dramatic shutdown", {"icon": "mdi:drama-masks", "initial": True}),
    "reluctant_timer": ("input_boolean", "GLaDOS Reluctant timer", {"icon": "mdi:timer-alert-outline", "initial": True}),
    # She moves with her own voice (needs the base's speech-motion firmware).
    "speech_motion": ("input_boolean", "GLaDOS Speech motion", {"icon": "mdi:account-voice", "initial": True}),
    # Her conversation replies go through the brain: stage directions acted out.
    "acted_replies": ("input_boolean", "GLaDOS Acted replies", {"icon": "mdi:drama-masks", "initial": True}),
    # A complaint when her base has just been powered on.
    "boot_lines": ("input_boolean", "GLaDOS Boot lines", {"icon": "mdi:power", "initial": True}),
    "quiet_hours": ("input_boolean", "GLaDOS Quiet hours", {"icon": "mdi:bell-sleep", "initial": True}),
    # On while a test runs: turn on to start one, off to abort it.
    "test_running": ("input_boolean", "GLaDOS Test running", {"icon": "mdi:flask-outline", "initial": False}),
    "mood": ("input_select", "GLaDOS Mood", {"icon": "mdi:drama-masks",
                                            "options": ["Auto", "Sleepy", "Neutral", "Smug", "Menacing"],
                                            "initial": "Auto"}),
    "quiet_hours_start": ("input_number", "GLaDOS Quiet hours start", {"min": 0, "max": 23, "step": 1, "initial": 22, "mode": "box", "unit_of_measurement": "h", "icon": "mdi:weather-night"}),
    "quiet_hours_end": ("input_number", "GLaDOS Quiet hours end", {"min": 0, "max": 23, "step": 1, "initial": 8, "mode": "box", "unit_of_measurement": "h", "icon": "mdi:weather-sunny"}),
    "muttering_gap": ("input_number", "GLaDOS Muttering gap", {"min": 10, "max": 480, "step": 5, "initial": 45, "mode": "box", "unit_of_measurement": "min", "icon": "mdi:timer-outline"}),
    "test_length": ("input_number", "GLaDOS Test length", {"min": 20, "max": 600, "step": 10, "initial": 60, "mode": "box", "unit_of_measurement": "s", "icon": "mdi:timer-sand"}),
    # Pan position (same units as her Pan control) that faces the front door.
    "front_door_direction": ("input_number", "GLaDOS Front door direction", {"min": -100, "max": 100, "step": 1, "initial": 0, "mode": "slider", "icon": "mdi:door"}),
    "arrival_minimum_away": ("input_number", "GLaDOS Arrival minimum away", {"min": 0, "max": 240, "step": 5, "initial": 15, "mode": "box", "unit_of_measurement": "min", "icon": "mdi:map-marker-distance"}),
    "arrival_greeting_wait": ("input_number", "GLaDOS Arrival greeting wait", {"min": 1, "max": 15, "step": 1, "initial": 3, "mode": "box", "unit_of_measurement": "min", "icon": "mdi:timer-outline"}),
    # A known face that's been out of view at least this long gets a greeting.
    "face_greeting_gap": ("input_number", "GLaDOS Face greeting gap", {"min": 10, "max": 720, "step": 5, "initial": 60, "mode": "box", "unit_of_measurement": "min", "icon": "mdi:account-clock"}),
    # How big her speech moves are: 100 = normal, 0 = still.
    "speech_motion_amount": ("input_number", "GLaDOS Speech motion amount", {"min": 0, "max": 200, "step": 10, "initial": 100, "mode": "slider", "unit_of_measurement": "%", "icon": "mdi:account-voice"}),
    "door_left_open_after": ("input_number", "GLaDOS Door left open after", {"min": 1, "max": 60, "step": 1, "initial": 10, "mode": "box", "unit_of_measurement": "min", "icon": "mdi:door-open"}),
    # Put the song in HA's media folder (Media > Local media > Upload).
    "still_alive_media": ("input_text", "GLaDOS Still Alive media", {"min": 0, "max": 255, "mode": "text", "icon": "mdi:music-box",
                                                                    "initial": "media-source://media_source/local/still_alive.mp3"}),
    # Shows the reluctant timer's countdown; the brain runs it.
    "timer": ("timer", "GLaDOS Timer", {"icon": "mdi:timer-sand"}),
    "sing_still_alive": ("input_button", "GLaDOS Sing Still Alive", {"icon": "mdi:music"}),
    "start_test": ("input_button", "GLaDOS Start test", {"icon": "mdi:flask"}),
    "mutter_now": ("input_button", "GLaDOS Mutter now", {"icon": "mdi:comment-eye-outline"}),
}

DEFAULTS = {k: v[2].get("initial") for k, v in HELPERS.items()}


def entity(key: str) -> str:
    return f"{HELPERS[key][0]}.glados_{key}"


STRAY = [("input_boolean", "glados_privacy_mode_2"), ("input_boolean", "glados_privacy_mode_3"),
         ("input_boolean", "glados_privacy_mode_4"), ("input_boolean", "glados_privacy_mode_5")]


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


class Settings:
    def __init__(self, ha: HomeAssistant):
        self.ha = ha
        ha.on_connect(self.ensure)

    async def ensure(self) -> None:
        by_domain: dict[str, set[str]] = {}
        for domain in {d for d, _, _ in HELPERS.values()}:
            try:
                items = await self.ha.command({"type": f"{domain}/list"})
                by_domain[domain] = {i.get("id") for i in items}
            except Exception as e:
                log.warning("Can't list %s helpers (is HA_TOKEN an admin's?): %s", domain, e)
                by_domain[domain] = None
        # Copies an older brain made by mistake (its id didn't match the name).
        for domain, hid in STRAY:
            if hid in (by_domain.get(domain) or ()):
                try:
                    await self.ha.command({"type": f"{domain}/delete", f"{domain}_id": hid})
                    log.info("Removed duplicate helper %s.%s", domain, hid)
                except Exception as e:
                    log.warning("Couldn't remove duplicate %s.%s: %s", domain, hid, e)
        for key, (domain, name, extra) in HELPERS.items():
            have = by_domain.get(domain)
            # HA makes the id from the name, so check that too: a mismatch would
            # create a new copy on every start.
            if have is None or f"glados_{key}" in have or slug(name) in have or entity(key) in self.ha.states:
                continue
            cfg = {"name": name, **extra}
            if domain == "input_boolean":
                cfg.pop("initial", None)
            if domain == "input_select":
                cfg.pop("initial", None)
            try:
                await self.ha.command({"type": f"{domain}/create", **cfg})
                log.info("Created helper %s", entity(key))
                if domain == "input_boolean" and extra.get("initial"):
                    await self.ha.call("input_boolean.turn_on", target={"entity_id": entity(key)}, quiet=True)
            except Exception as e:
                log.warning("Couldn't create %s: %s", entity(key), e)

    # A missing or unavailable helper falls back to its default.
    def on(self, key: str) -> bool:
        s = self.ha.state(entity(key))
        if s in ("on", "off"):
            return s == "on"
        return bool(DEFAULTS.get(key))

    def num(self, key: str) -> float:
        v = self.ha.num(entity(key))
        return float(DEFAULTS.get(key) or 0) if v is None else v

    def text(self, key: str) -> str:
        s = self.ha.state(entity(key))
        return s if s not in (None, "unknown", "unavailable", "") else str(DEFAULTS.get(key) or "")
