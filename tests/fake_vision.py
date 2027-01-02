"""Runs the vision service against a fake eye, a fake base and a fake HA.

Run from the repo root, with the three models in ./models (see vision/Dockerfile
for their URLs) and two face
photos plus one of a cat:
    pip install -r vision/requirements.txt
    MODEL_DIR=models python -m tests.fake_vision person_a.jpg person_b.jpg cat.jpg
Person A plays "Alice", person B plays "Bob". Photos stay on your machine.
"""

import asyncio
import os
import shutil
import socket
import sys
import tempfile

import cv2
import numpy as np
from aiohttp import web

from tests import fake_ha as H

FRAME = {"jpg": b""}
HITS = [0]  # snapshots pulled from the eye
UDP: list[str] = []


def face_box(img):
    h, w = img.shape[:2]
    d = cv2.FaceDetectorYN.create(os.path.join(os.environ["MODEL_DIR"], "face_detection_yunet_2023mar.onnx"),
                                  "", (w, h), 0.6, 0.3, 5000)
    _, f = d.detect(img)
    return f[0][:4].astype(int)


def portrait(img):
    """Crop around the face so it fills about a third of a 640x480 frame."""
    x, y, fw, fh = face_box(img)
    cx, cy, s = x + fw // 2, y + fh // 2, int(fw * 1.6)
    pad = cv2.copyMakeBorder(img, s, s, s, s, cv2.BORDER_REPLICATE)
    cy, cx = cy + s, cx + s  # in padded coordinates
    crop = pad[cy - s:cy + s, cx - int(s * 1.33):cx + int(s * 1.33)]
    return cv2.resize(crop, (640, 480))


def variants(img, n, seed):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        a = rng.uniform(-12, 12)
        sc = rng.uniform(0.85, 1.15)
        m = cv2.getRotationMatrix2D((320 + rng.uniform(-40, 40), 240 + rng.uniform(-30, 30)), a, sc)
        v = cv2.warpAffine(img, m, (640, 480), borderMode=cv2.BORDER_REPLICATE)
        v = cv2.convertScaleAbs(v, alpha=rng.uniform(0.75, 1.25), beta=rng.uniform(-25, 25))
        if rng.random() < 0.5:
            v = cv2.flip(v, 1)
        out.append(cv2.imencode(".jpg", v)[1].tobytes())
    return out


async def eye(request):
    HITS[0] += 1
    return web.Response(body=FRAME["jpg"], content_type="image/jpeg")


class Udp(asyncio.DatagramProtocol):
    def datagram_received(self, data, addr):
        UDP.append(data.decode())


async def cycle(frames, stop):
    i = 0
    while not stop.is_set():
        FRAME["jpg"] = frames[i % len(frames)]
        i += 1
        await asyncio.sleep(0.15)


