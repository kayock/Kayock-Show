# Upstream prerequisites and credits

Kayock Show `v0.1.0` was verified around the following exact upstream versions.
No upstream firmware, binaries, wake-word models, source trees or model weights
are included in this repository.

## Core prerequisites

| Upstream | Exact version / commit | Link | Licence / attribution |
|---|---|---|---|
| Echo Dot Assist / hassmic (Gamer92000) | `v2026.12.24.120724-beta`, commit `b4016c4371298fbbaeee1867ddc8322161757c41` | https://github.com/Gamer92000/echo-dot-assist/tree/b4016c4371298fbbaeee1867ddc8322161757c41 | MIT, copyright (c) 2026 Julian Imhof. Full licence and NOTICE in `LICENSES/`. |
| Echo Show 5 `checkers` upstream guide | Same commit | https://github.com/Gamer92000/echo-dot-assist/tree/b4016c4371298fbbaeee1867ddc8322161757c41/devices/checkers | Part of Echo Dot Assist. Requires Echo Show 5 1st gen (2019), model `H23K37`, codename `checkers`, pinned Fire OS 8149/build `0013222532484`. |
| R0rt1z2 unlocking tools (amonet, kaeru, TWRP ports and XDA guides) | Procedure specified by the upstream `checkers` guide | https://github.com/R0rt1z2 | Credit to R0rt1z2; see upstream repositories and XDA thread for licences and instructions. Not redistributed. |
| Home Assistant | 2026.12.3 (tested on Python 3.14.4) | https://www.home-assistant.io/ | Apache-2.0. Not redistributed. |
| LiteLLM integration for Home Assistant | Included in tested Home Assistant 2026.12.3 | https://www.home-assistant.io/integrations/litellm/ | Part of Home Assistant. |
| ESPHome native API | Implemented by `hassmic`; Home Assistant ESPHome integration | https://esphome.io/ | ESPHome licence is MIT plus GPL-3.0 for its C++ runtime; see upstream. Not redistributed. |
| Local STT endpoint | OpenAI-compatible `/v1/audio/transcriptions` (tested with a local proxy/worker) | Your local service | Not included; supply your own endpoint and credentials. |
| Local chat endpoint | OpenAI-compatible `/v1/chat/completions` (tested with local llama.cpp-compatible server) | Your local service | Not included; no model weights are distributed. |
| Local TTS endpoint | OpenAI-compatible `/v1/audio/speech`, model `tts-1`, voice `eve` (WAV and MP3 verified) | Your local service | Not included; no voice models are distributed. |
| Python (gateway, hub, tests) | 3.10+ supported by the code; tested with 3.14.4 | https://www.python.org/ | Standard library only for these components. |

## Optional components

| Component | Version tested / notes | Link | Licence / attribution |
|---|---|---|---|
| Kiosk Satellite | `me.jxl.kiosk_satellite`, 2026.12.36 tested in lab | https://github.com/jxlarrea/kiosk-satellite | CC BY-NC-ND 4.0, copyright (c) 2026 Xavier Larrea. Separate optional app; not redistributed. Do not use commercially or distribute modified copies without permission. |
| Simple Keyboard | `rkr.simplekeyboard.inputmethod` optional on-screen keyboard | https://github.com/rkkr/simple-keyboard | Apache-2.0, Raimondas Rimkus. Not redistributed. |
| Open-Meteo | Weather API endpoint used by the hub | https://open-meteo.com/ | Weather data CC BY 4.0; API service non-commercial free tier and terms apply. **Attribution:** “Weather data by Open-Meteo.com” linked to https://open-meteo.com/ must appear wherever the data is displayed. API source is AGPL-3.0; the API is called as a service and its source is not included here. |
| NWS radar | Default `radar_url` in hub config example | https://www.weather.gov/radar | NWS public information; see https://www.weather.gov/disclaimer. Set your own radar site or URL. |
| Kayock Voice / Fleet Monitor / Command Center | Local lab services; optional compatible endpoints | Not published as part of v0.1.0 | No code, models, tokens or private configuration are included. |
| Command Center homepage | Optional `homepage_url` target for kiosk and hub redirect | Your local dashboard | Not included. |

## Attribution requirements to keep

- Keep the Echo Dot Assist MIT licence and NOTICE with any distribution of the
  native-face patch or other derived material; `LICENSES/` contains both.
- If you display or redistribute Open-Meteo weather data, keep the required
  attribution and link to the licence:
  “Weather data by [Open-Meteo.com](https://open-meteo.com/)”, CC BY 4.0.
- Do not represent Kiosk Satellite as part of Kayock Show or redistribute it
  under this repository's MIT licence; its own CC BY-NC-ND 4.0 terms apply.
- Keep upstream notices for any dependencies you install separately.

## Unlocking and recovery credit

The Echo unlock and recovery route is the work of **R0rt1z2** and the upstream
XDA contributors, as credited in the Echo Dot Assist README: amonet, kamakiri,
saiyaku, the kaeru bootloader payload, and TWRP ports. Without that work the
Echo conversion would not run. Follow the upstream model thread exactly; do
not use automatic installers for unlock steps where the upstream author asks
for a manual procedure.
