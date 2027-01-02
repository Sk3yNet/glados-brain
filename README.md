# GLaDOS brain

Personality for a GLaDOS ceiling lamp run by two ESPHome devices (an eye with
camera + mic, a base with servos, lamp, LED rope and speaker). The ESP32s keep
the fast jobs: wake word, microphone, camera, servo motion, lights, speaker.
This service adds everything she *says and decides*, talking to the devices
only through Home Assistant, so changing her never needs a firmware build.

## Features (each has its own switch)

| Feature | Switch | Notes |
|---|---|---|
| Print supervisor | `input_boolean.glados_print_supervisor` | Moonraker states (start, halfway, done, error, cancelled, paused); knows when you print her own parts; Obico failure alerts |
| Announcements | `input_boolean.glados_announcements` | Water leak (ignores quiet hours), laundry done, doorbell, door left open, low printer ink |
| Arrival greeting | `input_boolean.glados_arrival_greeting` | Greets by name with time away, when she sees a face or after a short wait facing the door |
| Test chamber | `input_boolean.glados_test_chamber` | "Start a test" by voice, `input_button.glados_start_test`, or `input_boolean.glados_test_running` |
| Moods | `input_boolean.glados_moods`, `input_select.glados_mood` | Auto by time of day: movement speed, lamp brightness, what she mutters |
| Idle mutterings | `input_boolean.glados_idle_mutterings` | Rare glance + remark when someone's in view |
| Sings Still Alive | `input_boolean.glados_sings_still_alive` | Plays your own audio file (`input_text.glados_still_alive_media`) while she sways and the lights pulse |
| Privacy mode | `input_boolean.glados_privacy_mode` | Master off: turns off the eye's camera, mutes her wake word and speaker, stops follow-up listening and face tracking, rests her, and the brain does nothing. Holds through reboots; turning it off restores everything |
| Face greetings | `input_boolean.glados_face_greetings` + `input_number.glados_face_greeting_gap` | With face recognition (glados-vision): greets people she recognises by name, waits for the right face before an arrival greeting, treats strangers as new test subjects |
| Cat greetings | `input_boolean.glados_cat_greetings` + `input_text.glados_cat_name`, `input_number.glados_cat_greeting_gap` | Needs glados-vision. When a cat walks into view she approves of her favourite test subject and denies being fond of it. It knows "a cat", not which one. Off also stops the detector |
| Dramatic shutdown | `input_boolean.glados_dramatic_shutdown` | A farewell when privacy mode goes on (after her mic is already muted) and an offended line when it goes off |
| Reluctant timer | `input_boolean.glados_reluctant_timer` + `timer.glados_timer` | "Set a timer for 10 minutes", "how much time is left", "cancel the timer", "stop" when it rings. She comments along the way |
| Speech motion | `input_boolean.glados_speech_motion` + `input_number.glados_speech_motion_amount` | She nods on stressed syllables, shifts her head between phrases and her lamp glows with her voice. Needs the base's `play_motion` firmware action; without it she just speaks |
| Acted replies | `input_boolean.glados_acted_replies` | Her conversation answers go through the brain: stage directions the LLM writes (`[lean_in] Oh. It's you.`) are stripped, acted out in time with the words, and the rest gets speech motion. Needs the eye's `glados_reply` event firmware; if the brain is down the eye plays the reply itself after 1.5 s |
| Boot lines | `input_boolean.glados_boot_lines` | A complaint when her base has just been powered on. Not after a Wi-Fi dropout or a restart of this service |
| Quiet hours | `input_boolean.glados_quiet_hours` + start/end numbers | Silences everything she says on her own except the water alert |

The brain creates these helpers in Home Assistant on first start.

## Layout

- `brain/` the service (Python, asyncio, aiohttp). `lines.py` holds everything she says.
- `Dockerfile` + `.github/workflows/image.yml` build the image on every push
  to main and publish it as `ghcr.io/sk3ynet/glados-brain:latest`.
- `docker-compose.yml` the Portainer stack: add it as a Repository stack with
  GitOps updates on. After each build the workflow pins the image tag in the
  compose file, which is the change Portainer's polling redeploys on.
