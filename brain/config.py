"""Settings that come from the environment (the Portainer stack).

Secrets (tokens, passwords) only ever come from here, never from the repo.
Entity ids have defaults that match the GLaDOS lamp's Home Assistant setup; override any of
them in the stack if an entity is renamed.
"""

import os


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


HA_URL = env("HA_URL").rstrip("/")
HA_TOKEN = env("HA_TOKEN")

TZ = env("TZ", "America/New_York")
DATA_DIR = env("DATA_DIR", "/data")
LOG_LEVEL = env("LOG_LEVEL", "INFO")

# --- Her body ---
SPEAKER = env("SPEAKER", "media_player.glados_base_glados_speakers")
TTS_ENTITY = env("TTS_ENTITY", "tts.piper")
TTS_VOICE = env("TTS_VOICE")  # empty = the voice of her Assist pipeline
# Her Assist voice without stage directions (brain/tts_filter.py): a Wyoming
# TTS server on this port (0 = off) that strips [cues] and asks TTS_ENTITY for
# the audio. Pick it as her pipeline's TTS engine in Home Assistant.
TTS_FILTER_PORT = int(env("TTS_FILTER_PORT", "10210"))
TTS_FILTER_NAME = env("TTS_FILTER_NAME", "glados-voice")
TTS_FILTER_LANGUAGE = env("TTS_FILTER_LANGUAGE", "en_US")  # if her pipeline has none
# Her voice comes from this Assist pipeline (name), else the one picked on the
# eye's "Assistant" select, else HA's preferred pipeline.
PIPELINE = env("PIPELINE")
ASSISTANT_SELECT = env("ASSISTANT_SELECT", "select.glados_eye_assistant")
SATELLITE = env("SATELLITE", "assist_satellite.glados_eye_assist_satellite")
PAN = env("PAN", "number.glados_base_glados_pan_servo_control")
NOD = env("NOD", "number.glados_base_glados_nod_servo_control")
MOVE_SPEED = env("MOVE_SPEED", "number.office_glados_base_glados_move_speed")
# Speech motion: the base firmware's ESPHome action that takes a timeline
# (empty = off), and how far ahead of the sound servo moves are sent (ms) to
# make up for the base's smoothing lag.
MOTION_ACTION = env("MOTION_ACTION", "esphome.glados_base_play_motion")
MOTION_LEAD_MS = int(env("MOTION_LEAD_MS", "100"))
LAMP = env("LAMP", "light.glados_base_glados_light")
ROPE = env("ROPE", "light.glados_base_glados_rope")
FACE = env("FACE", "binary_sensor.office_glados_base_glados_sees_face")
PERFORMING = env("PERFORMING", "binary_sensor.office_glados_base_glados_performing")
# Face recognition (glados-vision): who she sees, and the event when someone appears.
SEES = env("SEES", "sensor.glados_sees")
PERSON_SEEN_EVENT = env("PERSON_SEEN_EVENT", "glados_person_seen")
CAT_SEEN_EVENT = env("CAT_SEEN_EVENT", "glados_cat_seen")
# Hooks in the eye firmware: last thing heard, and a switch that makes her
# skip the Assist reply when a routine answers instead.
HEARD = env("HEARD", "sensor.office_glados_eye_heard")
SKIP_REPLY = env("SKIP_REPLY", "switch.office_glados_eye_skip_next_reply")

# Acted replies: the eye's event carrying her reply text, the switch the brain
# turns on to voice a reply itself, and the eye's "wait for the brain" switch.
REPLY_EVENT = env("REPLY_EVENT", "esphome.glados_reply")
BRAIN_REPLY = env("BRAIN_REPLY", "switch.office_glados_eye_brain_voices_reply")
REPLY_VIA_BRAIN = env("REPLY_VIA_BRAIN", "switch.office_glados_eye_replies_through_brain")

# Switches the privacy mode flips (and puts back afterwards).
MUTE_WAKE = env("MUTE_WAKE", "switch.office_glados_eye_mute_wake_word")
CAMERA = env("CAMERA", "switch.office_glados_eye_camera")
FOLLOW_UP = env("FOLLOW_UP", "switch.office_glados_eye_follow_up_listening")
TRACKING = env("TRACKING", "switch.office_glados_base_glados_face_tracking")
REST_NOW = env("REST_NOW", "button.office_glados_base_glados_rest_now")

# --- The house ---
VORON = env("VORON")  # prefix of the Moonraker sensors, e.g. sensor.myprinter; empty = off
# Who she greets: "Name=device_tracker.x,Other=device_tracker.y" (set in the stack).
PEOPLE = [p for p in env("PEOPLE").split(",") if "=" in p]
PEOPLE = [(p.split("=", 1)[0].strip(), p.split("=", 1)[1].strip()) for p in PEOPLE]
WATER = env("WATER")
INK = [e for e in env("INK").split(",") if e.strip()]
# House sensors are all set in the stack; any left empty is simply ignored.
# (on = wet / running / ringing / open). INK is a comma list of % sensors.
LAUNDRY = env("LAUNDRY")
DOORBELL = env("DOORBELL")
DOOR = env("DOOR")

# --- Obico (self-hosted) ---
OBICO_URL = env("OBICO_URL").rstrip("/")
OBICO_EMAIL = env("OBICO_EMAIL")
OBICO_PASSWORD = env("OBICO_PASSWORD")
OBICO_PRINTER = env("OBICO_PRINTER").lower()
OBICO_POLL = float(env("OBICO_POLL", "10"))

# --- Self update (the bootstrap in the stack downloads the code) ---
GITHUB_REPO = env("GITHUB_REPO")
GITHUB_REF = env("GITHUB_REF", "main")
GITHUB_TOKEN = env("GITHUB_TOKEN")
UPDATE_CHECK_MINUTES = float(env("UPDATE_CHECK_MINUTES", "5"))
CODE_SHA = env("BRAIN_CODE_SHA")  # set by the bootstrap
