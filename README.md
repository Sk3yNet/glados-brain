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
| Dramatic shutdown | `input_boolean.glados_dramatic_shutdown` | A farewell when privacy mode goes on (after her mic is already muted) and an offended line when it goes off |
| Reluctant timer | `input_boolean.glados_reluctant_timer` + `timer.glados_timer` | "Set a timer for 10 minutes", "how much time is left", "cancel the timer", "stop" when it rings. She comments along the way |
| Speech motion | `input_boolean.glados_speech_motion` + `input_number.glados_speech_motion_amount` | She nods on stressed syllables, shifts her head between phrases and her lamp glows with her voice. Needs the base's `play_motion` firmware action; without it she just speaks |
| Acted replies | `input_boolean.glados_acted_replies` | Her conversation answers go through the brain: stage directions the LLM writes (`[lean_in] Oh. It's you.`) are stripped, acted out in time with the words, and the rest gets speech motion. Needs the eye's `glados_reply` event firmware; if the brain is down the eye plays the reply itself after 1.5 s |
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

For acted replies the eye fires `esphome.glados_reply` (the reply text) at
TTS start and waits up to 1.5 s for the brain to turn on its `Brain voices
reply` switch before playing the pipeline's own audio. The brain keeps the
eye's `Replies through brain` switch matching `glados_acted_replies`.
