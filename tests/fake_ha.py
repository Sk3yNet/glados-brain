"""A tiny fake Home Assistant (websocket + REST) for exercising the brain.

Run: python -m tests.fake_ha  (from the repo root). It starts the fake,
runs the brain against it, plays a few scenarios and prints what she did.
"""

import asyncio
import json
import os
import re
import sys
from datetime import datetime, timezone

from aiohttp import web

STATES: dict[str, dict] = {}
CLIENTS: list[web.WebSocketResponse] = []
CALLS: list[tuple[str, dict]] = []
HELPERS: dict[str, list[dict]] = {}
EVENTS: list[tuple[str, dict]] = []
# Actions the fake offers beyond the built-ins (the base's speech-motion action).
SERVICES: dict[str, dict] = {"esphome": {"glados_base_play_motion": {}}}
TTS_FETCHES: list[dict] = []


def now():
    return datetime.now(timezone.utc).isoformat()


async def set_state(eid, state, attrs=None):
    old = STATES.get(eid)
    new = {"entity_id": eid, "state": str(state), "attributes": attrs if attrs is not None else (old or {}).get("attributes", {}),
           "last_changed": now(), "last_updated": now()}
    STATES[eid] = new
    for ws in list(CLIENTS):
        try:
            await ws.send_json({"id": ws._sub, "type": "event", "event": {
                "event_type": "state_changed", "data": {"entity_id": eid, "old_state": old, "new_state": new}}})
        except Exception:
            pass


async def fire(event_type, data):
    for ws in list(CLIENTS):
        await ws.send_json({"id": ws._sub, "type": "event", "event": {"event_type": event_type, "data": data}})


async def play(eid, secs):
    await set_state(eid, "playing")
    await asyncio.sleep(secs)
    await set_state(eid, "idle")


async def handle_call(domain, service, data, target):
    eid = (target or {}).get("entity_id") or data.get("entity_id")
    CALLS.append((f"{domain}.{service}", {**data, **({"target": eid} if eid else {})}))
    if domain == "tts" and service == "speak":
        asyncio.create_task(play(data["media_player_entity_id"], 0.3))
    elif domain == "media_player" and service == "play_media":
        if "missing" not in data["media_content_id"]:
            asyncio.create_task(play(eid, 4))
    elif domain == "number":
        await set_state(eid, data["value"])
    elif domain in ("light", "switch", "input_boolean"):
        attrs = dict((STATES.get(eid) or {}).get("attributes", {}))
        if "brightness_pct" in data:
            attrs["brightness"] = round(data["brightness_pct"] * 255 / 100)
        await set_state(eid, "on" if service == "turn_on" else "off", attrs)
    elif domain == "input_button":
        await set_state(eid, now())
    elif domain == "timer":
        await set_state(eid, "active" if service == "start" else "idle")
    elif domain == "media_player" and service == "volume_mute":
        cur = STATES[eid]
        await set_state(eid, cur["state"], {**cur.get("attributes", {}), "is_volume_muted": data["is_volume_muted"]})
    elif domain == "media_player" and service == "media_stop":
        await set_state(eid, "idle", STATES[eid].get("attributes"))


