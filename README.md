# Kayock Show

Local-first voice assistant and household companion for an **Echo Show 5 (1st gen, 2019)**
running [Gamer92000's Echo Dot Assist](https://github.com/Gamer92000/echo-dot-assist).
Kayock Show adds a small local Assist gateway, a household hub, a personality layer,
Home Assistant templates, and documentation around the upstream Echo conversion.

- **Supported Echo:** Echo Show 5 (1st gen, 2019), model `H23K37`, codename `checkers`.
- **Verified release:** `v0.1.0` (2026-12-25).
- **Voice data path:** local network only. No Amazon cloud, no telemetry, no hosted API calls for voice.
- **Not included:** Echo firmware, vendor binaries, wake-word models, model weights, audio files,
  private keys, credentials, user records, private backups, or live network configuration.

> **Warning:** Converting an Echo with Echo Dot Assist unlocks the bootloader and modifies the
> system partition. A mistake can brick the device. Follow the upstream guide for your exact model
> and firmware. This repository does not include the converter, firmware images, or recovery tools.

## What is in this repository

| Path | Purpose |
|---|---|
| `assist/assist_gateway.py` | Local OpenAI-compatible gateway for STT, chat and TTS. Exposes aliases `bryce-als`, `portable-stt`, `kayock-voice` to Home Assistant LiteLLM. |
| `assist/personality.py` | Local persona prompt, opt-in profiles (`cooking`, `desk`, `bedtime`, `conversation`), quiet hours, intensity, signature greeting, reply cleanup. |
| `assist/hub/kayock_hub.py` | Household hub: timers, reminders, lists, recipes, weather, radar proxy, device/Fleet status, and voice command endpoints. |
| `assist/hub/recipes.json` | Example recipe data used by the hub. |
| `assist/ha-config/` | Sanitised Home Assistant configuration and automation templates. |
| `assist/native-face-prototype/` | Offline prototype patch for native face expressions. **Not installed** on the Echo. |
| `docs/` | Architecture, installation, rollback, verified-vs-prototype list, prerequisites, security and privacy. |
| `tests/` | Offline unit and API tests using only the Python standard library. |
| `LICENSES/` | Preserved upstream Echo Dot Assist MIT licence and NOTICE. |

Example settings live in `assist/config.example.json` and `assist/hub/config.example.json`.
Copy each to `config.json` and edit all placeholders before use. Runtime configs, state,
secrets and logs are ignored by Git.

## Verified versus prototype

See [`docs/verified-vs-prototype.md`](docs/verified-vs-prototype.md) for the full table.

- **Physically verified on the Echo Show 5:** wake detection, microphone capture, local STT,
  local chat response, local TTS playback through the Echo speaker, and local time/date answers
  using the Echo Dot Assist/hassmic release. Local wake words `Alexa` and `Computer` were tested.
- **Verified locally through APIs and logs:** gateway model aliases and offline pipeline,
  Home Assistant LiteLLM path, local sentence triggers that bypass the chat model, stop commands,
  personality profiles and quiet-hours logic, and hub APIs.
- **Prototype or not verified:** the native-face expression patch (offline host render only, not
  installed), camera, physical wake/audio/touch checks after the personality upgrade, real
  clock-boundary quiet-hours testing, and a LOOI comparison (not measured).

## Quick start (after prerequisites are installed)

Requirements: Python 3.10+ for the gateway, hub and tests (tested with 3.14.4); Home Assistant
2026.12.3 for the tested integration; an Echo Show 5 `checkers` already converted with Echo Dot
Assist. No Python packages are needed for the gateway, hub or tests themselves.

```bash
# 1. Create local configs from the examples and edit them.
cp assist/config.example.json assist/config.json
cp assist/hub/config.example.json assist/hub/config.json

# 2. Start the local services (separate terminals or your service manager).
python3 assist/assist_gateway.py --config assist/config.json
python3 assist/hub/kayock_hub.py

# 3. Run the offline tests (no live services or cloud are called).
python3 assist/test_offline.py
python3 -m unittest discover -s tests -v
```

Full setup, exact upstream prerequisites, Home Assistant integration, and rollback steps:

- [`docs/installation.md`](docs/installation.md)
- [`docs/rollback.md`](docs/rollback.md)
- [`docs/architecture.md`](docs/architecture.md)
- [`docs/upstream-prerequisites.md`](docs/upstream-prerequisites.md)
- [`docs/security-and-privacy.md`](docs/security-and-privacy.md)

## Upstream credit and licences

Kayock Show stands on work by others. Full notices and links are in
[`docs/upstream-prerequisites.md`](docs/upstream-prerequisites.md) and
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

- **[Gamer92000/echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist)** — Echo
  conversion and `hassmic`. Pinned for this release at commit
  `b4016c4371298fbbaeee1867ddc8322161757c41` (release `v2026.12.24.120724-beta`). MIT licence;
  copyright (c) 2026 Julian Imhof. The native-face patch is derived from this source; the full
  MIT licence and upstream NOTICE are retained in `LICENSES/`.
- **Unlocking and recovery work by [R0rt1z2](https://github.com/R0rt1z2)** (amonet, kaeru,
  TWRP ports and XDA guides) is required by the upstream Echo Dot Assist installation. It is not
  redistributed here.
- **[Home Assistant](https://www.home-assistant.io/)** — Apache-2.0. Not redistributed.
- **[ESPHome](https://esphome.io/)** — native API used by `hassmic`; upstream project licence is
  MIT plus GPL-3.0 for its C++ runtime. Not redistributed.
- **[Kiosk Satellite](https://github.com/jxlarrea/kiosk-satellite)** by Xavier Larrea — optional
  Android kiosk app. Licensed CC BY-NC-ND 4.0; not redistributed. Its licence and non-commercial
  terms apply to any separate copy you install.
- **[Simple Keyboard](https://github.com/rkkr/simple-keyboard)** by Raimondas Rimkus — optional
  Android keyboard, Apache-2.0. Not redistributed.
- **[Open-Meteo](https://open-meteo.com/)** — weather data under CC BY 4.0. Weather data by
  [Open-Meteo.com](https://open-meteo.com/). Attribution must be kept wherever its data is shown.
- **NWS radar** — `radar.weather.gov` public radar imagery, optional and user-configurable.

## Remaining limitations in v0.1.0

- The Echo conversion itself is upstream work and remains unaudited/vibecoded by its author;
  read the upstream warning and guides.
- The native face expression prototype is not built for ARM and not installed. The live Echo uses
  the stock `hassmic` face states.
- Physical microphone-to-speaker, wake-word and touchscreen checks were not repeated after the
  personality upgrade; the upgrade did not replace the native renderer or wake models.
- Only the default personality profile was exercised through the actual Home Assistant LiteLLM
  path; other profiles were checked through the gateway and hub controls.
- Quiet hours were verified by unit tests and a temporary all-day window, not by waiting for the
  real 21:00 boundary.
- Only the Echo light ring was available as a smart-home device in the tested setup.
- No latency speedup is claimed; the local stack is shared-host and latency varies with load.
- Camera behavior was not verified and is out of scope.

## Licence

Kayock Show project code and documentation are released under the MIT Licence; see
[`LICENSE`](LICENSE). Upstream components retain their own licences; see
[`LICENSES/`](LICENSES/) and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
