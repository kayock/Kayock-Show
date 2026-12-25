# Third-party notices

Kayock Show project code and documentation are licensed under the MIT Licence in `LICENSE`.
The following upstream works are credited and licensed separately.

## Included or adapted material

### Echo Dot Assist / hassmic

- Project: [Gamer92000/echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist)
- Pinned source for this release:
  `b4016c4371298fbbaeee1867ddc8322161757c41` (release `v2026.12.24.120724-beta`)
- Licence: MIT, copyright (c) 2026 Julian Imhof
- Full licence: [`LICENSES/echo-dot-assist-MIT.txt`](LICENSES/echo-dot-assist-MIT.txt)
- Full upstream notice: [`LICENSES/echo-dot-assist-NOTICE.txt`](LICENSES/echo-dot-assist-NOTICE.txt)

`assist/native-face-prototype/face-expression.patch` modifies Echo Dot Assist source files
(`src/ui/face.c`, `src/ui/ui.h`, `tools/uishot.c`) and is therefore a derivative of that MIT
code. No Echo Dot Assist binaries, firmware, fonts, wake-word models, or third-party code
libraries are included. The upstream NOTICE is retained in full for completeness and because
the upstream project documents its own third-party components.

### Native-face prototype renders

The PNG files in `docs/images/native-face/` are host-rendered `uishot` frames of the patched
Echo Dot Assist UI, not Echo screenshots. Rendering used Roboto font files available in the
local build (Roboto is licensed under Apache-2.0; no font files are distributed here).

## Prerequisites and optional services (not redistributed)

These projects are required or useful for a complete installation. Their code, binaries,
models and content are **not** included in this repository.

| Component | Link | Licence / terms | Role |
|---|---|---|---|
| Echo Dot Assist / hassmic | https://github.com/Gamer92000/echo-dot-assist | MIT (see `LICENSES/`) | Echo conversion and local satellite. |
| R0rt1z2 unlocking tools (amonet, kaeru, TWRP ports) | https://github.com/R0rt1z2 | See upstream repositories and XDA guides | Device unlock/recovery; used only by following the Echo Dot Assist guide. |
| Home Assistant | https://www.home-assistant.io/ | Apache-2.0 | Assist pipeline, integrations, templates. |
| ESPHome | https://esphome.io/ | MIT; C++ runtime GPL-3.0 (upstream dual-base licence) | Native API implemented by `hassmic`. |
| LiteLLM integration in Home Assistant | https://www.home-assistant.io/integrations/litellm/ | Part of Home Assistant | Exposes the gateway model aliases to Assist. |
| Kiosk Satellite | https://github.com/jxlarrea/kiosk-satellite | CC BY-NC-ND 4.0, copyright (c) 2026 Xavier Larrea | Optional Android kiosk/homepage app. Non-commercial and no-derivatives terms apply to separate copies. |
| Simple Keyboard | https://github.com/rkkr/simple-keyboard | Apache-2.0 | Optional Android on-screen keyboard for kiosk setup. |
| Open-Meteo | https://open-meteo.com/ | Weather data CC BY 4.0; API software AGPL-3.0 | Optional weather source. Attribution: “Weather data by Open-Meteo.com” linked to https://open-meteo.com/. |
| NWS radar | https://www.weather.gov/radar | NWS public information; see weather.gov/disclaimer | Optional radar image URL. |
| Kayock Voice, local STT/chat services, Fleet Monitor, Command Center | Local/private projects where applicable | Not published as part of v0.1.0 | Optional compatible local endpoints; no models, weights, tokens or code are included. |

## Licence texts for non-included prerequisites

The full licence texts for non-included projects are available at their upstream repositories.
They are not bundled because no code from those projects is distributed in this repository.
