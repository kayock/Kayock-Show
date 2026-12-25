# Verified features versus prototypes

This page separates what was observed on real hardware, what was verified
through local APIs/logs, and what is only a prototype or remains unverified.
Dates are local lab dates (America/Denver); the public release is `v0.1.0`.

## A. Physically verified on the Echo Show 5

Verified on the converted **Echo Show 5 (1st gen, 2019), model H23K37,
codename `checkers`**, running Echo Dot Assist/hassmic:

| Feature | Evidence |
|---|---|
| Device conversion and local satellite | Echo unlocked with the upstream `checkers` procedure and Fire OS 8149/build `0013222532484`; Echo Dot Assist `v2026.12.24.120724-beta` (commit `b4016c4...`) installed; `hassmic` and the native screen UI running on the Echo. |
| Microphone capture and wake detection | Echo `boot.log` showed wake events for physical test runs. |
| Local wake words | Stock `Alexa` and local `Computer` (documented phrase “Hey Computer”) were active; a physical “Hey Computer” run was reported successful. Wake-word files are not included in this repository. |
| Local STT → chat → TTS voice path | Physical question “Which city is the capital of Colorado?” was answered with Denver; “What is the time and date?” was answered with correct local MST time/date. Echo `boot.log` showed wake, transcript and reply; Home Assistant `tts.kayock_voice` updated and the media player returned to idle. |
| Echo speaker playback | Replies were spoken on the Echo speaker in the physical test runs. |
| Native face and light ring (existing upstream behaviour) | The converted release runs the upstream native face/light-band states (idle, listening, thinking, speaking, poke, timers, DND, clock). These were left unchanged by the personality upgrade. |

The physical voice test above was run before the personality-layer validation.
The personality upgrade did not reflash or replace the native renderer, wake
models, or audio pipeline, and the latest validation did not listen again on
the Echo speaker.

## B. Verified locally through APIs and logs

| Feature | Evidence in the lab record |
|---|---|
| Gateway model surface | `/v1/models` returned `bryce-als`, `portable-stt`, `kayock-voice`; `/v1/model/info` returned modes chat, audio_transcription and audio_speech. |
| Offline gateway pipeline | Mock STT → real gateway → mock chat → mock TTS passed (`OFFLINE PIPELINE PASS`); no live service or cloud calls. |
| Live gateway endpoints | Read-only health probes and direct requests returned HTTP 200 for local STT, chat and TTS; speech returned WAV and MP3 bytes through the gateway. |
| Home Assistant LiteLLM path | One Assist conversation call through HA LiteLLM → gateway → local chat returned `action_done` and a normal reply (15.77 s in that lab run). |
| Local sentence triggers bypassing the model | 23 fixed commands (greeting, profiles, power, quiet hours, intensity, status, timers, reminders, grocery, stop) returned `action_done`; gateway chat request count did not increase. |
| Stop commands | `stop`, `be quiet`, `stop talking` returned empty speech; Home Assistant `media_player.media_stop` on the Echo media player returned HTTP 200 with no new HA error. |
| Personality controls | Default state, opt-in profile selection, power off/on, intensity low/medium/high, quiet hours on/off and status text were exercised through HA triggers and the hub. |
| Personality reply cleanup | Unit-level checks covered signature-greeting removal outside greetings, stray giggle removal, a single `Heh,` only for joke requests outside bedtime/quiet hours, and calm refusal for joke requests during bedtime/quiet hours. |
| Direct local chat with persona | Greeting, breakfast suggestion, joke and bedtime/quiet responses were observed through the local gateway; latency varied roughly 3–14.5 s under shared lab load. |
| Quiet-hours logic | Unit logic returned quiet at 22:00 and not quiet at 12:00 for the default 21:00–07:00 window; a live check used a temporary all-day window and was restored to 21:00–07:00. |
| Home Assistant configuration | The tested local configuration passed `hass --script check_config --fail-on-warnings` in the lab. |
| Conversion release preservation | Native renderer files and wake-word state were checked and left unchanged; upstream repository working tree stayed clean. |
| Optional kiosk homepage | Kiosk Satellite/Command Center was configured in the test setup and Command Center answered HTTP 200. Kiosk rendering on the Echo was not re-verified in the v0.1.0 personality validation. |

## C. Prototype or not verified

| Item | Status |
|---|---|
| Native-face expression prototype (`assist/native-face-prototype/`) | **Prototype only.** Patch applies offline; 11 frames and a contact sheet were rendered with host `uishot`, not on the Echo. No ARM build, no installation, no external expression API; core/intent mapping is not implemented. |
| New face expressions on the Echo display | **Not verified.** The prototype patterns (`kayock-curious`, `kayock-delight`, `kayock-surprise`, `kayock-playful`, `kayock-sleepy`) are not sent by the installed `hassmic` core. |
| Camera | **Not verified** and out of scope. |
| Physical wake, audio and touchscreen after the personality upgrade | **Not re-tested** in the latest validation; existing native behaviour was left untouched. |
| Real quiet-hours clock boundary (21:00/07:00) | **Not waited for.** Unit tests cover the boundary; live validation used a temporary all-day window. |
| Profile-specific replies through the actual HA LiteLLM path | Only the default profile was exercised through HA LiteLLM; other profiles were exercised through the gateway and local controls. |
| Smart-home devices beyond the Echo light ring | None existed in the tested setup; only the Echo light ring and local info/messages were in scope. |
| Physical timer/reminder announcements on the Echo speaker | Hub timer, reminder, grocery and alert logic and APIs were tested; separate physical speaker announcements were not the focus of the latest validation. |
| LOOI comparison | **Not measured.** “Exceeds LOOI” was a design goal, not a comparative test. |
| Latency speedup | **No speedup is claimed.** The lab host is shared and timings vary with load. |
| Kiosk Satellite terms | Optional and not redistributed; it is CC BY-NC-ND 4.0 and was not modified by this repository. |

## D. Known limitations of the upstream conversion

- Echo Dot Assist describes itself as vibecoded and unaudited; use is at your
  own risk and can brick the Echo.
- The upstream firewall/lockdown must be kept intact after conversion.
- Wake-word models and firmware remain Amazon's/upstream's and are not
  redistributed here.
- The upstream installer may require a specific Fire OS downgrade and will
  erase user data; back up and read the upstream guide.