async def ws_handler(request):
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    await ws.send_json({"type": "auth_required"})
    msg = await ws.receive_json()
    if msg.get("access_token") != "test":
        await ws.send_json({"type": "auth_invalid"})
        return ws
    await ws.send_json({"type": "auth_ok"})
    ws._sub = None
    CLIENTS.append(ws)
    async for raw in ws:
        m = json.loads(raw.data)
        t, mid = m["type"], m["id"]
        res = None
        if t == "subscribe_events":
            ws._sub = mid
        elif t == "get_states":
            res = list(STATES.values())
        elif t == "fire_event":
            EVENTS.append((m["event_type"], m.get("event_data", {})))
        elif t == "get_services":
            res = SERVICES
        elif t == "call_service":
            await handle_call(m["domain"], m["service"], m.get("service_data", {}), m.get("target"))
        elif t == "assist_pipeline/pipeline/list":
            res = {"preferred_pipeline": "p1", "pipelines": [
                {"id": "p1", "name": "Home", "tts_engine": "tts.piper", "tts_language": "en_US", "tts_voice": "en_US-lessac-medium"},
                {"id": "p2", "name": "glaDOS", "tts_engine": "tts.piper", "tts_language": "en_US", "tts_voice": "glados"}]}
        elif t.endswith("/list"):
            res = HELPERS.get(t.split("/")[0], [])
        elif t.endswith("/create"):
            domain = t.split("/")[0]
            hid = "glados_" + m["name"].lower().replace("glados ", "").replace(" ", "_")
            HELPERS.setdefault(domain, []).append({"id": hid, **m})
            init = m.get("initial", "unknown")
            if domain == "input_boolean":
                init = "off"
            elif domain == "input_select":
                init = m["options"][0]
            elif domain == "input_button":
                init = "unknown"
            await set_state(f"{domain}.{hid}", init, {"friendly_name": m["name"]})
        await ws.send_json({"id": mid, "type": "result", "success": True, "result": res})
    CLIENTS.remove(ws)
    return ws


async def rest_state(request):
    body = await request.json()
    await set_state(request.match_info["eid"], body["state"], body.get("attributes"))
    return web.json_response({})


def said():
    return [c[1]["message"] for c in CALLS if c[0] == "tts.speak"]


async def rest_tts_get_url(request):
    body = await request.json()
    TTS_FETCHES.append(body)
    return web.json_response({"url": "http://127.0.0.1:18123/api/tts_proxy/abc.wav", "path": "/api/tts_proxy/abc.wav"})


async def rest_tts_proxy(request):
    # Like HA: MP3 unless the request asked for WAV, and Piper's streamed WAV
    # says it has no audio in it (the length wasn't known yet).
    if (TTS_FETCHES[-1].get("options") or {}).get("preferred_format") != "wav":
        return web.Response(body=b"ID3" + bytes(2000), content_type="audio/mpeg")
    from tests.speech_wav import fake_speech
    wav = bytearray(fake_speech())
    wav[4:8], wav[40:44] = (36).to_bytes(4, "little"), bytes(4)
    return web.Response(body=bytes(wav), content_type="audio/wav")


def motions():
    return [c[1]["timeline"] for c in CALLS if c[0] == "esphome.glados_base_play_motion"]