- `tests/fake_ha.py` a fake Home Assistant that runs the brain through every
  feature: `pip install -r requirements.txt && python -m tests.fake_ha`.

Secrets (HA token, Obico login) only live in the stack's environment variables in Portainer.

## Firmware hooks it needs

On the eye: a `Heard` text sensor (the transcript, published on each STT end)
and a `Skip next reply` switch the brain turns on to drop her normal Assist
answer when a voice trigger starts a routine. On the base: a `GLaDOS Move
Speed` number used by moods.

For speech motion the base needs a `play_motion` API action (HA:
`esphome.glados_base_play_motion`, override with `MOTION_ACTION`). Before each
line the brain fetches the same TTS audio `tts.speak` is about to play (one
cache entry), measures its loudness and pauses, and sends a timeline
(`brain/motion.py` documents the format). The base holds it until its speaker
starts and then plays it on its own clock, so network lag can't make the moves
drift. Tune with the base's `GLaDOS Motion Delay` number and `MOTION_LEAD_MS`
(default 100: servo moves go out that much early to make up for smoothing).

Stage directions: any line, hers in `lines.py` or the LLM's, can carry
gestures in square brackets right before the words they go with. They are
never spoken. `brain/gestures.py` holds the 14 gestures and their limits;
`python -c "from brain.gestures import prompt_text; print(prompt_text())"`
prints the paragraph to add to her LLM's instructions.

Her Assist voice (`brain/tts_filter.py`): replies that don't go through the
brain (the Assist chat in the app or browser, or the eye's fallback audio)
would go straight to Piper, which reads the cues aloud. The brain also runs a
Wyoming text-to-speech server on port `TTS_FILTER_PORT` (default 10210,
published by the stack; 0 = off) that strips the cues and gets the audio from
`TTS_ENTITY` (tts.piper) through Home Assistant, same voice and cache. In HA:
Settings > Devices & services > Add integration > Wyoming Protocol, host = the
docker host, port 10210, then pick "glados-voice" as the text-to-speech engine
of her Assist pipeline (same voice). The brain notices and keeps speaking its
own lines through `TTS_ENTITY` directly.

For acted replies the eye fires `esphome.glados_reply` (the reply text) at
TTS start and waits up to 1.5 s for the brain to turn on its `Brain voices
reply` switch before playing the pipeline's own audio. The brain keeps the
eye's `Replies through brain` switch matching `glados_acted_replies`.

## Vision: face tracking and recognition (`vision/`)

A second, CPU-only service (its own image, `ghcr.io/sk3ynet/glados-vision`, and
its own stack, `vision/docker-compose.yml`). Every frame it pulls a snapshot
from the eye, finds faces (OpenCV YuNet) and sends the biggest one's position
to the base over UDP for tracking, with or without Home Assistant. With
`HA_URL`/`HA_TOKEN` set it also recognizes the people she has learned
(OpenCV SFace) and publishes:

| Entity | What |
|---|---|
| `input_boolean.glados_face_recognition` | Recognition on/off. Off = tracking only |
| `sensor.glados_sees` | `Joe`, `Joe, Kelly`, `stranger`, `nobody`, or `off`. Attributes: `people`, `strangers`, `faces`, `known_faces`, `last_seen` |
| event `glados_person_seen` | `{name, stranger, away_minutes}` when someone comes into view after `AWAY_MINUTES` (default 10) out of view; `name` is `stranger` for an unknown face |
| `input_text.glados_face_name` + `input_button.glados_face_learn` / `glados_face_forget` | Teach or forget a face: type the name, stand alone in front of her, press Learn and turn your head slowly for ~20 s |
| `sensor.glados_face_learning` | Learning progress and hints |
| `input_number.glados_face_match_threshold` | How sure she must be to call a name (default 0.42; raise it if she mixes people up) |

Privacy mode (`input_boolean.glados_privacy_mode`) stops it reading the camera at all, for tracking and recognition.
With `HA_URL` set it also waits to read that switch before its first snapshot, and keeps the last known setting while Home Assistant restarts.
Face crops and fingerprints are kept in the stack's `glados_vision_data`
volume on the server; logs say only "known"/"unknown". Test:
`MODEL_DIR=models python -m tests.fake_vision a.jpg b.jpg` (two face photos).