async def main():
    a = portrait(cv2.imread(sys.argv[1]))
    b = portrait(cv2.imread(sys.argv[2]))
    A, B = variants(a, 40, 1), variants(b, 40, 2)
    both = np.hstack([a[:, 160:480], b[:, 160:480]])  # the middle of each portrait
    BOTH = [cv2.imencode(".jpg", both)[1].tobytes()]
    EMPTY = [cv2.imencode(".jpg", np.full((480, 640, 3), 90, np.uint8))[1].tobytes()]

    app = web.Application()
    app.router.add_get("/api/websocket", H.ws_handler)
    app.router.add_post("/api/states/{eid}", H.rest_state)
    app.router.add_get("/eye", eye)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 18124).start()
    loop = asyncio.get_running_loop()
    await loop.create_datagram_endpoint(Udp, local_addr=("127.0.0.1", 18599), family=socket.AF_INET)
    H.STATES["input_boolean.glados_privacy_mode"] = {"entity_id": "input_boolean.glados_privacy_mode", "state": "on", "attributes": {}}

    data = tempfile.mkdtemp()
    os.environ.update(HA_URL="http://127.0.0.1:18124", HA_TOKEN="test", EYE_SNAPSHOT_URL="http://127.0.0.1:18124/eye",
                      BASE_HOST="127.0.0.1", BASE_PORT="18599", GLADOS_VISION_TOKEN="tok", FPS="8",
                      DATA_DIR=data, LEARN_SAMPLES="10", LEARN_SECONDS="25", CAT_EVERY="1", CAT_AWAY_MINUTES="0.05")
    sys.path.insert(0, os.getcwd())
    from vision import __main__ as V

    made = []  # the running Vision, so the test can reach its HA client

    class Vision(V.Vision):
        def __init__(self):
            super().__init__()
            made.append(self)

    V.Vision = Vision

    ok = True

    def check(name, cond):
        nonlocal ok
        ok &= bool(cond)
        print(("PASS " if cond else "FAIL ") + name, flush=True)

    def sees():
        return (H.STATES.get("sensor.glados_sees") or {}).get("state")

    def learning():
        return (H.STATES.get("sensor.glados_face_learning") or {}).get("state", "")

    async def until(cond, secs):
        for _ in range(int(secs * 10)):
            if cond():
                return True
            await asyncio.sleep(0.1)
        return cond()

    async def show(frames):
        nonlocal stop, cyc
        stop.set()
        await cyc
        stop = asyncio.Event()
        cyc = asyncio.create_task(cycle(frames, stop))

    async def press(key):
        await H.set_state(f"input_button.glados_face_{key}", H.now())

    stop = asyncio.Event()
    cyc = asyncio.create_task(cycle(A, stop))
    task = asyncio.create_task(V.main())

    check("helpers created", await until(lambda: "input_button.glados_face_learn" in H.STATES, 10))
    check("recognition switch on", H.STATES["input_boolean.glados_face_recognition"]["state"] == "on")
    await asyncio.sleep(1.5)
    check("started in privacy: camera never touched", HITS[0] == 0)
    privacy = H.STATES.pop("input_boolean.glados_privacy_mode")
    made[0].ha.states.pop("input_boolean.glados_privacy_mode", None)
    await asyncio.sleep(1.5)
    check("privacy setting missing (HA restarting): still private", HITS[0] == 0)
    H.STATES["input_boolean.glados_privacy_mode"] = privacy
    await H.set_state("input_boolean.glados_privacy_mode", "off")
    check("unknown face is a stranger", await until(lambda: sees() == "stranger", 10))
    check("stranger event", any(e[1]["stranger"] for e in H.EVENTS))
    check("tracking packets sent", any(p.startswith("GLV1 tok 1 ") for p in UDP))

    await H.set_state("input_text.glados_face_name", "")
    await press("learn")
    check("learn needs a name", await until(lambda: "name" in learning(), 3))

    await H.set_state("input_text.glados_face_name", "Alice")
    await press("learn")
    check("learned Alice", await until(lambda: learning().startswith("Learned Alice"), 30))
    print("   ", learning())
    check("sees Alice", await until(lambda: sees() == "Alice", 10))
    check("Alice seen event", any(e[1].get("name") == "Alice" for e in H.EVENTS))
    check("photos saved on disk", len([f for f in os.listdir(os.path.join(data, "faces", "alice")) if f.endswith(".jpg")]) >= 5)

    await show(B)
    check("Bob is a stranger before learning", await until(lambda: sees() == "stranger", 10))
    await H.set_state("input_text.glados_face_name", "Bob")
    await press("learn")
    check("learned Bob", await until(lambda: learning().startswith("Learned Bob"), 30))
    print("   ", learning())
    check("sees Bob", await until(lambda: sees() == "Bob", 10))

    await show(BOTH)
    check("sees both", await until(lambda: sees() == "Alice, Bob", 10))
    print("    attributes:", {k: v for k, v in H.STATES["sensor.glados_sees"]["attributes"].items() if k != "last_seen"})

    await show(A)
    await H.set_state("input_text.glados_face_name", "Carol")
    await press("learn")
    check("won't learn Alice as someone else", await until(lambda: learning().startswith("Not saved"), 30))
    print("   ", learning())

    await show(EMPTY)
    check("nobody", await until(lambda: sees() == "nobody", 10))

    await show(A)
    n_events = len(H.EVENTS)
    check("Alice again", await until(lambda: sees() == "Alice", 10))
    check("no repeat greeting within AWAY_MINUTES", len(H.EVENTS) == n_events)

    await H.set_state("input_boolean.glados_face_recognition", "off")
    check("switch off -> sensor off", await until(lambda: sees() == "off", 5))
    UDP.clear()
    await asyncio.sleep(1)
    check("tracking still runs with recognition off", any(p.startswith("GLV1 tok 1 ") for p in UDP))
    await H.set_state("input_boolean.glados_face_recognition", "on")
    check("switch on again", await until(lambda: sees() == "Alice", 10))

    await H.set_state("input_boolean.glados_privacy_mode", "on")
    await asyncio.sleep(1.5)
    UDP.clear()
    await asyncio.sleep(1)
    check("privacy: sensor off", sees() == "off")
    check("privacy: no tracking", not any(p.startswith("GLV1 tok 1 ") for p in UDP))
    await H.set_state("input_boolean.glados_privacy_mode", "off")
    check("privacy off: back", await until(lambda: sees() == "Alice", 10))

    await H.set_state("input_text.glados_face_name", "Bob")
    await press("forget")
    check("forgot Bob", await until(lambda: learning().startswith("Forgot Bob"), 5))
    check("known list updated", await until(
        lambda: H.STATES["sensor.glados_sees"]["attributes"]["known_faces"] == ["Alice"], 5))

    # The cat. Off by default here: nothing creates the brain's switch.
    def cat():
        return (H.STATES.get("sensor.glados_sees_cat") or {}).get("state")

    def cat_events():
        return [e for e in H.EVENTS if e[0] == "glados_cat_seen"]

    CAT = [cv2.imencode(".jpg", cv2.imread(sys.argv[3]))[1].tobytes()]
    await show(CAT)
    await asyncio.sleep(3)
    check("no cat switch: never looks", cat() == "off" and not cat_events() and made[0].cat_detector is None)
    await H.set_state("input_boolean.glados_cat_greetings", "on")
    check("sees the cat", await until(lambda: cat() == "yes", 20))
    check("one cat event", await until(lambda: len(cat_events()) == 1, 3))
    UDP.clear()
    await asyncio.sleep(3)
    check("face tracking isn't held up", len(UDP) >= 12)
    check("cat staying put: no second event", len(cat_events()) == 1)
    await H.set_state("input_boolean.glados_privacy_mode", "on")
    check("privacy: cat sensor off", await until(lambda: cat() == "off", 5))
    await show(A)
    await H.set_state("input_boolean.glados_privacy_mode", "off")
    check("a person isn't a cat", await until(lambda: cat() == "no", 15) and not await until(lambda: cat() == "yes", 5))
    await show(CAT)
    check("cat back: second event", await until(lambda: len(cat_events()) == 2, 20))
    await H.set_state("input_boolean.glados_cat_greetings", "off")
    check("cat switch off", await until(lambda: cat() == "off", 5))

    task.cancel()
    stop.set()
    shutil.rmtree(data, ignore_errors=True)
    print("ALL PASS" if ok else "SOME FAILED")
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    asyncio.run(main())