async def main():
    import shutil
    shutil.rmtree("/tmp/brain-data", ignore_errors=True)  # start clean every run
    app = web.Application()
    app.router.add_get("/api/websocket", ws_handler)
    app.router.add_post("/api/states/{eid}", rest_state)
    app.router.add_post("/api/tts_get_url", rest_tts_get_url)
    app.router.add_get("/api/tts_proxy/{name}", rest_tts_proxy)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 18123).start()

    base = {
        "media_player.glados_base_glados_speakers": "idle",
        "assist_satellite.glados_eye_assist_satellite": "idle",
        "number.glados_base_glados_pan_servo_control": "0",
        "number.glados_base_glados_nod_servo_control": "0",
        "number.office_glados_base_glados_move_speed": "15",
        "light.glados_base_glados_light": "on",
        "light.glados_base_glados_rope": "off",
        "binary_sensor.office_glados_base_glados_sees_face": "off",
        "sensor.office_glados_eye_heard": "",
        "switch.office_glados_eye_skip_next_reply": "off",
        "switch.office_glados_eye_brain_voices_reply": "off",
        "switch.office_glados_eye_replies_through_brain": "off",
        "switch.office_glados_eye_mute_wake_word": "off",
        "switch.office_glados_eye_camera": "on",
        "select.glados_eye_assistant": "glaDOS",
        "switch.office_glados_eye_follow_up_listening": "on",
        "switch.office_glados_base_glados_face_tracking": "on",
        "button.office_glados_base_glados_rest_now": "unknown",
        "sensor.myprinter_current_print_state": "standby",
        "sensor.myprinter_filename": "",
        "sensor.myprinter_progress": "0",
        "device_tracker.alice_phone": "home",
        "device_tracker.bob_phone": "home",
        "binary_sensor.leak_sensor": "off",
        "binary_sensor.glados_doorbell": "off",
        "sensor.printer_black_ink": "20",
    }
    for k, v in base.items():
        STATES[k] = {"entity_id": k, "state": v, "attributes": {"brightness": 128} if k.startswith("light.glados_base_glados_light") else {},
                     "last_changed": now(), "last_updated": now()}

    os.environ.update(HA_URL="http://127.0.0.1:18123", HA_TOKEN="test", DATA_DIR="/tmp/brain-data", PEOPLE="Alice=device_tracker.alice_phone,Bob=device_tracker.bob_phone", LOG_LEVEL="INFO", TTS_FILTER_PORT="18210", VORON="sensor.myprinter", WATER="binary_sensor.leak_sensor", INK="sensor.printer_black_ink,sensor.printer_color_ink", LAUNDRY="binary_sensor.glados_laundry", DOORBELL="binary_sensor.glados_doorbell", DOOR="binary_sensor.glados_door")
    sys.path.insert(0, os.getcwd())
    from brain import __main__ as brain_main
    from brain import lines as L
    # Force daytime so quiet hours don't silence the tests.
    brain = asyncio.create_task(brain_main.main())
    await asyncio.sleep(1.5)
    ok = True

    def check(name, cond):
        nonlocal ok
        ok &= bool(cond)
        print(("PASS " if cond else "FAIL ") + name)

    check("helpers created", "input_boolean.glados_print_supervisor" in STATES and STATES["input_boolean.glados_print_supervisor"]["state"] == "on")
    from brain.settings import HELPERS as _H, slug as _slug
    check("helper names give the same ids", all(_slug(n) == "glados_" + k for k, (d, n, e) in _H.items()))
    check("test_running starts off", STATES["input_boolean.glados_test_running"]["state"] == "off")
    # Quiet hours off for the rest of the test.
    await handle_call("input_boolean", "turn_off", {}, {"entity_id": "input_boolean.glados_quiet_hours"})
    await asyncio.sleep(0.2)
    check("mood speed set on connect", any(c[0] == "number.set_value" and c[1]["target"].endswith("move_speed") for c in CALLS))

    # Print supervisor: own part.
    await set_state("sensor.myprinter_filename", "Plate 3 - White - head, arm, pivot back_plate_1.gcode")
    await set_state("sensor.myprinter_current_print_state", "printing")
    await asyncio.sleep(1)
    check("print start (her head)", any("my new head" in s for s in said()))
    await set_state("sensor.myprinter_progress", "51")
    await asyncio.sleep(1)
    check("halfway", any(s in L.PRINT_HALF for s in said()))
    await set_state("sensor.myprinter_current_print_state", "unavailable")
    await set_state("sensor.myprinter_current_print_state", "complete")
    await asyncio.sleep(1)
    check("complete (capitalised part)", any(s.startswith(("That's my new head", "My new head")) for s in said()))

    # Switch off -> silent.
    n = len(said())
    await handle_call("input_boolean", "turn_off", {}, {"entity_id": "input_boolean.glados_print_supervisor"})
    await set_state("sensor.myprinter_current_print_state", "printing")
    await asyncio.sleep(0.8)
    check("switch off silences printing", len(said()) == n)

    # Water + ink + doorbell.
    await set_state("binary_sensor.leak_sensor", "on")
    await set_state("sensor.printer_black_ink", "10")
    await set_state("binary_sensor.glados_doorbell", "on")
    await asyncio.sleep(2)
    check("water", any(s in L.WATER for s in said()))
    check("ink", any(s in L.INK_LOW for s in said()))
    check("doorbell", any(s in L.DOORBELL for s in said()))

    # Arrival: Alice away (leave, then come home), face triggers greeting.
    await set_state("device_tracker.alice_phone", "not_home")
    await asyncio.sleep(0.3)
    import brain.features.arrival as A  # noqa
    import json as _j
    with open("/tmp/brain-data/left_home.json") as f:
        left = _j.load(f)
    left["Alice"] -= 3 * 3600 + 120
    with open("/tmp/brain-data/left_home.json", "w") as f:
        _j.dump(left, f)
    # Reach into the running feature to use the edited time.
    for obj in [o for o in __import__("gc").get_objects() if isinstance(o, A.Arrival)]:
        obj.left = left
    await set_state("device_tracker.alice_phone", "home")
    await set_state("binary_sensor.office_glados_base_glados_sees_face", "on")
    await asyncio.sleep(1)
    check("arrival greeting with time", any("Alice" in s and "3 hours and 2 minutes" in s for s in said()))

    # Voice trigger: sing.
    await set_state("sensor.office_glados_eye_heard", "Can you sing Still Alive?")
    await asyncio.sleep(1.5)
    check("skip reply on trigger", STATES["switch.office_glados_eye_skip_next_reply"]["state"] == "on")
    check("song played", any(c[0] == "media_player.play_media" for c in CALLS))
    await asyncio.sleep(6)
    check("lamp restored after song", STATES["light.glados_base_glados_light"]["state"] == "on"
          and STATES["light.glados_base_glados_light"]["attributes"].get("brightness") in (127, 128, 130))
    check("rope restored after song", STATES["light.glados_base_glados_rope"]["state"] == "off")

    # Test chamber: start via button, abort via switch.
    await set_state("input_number.glados_test_length", "20")
    await set_state("input_button.glados_start_test", now())
    await asyncio.sleep(1.5)
    check("test running", STATES["input_boolean.glados_test_running"]["state"] == "on")
    check("test intro", any(s.startswith(("Welcome to the test chamber", "Test subject")) for s in said()))
    await handle_call("input_boolean", "turn_off", {}, {"entity_id": "input_boolean.glados_test_running"})
    await asyncio.sleep(1.5)
    check("test aborted", any(s in L.TEST_ABORT for s in said()))

    # Full test run.
    await handle_call("input_boolean", "turn_on", {}, {"entity_id": "input_boolean.glados_test_running"})
    await asyncio.sleep(23)
    check("test verdict", any(s in L.TEST_PASS + L.TEST_FAIL for s in said()))
    check("test switch off after", STATES["input_boolean.glados_test_running"]["state"] == "off")

    # Mutter button.
    await set_state("input_button.glados_mutter_now", now())
    await asyncio.sleep(3)
    from brain.gestures import name_of, split_cues
    mutters = sum(L.MUTTER.values(), [])
    check("mutter", any(split_cues(m)[0] in said() for m in mutters))
    L._unsaid.clear()  # start every list on a fresh round
    ok_round = ok_row = True
    for ls in L.MUTTER.values():
        said_lines = [L.pick(ls) for _ in range(len(ls) * 50)]
        ok_round &= all(len(set(said_lines[i:i + len(ls)])) == len(ls) for i in range(0, len(said_lines), len(ls)))
        ok_row &= all(a != b for a, b in zip(said_lines, said_lines[1:]))
    check("every mutter used before any repeats", ok_round)
    check("no mutter twice in a row", ok_row)
    check("mutter gestures all exist", all(name_of(c) for m in mutters for c in re.findall(r"\[(.*?)\]", m)))

    # Face greetings.
    STATES["sensor.glados_sees"] = {"entity_id": "sensor.glados_sees", "state": "nobody", "attributes": {}}
    n = len(said())
    await fire("glados_person_seen", {"name": "Alice", "stranger": False, "away_minutes": None})
    await asyncio.sleep(1)
    check("first meeting by name", any("Alice" in s for s in said()[n:]) and any(s.format(name="Alice") in said()[n:] for s in L.MEET_FIRST))
    n = len(said())
    await fire("glados_person_seen", {"name": "Alice", "stranger": False, "away_minutes": 15})
    await asyncio.sleep(1)
    check("no greeting after a short absence", len(said()) == n)
    await fire("glados_person_seen", {"name": "Alice", "stranger": False, "away_minutes": 125})
    await asyncio.sleep(1)
    check("seen again with time", any("Alice" in s and "2 hours and 5 minutes" in s for s in said()[n:]))
    n = len(said())
    await fire("glados_person_seen", {"name": "stranger", "stranger": True, "away_minutes": None})
    await asyncio.sleep(1)
    check("stranger is a test subject", any(s in L.STRANGER for s in said()[n:]))
    # Bob comes home: the greeting waits for Bob's own face.
    await set_state("device_tracker.bob_phone", "not_home")
    await asyncio.sleep(0.3)
    import json as _j
    p = "/tmp/brain-data/left_home.json"
    d = _j.load(open(p)); d["Bob"] -= 3600; _j.dump(d, open(p, "w"))
    await set_state("device_tracker.bob_phone", "home")
    await asyncio.sleep(0.5)
    n = len(said())
    await set_state("binary_sensor.office_glados_base_glados_sees_face", "on")
    await asyncio.sleep(1)
    check("arrival waits for the right face", len(said()) == n)
    await fire("glados_person_seen", {"name": "Bob", "stranger": False, "away_minutes": 60})
    await asyncio.sleep(1)
    check("arrival greeting on Bob's face", any("Bob" in s for s in said()[n:]))
    await set_state("binary_sensor.office_glados_base_glados_sees_face", "off")
    STATES.pop("sensor.glados_sees")

    # Voice matches her pipeline.
    speaks = [c for c in CALLS if c[0] == "tts.speak"]
    check("speaks with the glaDOS pipeline voice", speaks and all(c[1].get("options", {}).get("voice") == "glados" and c[1].get("language") == "en_US" for c in speaks))

    # Speech motion: a timeline goes to the base just before each line.
    from brain import motion as M
    check("speech motion helpers created", STATES.get("input_boolean.glados_speech_motion", {}).get("state") == "on"
          and "input_number.glados_speech_motion_amount" in STATES)
    check("timeline sent with speech", len(motions()) > 0)
    order = [c[0] for c in CALLS if c[0] in ("tts.speak", "esphome.glados_base_play_motion")]
    check("timeline goes before its line", order and order[0] == "esphome.glados_base_play_motion"
          and all(order[i] == "tts.speak" for i in range(1, len(order), 2)))
    check("audio fetched with the same voice", TTS_FETCHES and all(f.get("options", {}).get("voice") == "glados" and f["engine_id"] == "tts.piper" for f in TTS_FETCHES))
    tl = M.parse(motions()[-1])
    times = [e[0] for e in tl.events]
    check("timeline sorted and within limits", times == sorted(times) and len(tl.events) <= M.MAX_EVENTS
          and len(motions()[-1]) <= M.MAX_CHARS and all(abs(v) <= M.LIMITS.get(c.lower(), 100) for _, c, v in tl.events if c != "l"))
    check("timeline nods and moves the lamp", {"n", "p", "l"} <= {c for _, c, _ in tl.events} and tl.duration_ms > 4000)
    n_m, n = len(motions()), len(said())
    await handle_call("input_boolean", "turn_off", {}, {"entity_id": "input_boolean.glados_speech_motion"})
    await set_state("input_button.glados_mutter_now", now())
    await asyncio.sleep(3)
    check("speech motion switch off: speaks, no timeline", len(said()) > n and len(motions()) == n_m)
    await handle_call("input_boolean", "turn_on", {}, {"entity_id": "input_boolean.glados_speech_motion"})
    # Base firmware without the action: she still speaks, nothing is fetched.
    SERVICES.pop("esphome")
    import gc
    for b in [o for o in gc.get_objects() if isinstance(o, M.SpeechMotion)]:
        b._supported = None
    n_f, n = len(TTS_FETCHES), len(said())
    await set_state("input_button.glados_mutter_now", now())
    await asyncio.sleep(3)
    check("old base firmware: speaks without motion", len(said()) > n and len(TTS_FETCHES) == n_f)
    SERVICES["esphome"] = {"glados_base_play_motion": {}}
    for b in [o for o in gc.get_objects() if isinstance(o, M.SpeechMotion)]:
        b._supported = None

    # The cat: once by name, then not again within the gap, and nothing when off.
    names = lambda ls, **k: {split_cues(x.format(**k))[0] for x in ls}  # noqa: E731
    n = len(said())
    await fire("glados_cat_seen", {"away_minutes": None})
    await asyncio.sleep(2)
    check("meets the cat", len(names(L.CAT_FIRST, cat="the cat", Cat="The cat", you="cat") & set(said()[n:])) == 1)
    n = len(said())
    await fire("glados_cat_seen", {"away_minutes": 20})
    await asyncio.sleep(1)
    check("no cat line within the gap", len(said()) == n)
    import gc as _gc
    from brain.features.cat import CatGreetings
    cat_feature = next(o for o in _gc.get_objects() if isinstance(o, CatGreetings))
    cat_feature.last -= 3 * 3600
    await set_state("input_text.glados_cat_name", "Turret")
    await fire("glados_cat_seen", {"away_minutes": 180})
    await asyncio.sleep(2)
    check("greets the cat by name", len(names(L.CAT, cat="Turret", Cat="Turret", you="Turret") & set(said()[n:])) == 1)
    cat_feature.last -= 3 * 3600
    n = len(said())
    await handle_call("input_boolean", "turn_off", {}, {"entity_id": "input_boolean.glados_cat_greetings"})
    await fire("glados_cat_seen", {"away_minutes": 180})
    await asyncio.sleep(1)
    check("cat switch off: silent", len(said()) == n)
    check("cat gestures all exist", all(name_of(c) for b in L.CAT + L.CAT_FIRST for c in re.findall(r"\[(.*?)\]", b)))

    # WAV headers as HA sends them: real sizes, unknown as 0, unknown as 4 GB.
    from tests.speech_wav import fake_speech
    wav = fake_speech()
    want = M.from_wav(wav, seed=1).encode()
    check("streamed WAV headers give the same motion", len(want) > 100 and all(
        M.from_wav(wav[:4] + r + wav[8:40] + d + wav[44:], seed=1).encode() == want
        for r, d in (((36).to_bytes(4, "little"), bytes(4)), (b"\xff" * 4, b"\xff" * 4))))

    # Boot-up lines: a reboot, not a Wi-Fi dropout.
    boot = {split_cues(b)[0] for b in L.BOOT}
    perf = "binary_sensor.office_glados_base_glados_performing"
    for back, expect in (("off", 0), ("unknown", 1), ("unknown", 1)):
        await set_state(perf, "unavailable")
        await asyncio.sleep(0.2)
        await set_state(perf, back)
        await asyncio.sleep(8)
        check(f"boot line count after coming back {back}", len([s for s in said() if s in boot]) == expect)
    check("boot gestures all exist", all(name_of(c) for b in L.BOOT for c in re.findall(r"\[(.*?)\]", b)))

    # Stage directions: split, timed, never spoken.
    from brain import gestures as G
    clean, cues = G.split_cues("[lean_in] Oh. It's you. *sighs* I had hoped [dance] for someone [Look Away] else.")
    check("cues stripped from the line", clean == "Oh. It's you. I had hoped for someone else.")
    check("known cues kept, unknown dropped", [n for _, n in cues] == ["lean_in", "sigh", "look_away"])
    check("every gesture stays within its limits", all(abs(v) <= G.LIMITS.get(c, 100) for g in G.GESTURES.values() for _, c, v in g.frames))

    # Acted replies: the eye's reply event goes through the brain.
    check("eye told to wait for the brain", STATES["switch.office_glados_eye_replies_through_brain"]["state"] == "on")
    await set_state("switch.office_glados_eye_skip_next_reply", "off")  # the eye resets it on each listen
    n, n_m = len(said()), len(motions())
    await fire("esphome.glados_reply", {"text": "[look_away] Your lights are on. You're welcome."})
    await asyncio.sleep(2)
    check("reply claimed from the eye", STATES["switch.office_glados_eye_brain_voices_reply"]["state"] == "on")
    check("reply spoken without its cue", said()[n:] == ["Your lights are on. You're welcome."])
    tl = M.parse(motions()[-1]) if len(motions()) > n_m else None
    check("reply timeline has the gesture", tl is not None and any(c == "p" and abs(v) >= 30 for _, c, v in tl.events))
    await set_state("switch.office_glados_eye_brain_voices_reply", "off")
    # A voice trigger owns this reply: the brain leaves it alone.
    await set_state("switch.office_glados_eye_skip_next_reply", "on")
    n = len(said())
    await fire("esphome.glados_reply", {"text": "Fine."})
    await asyncio.sleep(1)
    check("skipped reply not voiced", len(said()) == n and STATES["switch.office_glados_eye_brain_voices_reply"]["state"] == "off")
    await set_state("switch.office_glados_eye_skip_next_reply", "off")
    # Switch off: the eye stops waiting and the brain ignores replies.
    await handle_call("input_boolean", "turn_off", {}, {"entity_id": "input_boolean.glados_acted_replies"})
    await asyncio.sleep(0.5)
    await fire("esphome.glados_reply", {"text": "Fine."})
    await asyncio.sleep(1)
    check("acted replies off: eye plays its own", STATES["switch.office_glados_eye_replies_through_brain"]["state"] == "off" and len(said()) == n)
    await handle_call("input_boolean", "turn_on", {}, {"entity_id": "input_boolean.glados_acted_replies"})
    await asyncio.sleep(0.5)
    # The Assist voice (Wyoming TTS filter): cues never reach Piper.
    from wyoming.client import AsyncTcpClient
    from wyoming.info import Describe, Info
    from wyoming.tts import Synthesize, SynthesizeVoice
    from wyoming.audio import AudioChunk, AudioStart, AudioStop
    async with AsyncTcpClient("127.0.0.1", 18210) as cli:
        await cli.write_event(Describe().event())
        info = Info.from_event(await cli.read_event())
        check("filter voice describes itself", info.tts and info.tts[0].name == "glados-voice" and not info.tts[0].supports_synthesize_streaming)
        await cli.write_event(Synthesize(text="[slow_nod] Fine. *sighs* I'll do it. [eye_roll]", voice=SynthesizeVoice(name="glados")).event())
        got, audio = [], 0
        while True:
            ev = await asyncio.wait_for(cli.read_event(), 5)
            got.append(ev.type)
            if AudioChunk.is_type(ev.type):
                audio += len(AudioChunk.from_event(ev).audio)
            if AudioStop.is_type(ev.type) or ev.type == "error":
                break
    check("filter asked HA's Piper without the cues", TTS_FETCHES[-1]["message"] == "Fine. I'll do it." and TTS_FETCHES[-1]["engine_id"] == "tts.piper")
    check("filter kept the pipeline's voice", TTS_FETCHES[-1]["options"].get("voice") == "glados")
    check("filter streamed the audio", got[0] == "audio-start" and got[-1] == "audio-stop" and audio > 1000)

    # Her own lines with stage directions.
    check("tagged lines exist", any("[" in x for x in L.PRINT_START + L.TIMER_NAG))

    # Reluctant timer.
    import brain.features.timer as T
    check("parse 5 minutes", T.parse_duration("set a timer for 5 minutes") == 300)
    check("parse words", T.parse_duration("set a timer for twenty five minutes") == 1500)
    check("parse hour and a half", T.parse_duration("timer for an hour and a half") == 5400)
    check("parse 90 seconds", T.parse_duration("90 second timer") == 90)
    n = len(said())
    await set_state("sensor.office_glados_eye_heard", "")
    await set_state("sensor.office_glados_eye_heard", "Set a timer for 3 seconds.")
    await asyncio.sleep(1)
    check("timer started", any("3 seconds" in s for s in said()[n:]) and STATES["timer.glados_timer"]["state"] == "active")
    await asyncio.sleep(3)
    check("timer rings", any(s in L.TIMER_END for s in said()[n:]))
    await set_state("sensor.office_glados_eye_heard", "")
    await set_state("sensor.office_glados_eye_heard", "Okay stop.")
    await asyncio.sleep(1)
    check("timer stopped by voice", any(s in L.TIMER_STOPPED for s in said()[n:]))
    await set_state("sensor.office_glados_eye_heard", "")
    await set_state("sensor.office_glados_eye_heard", "Set a 10 minute timer")
    await asyncio.sleep(0.5)
    await set_state("sensor.office_glados_eye_heard", "")
    await set_state("sensor.office_glados_eye_heard", "How much time is left?")
    await asyncio.sleep(0.5)
    check("time left", any(s.startswith(("9 minutes", "There's 9 minutes")) or "9 minutes and" in s for s in said()[n:]))

    # Privacy mode (with dramatic shutdown).
    await handle_call("input_boolean", "turn_on", {}, {"entity_id": "input_boolean.glados_privacy_mode"})
    await asyncio.sleep(1)
    check("privacy mutes wake word", STATES["switch.office_glados_eye_mute_wake_word"]["state"] == "on")
    check("privacy stops follow-up", STATES["switch.office_glados_eye_follow_up_listening"]["state"] == "off")
    check("privacy turns the camera off", STATES["switch.office_glados_eye_camera"]["state"] == "off")
    check("privacy stops tracking", STATES["switch.office_glados_base_glados_face_tracking"]["state"] == "off")
    check("privacy mutes speaker", STATES["media_player.glados_base_glados_speakers"]["attributes"].get("is_volume_muted") is True)
    check("privacy rests her", any(c[0] == "button.press" for c in CALLS))
    n = len(said())
    await set_state("binary_sensor.leak_sensor", "off"); await asyncio.sleep(0.2)
    await set_state("binary_sensor.leak_sensor", "on")
    await set_state("input_button.glados_mutter_now", now())
    await handle_call("input_boolean", "turn_on", {}, {"entity_id": "input_boolean.glados_test_running"})
    await asyncio.sleep(3)
    check("privacy: silent", len(said()) == n)
    check("privacy cancels timer", STATES["timer.glados_timer"]["state"] == "idle")
    check("privacy: no test", STATES["input_boolean.glados_test_running"]["state"] == "off")
    # Base reboots and comes back with tracking on.
    await set_state("switch.office_glados_base_glados_face_tracking", "unavailable")
    await asyncio.sleep(0.2)
    await set_state("switch.office_glados_base_glados_face_tracking", "on")
    await asyncio.sleep(1)
    check("privacy holds after reboot", STATES["switch.office_glados_base_glados_face_tracking"]["state"] == "off")
    await handle_call("input_boolean", "turn_off", {}, {"entity_id": "input_boolean.glados_privacy_mode"})
    await asyncio.sleep(1)
    check("privacy off restores wake word", STATES["switch.office_glados_eye_mute_wake_word"]["state"] == "off")
    check("privacy off restores follow-up", STATES["switch.office_glados_eye_follow_up_listening"]["state"] == "on")
    check("privacy off turns the camera on", STATES["switch.office_glados_eye_camera"]["state"] == "on")
    check("privacy off restores tracking", STATES["switch.office_glados_base_glados_face_tracking"]["state"] == "on")
    check("privacy off unmutes", STATES["media_player.glados_base_glados_speakers"]["attributes"].get("is_volume_muted") is False)
    await asyncio.sleep(2)
    check("farewell said", any(s in L.SHUTDOWN for s in said()))
    check("offended on wake", any(s in L.WAKE_OFFENDED for s in said()))

    check("nothing she said had a stage direction in it", not any("[" in x or "*" in x for x in said()))

    print("\nShe said:")
    for s in said():
        print(" -", s)
    brain.cancel()
    await runner.cleanup()
    print("\nALL PASS" if ok else "\nSOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    asyncio.run(main())
