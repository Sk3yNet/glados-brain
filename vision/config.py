"""Settings from the stack's environment variables (set them in Portainer).

Addresses and tokens have no defaults on purpose: they belong to the house,
not to this public repo.
"""

import os


def _f(name: str, default: str) -> float:
    return float(os.environ.get(name) or default)


EYE_URL = os.environ.get("EYE_SNAPSHOT_URL", "")
BASE_HOST = os.environ.get("BASE_HOST", "")
BASE_PORT = int(os.environ.get("BASE_PORT") or 18512)
TOKEN = os.environ.get("GLADOS_VISION_TOKEN", "")

HA_URL = os.environ.get("HA_URL", "").rstrip("/")
HA_TOKEN = os.environ.get("HA_TOKEN", "")

FPS = _f("FPS", "4")
SCORE = _f("SCORE_THRESHOLD", "0.7")             # YuNet detection score
MIN_FACE = _f("MIN_FACE_FRACTION", "0.03")       # ignore faces narrower than this
MAX_FACES = int(os.environ.get("MAX_FACES") or 3)  # faces checked per frame
LOG_EVERY = int(os.environ.get("LOG_EVERY") or 20)

# Recognition. Who she sees is decided over the last RECOG_WINDOW frames, so
# one bad frame doesn't rename anyone.
RECOG_WINDOW = int(os.environ.get("RECOG_WINDOW") or 6)
RECOG_HITS = int(os.environ.get("RECOG_HITS") or 3)            # frames to call a name
STRANGER_WINDOW = int(os.environ.get("STRANGER_WINDOW") or 10)
STRANGER_HITS = int(os.environ.get("STRANGER_HITS") or 8)      # frames to call a stranger
MATCH_MARGIN = _f("MATCH_MARGIN", "0.05")                     # best must beat runner-up by this
# A "seen" event (for greetings) fires only after someone was out of view this long.
AWAY_MINUTES = _f("AWAY_MINUTES", "10")

# Cat spotting: one slow look every CAT_EVERY seconds; two hits within
# CAT_WINDOW seconds mean the cat is really there.
CAT_EVERY = _f("CAT_EVERY", "5")
CAT_THRESHOLD = _f("CAT_THRESHOLD", "0.6")
CAT_WINDOW = _f("CAT_WINDOW", "30")
CAT_AWAY_MINUTES = _f("CAT_AWAY_MINUTES", "10")

# Learning a face.
LEARN_SAMPLES = int(os.environ.get("LEARN_SAMPLES") or 15)
LEARN_SECONDS = _f("LEARN_SECONDS", "40")
LEARN_MIN_FACE = _f("LEARN_MIN_FACE_FRACTION", "0.08")

MODEL_DIR = os.environ.get("MODEL_DIR", "/models")
DETECT_MODEL = os.path.join(MODEL_DIR, "face_detection_yunet_2023mar.onnx")
RECOG_MODEL = os.path.join(MODEL_DIR, "face_recognition_sface_2021dec.onnx")
CAT_MODEL = os.path.join(MODEL_DIR, "object_detection_yolox_2022nov.onnx")
# Face photos and face data. A Docker volume on this server; never in git.
DATA_DIR = os.environ.get("DATA_DIR", "/data")
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()
