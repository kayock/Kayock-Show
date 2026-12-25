# Installation

This guide installs the Kayock Show `v0.1.0` software layer around an Echo that
already runs [Gamer92000's Echo Dot Assist](https://github.com/Gamer92000/echo-dot-assist).
It does **not** include or replace the Echo converter. Read the upstream guide
for your model and firmware before touching the Echo.

Placeholders in templates:

- `192.0.2.10` is a documentation IP; replace it with your Home Assistant host's
  LAN address.
- `127.0.0.1` means the service runs on the same host; change it only if your
  setup separates Home Assistant, gateway and hub across hosts.
- `/etc/kayock-show/...` is an example location for secrets; keep it outside
  this repository with mode `600` and the service user as owner.
- `echo_show_5_...` entity IDs are placeholders; replace them with your actual
  Home Assistant entity IDs.
- `bryce-als`, `portable-stt` and `kayock-voice` are the gateway model aliases
  kept for compatibility with the verified release; they are not model
  downloads.

## 1. Exact upstream prerequisites

| Component | Verified version for v0.1.0 | Notes |
|---|---|---|
| Echo hardware | Echo Show 5 (1st gen, 2019), model `H23K37`, codename `checkers` | Other models are supported upstream but were not verified for this release. |
| Echo firmware | Pinned Fire OS 8149 / build `0013222532484` as required by the upstream guide | A downgrade from newer stock firmware may be required by the upstream installer. Back up first; never write bootloader partitions. |
| Echo Dot Assist (`hassmic`) | Commit `b4016c4371298fbbaeee1867ddc8322161757c41`, release `v2026.12.24.120724-beta` | Install from the upstream release/guide; no upstream source, binaries, firmware or wake-word models are in this repository. |
| Device unlock/recovery | R0rt1z2 amonet/kaeru/TWRP procedure and XDA thread referenced by the upstream guide | Use the exact procedure for `checkers`; not included here. |
| Home Assistant | 2026.12.3, tested on Python 3.14.4 | Use Home Assistant's supported Python for your version. LiteLLM and ESPHome integrations are configured in the UI. |
| Local STT endpoint | OpenAI-compatible transcription endpoint | Tested with a local STT proxy/worker; supply your own service and credentials. No model is included. |
| Local chat endpoint | OpenAI-compatible `/v1/chat/completions` | Tested with a local llama.cpp-compatible server; supply your own service and model. No weights are included. |
| Local TTS endpoint | OpenAI-compatible `/v1/audio/speech` | Tested with a local TTS adapter, model `tts-1`, voice `eve`; WAV and MP3 were observed. Supply your own service; no voice model is included. |
| Optional kiosk | Kiosk Satellite `me.jxl.kiosk_satellite` (2026.12.36 tested in the lab) and Simple Keyboard | Separate apps, not included. Kiosk Satellite is CC BY-NC-ND 4.0; Simple Keyboard is Apache-2.0. |
| Python for gateway/hub/tests | Python 3.10+; tested with 3.14.4 | Standard library only; no `pip install` is needed for these components. |

See [`upstream-prerequisites.md`](upstream-prerequisites.md) for links, licences
and attribution requirements.

## 2. Prepare the Echo (upstream conversion)

Follow the upstream Echo Dot Assist guide for `checkers` at the pinned commit:
<https://github.com/Gamer92000/echo-dot-assist/tree/b4016c4371298fbbaeee1867ddc8322161757c41/devices/checkers>.

- Use the upstream guided setup or prebuilt bundle as documented there.
- Keep the upstream firewall/lockdown and do not expose the Echo to the Amazon
  cloud after conversion.
- Add a local wake word only with an upstream-supported model procedure; no
  wake-word files are distributed here.
- If you use a kiosk homepage, install optional Kiosk Satellite and Simple
  Keyboard separately and point Kiosk Satellite at your Command Center
  dashboard. Do not commit credentials or private URLs.

The upstream project warns that its conversion code is unaudited and that a
mistake can brick the Echo. Follow its recovery and uninstall instructions; see
[`rollback.md`](rollback.md).

## 3. Install Home Assistant and prepare the templates

1. Install Home Assistant 2026.12.3 (or a compatible version) on the local
   host. Keep it on a trusted LAN or loopback and do not expose it to the
   internet.
2. Copy the templates from `assist/ha-config/` into your Home Assistant config
   directory:
   - `configuration.yaml`
   - `automations.yaml`
   - `rest_commands.yaml`
3. Edit the templates:
   - replace `192.0.2.10` in `http.server_host` with the LAN address reachable
     by the Echo (or use `0.0.0.0` only on a trusted, firewalled LAN);
   - replace the timezone, country and unit settings with your own;
   - replace `echo_show_5_` entity IDs in `automations.yaml` and in the hub
     config with your actual Home Assistant entity IDs (light ring, media
     player and device entities);
   - change `http://127.0.0.1:8098` in `rest_commands.yaml` if Home Assistant
     and the hub run on different hosts.
4. Create a Home Assistant long-lived access token:
   Profile → Security → Long-lived access tokens. Save it outside the
   repository, for example `/etc/kayock-show/ha-long-lived-token` with mode
   `600`. Never commit it.
5. Start or reload Home Assistant and check the configuration:

```bash
hass --script check_config -c /path/to/your/ha-config --fail-on-warnings
```

## 4. Configure and start the gateway

1. Copy the example config:

```bash
cp assist/config.example.json assist/config.json
```

2. Edit `assist/config.json`:
   - `portable_stt.url` and `health_url`: your STT endpoint (or its documented
     proxy URL). Set `require_token` and `route` to match it. Prefer the token
     file `/etc/kayock-show/portable-stt-token` (mode 600) or the
     `PORTABLE_STT_TOKEN` environment variable; never place a token in Git.
   - `bryce.primary_url` and `primary_model`: your local chat endpoint and the
     model name it serves. The alias exposed to Home Assistant remains
     `bryce-als`.
   - `kayock_voice.url`, `model` and `voice`: your local TTS endpoint and voice.
     The alias exposed to Home Assistant remains `kayock-voice`.
   - `bind_host` stays `127.0.0.1` unless you deliberately need another
     interface on a trusted LAN.
3. Start the gateway from the repository root:

```bash
python3 assist/assist_gateway.py --config assist/config.json
```

4. Check it:

```bash
python3 assist/verify_endpoints.py
# or:
curl -s http://127.0.0.1:8788/health
```

`/health` only reports configuration/token presence; it does not run inference.
`verify_endpoints.py` performs read-only GET checks against the configured
endpoints.

## 5. Configure and start the household hub

1. Copy the example config:

```bash
cp assist/hub/config.example.json assist/hub/config.json
```

2. Edit `assist/hub/config.json`:
   - `bind_host`: use `127.0.0.1` when Home Assistant is on the same host. Use
     the hub host's trusted LAN address only if the Echo or another approved
     client must reach the hub directly; never expose it to the internet.
   - `timezone`, `location` (name, latitude, longitude) and `homepage_url`.
   - `ha_url` and `ha_token_file` (the long-lived token path from step 3).
   - STT/chat/TTS health URLs for the optional status display; set them to
     your local services.
   - `device_entities` and `echo_media_player` / `echo_tts_entity`: your actual
     Home Assistant entity IDs.
   - `routines` and `family_messages`: keep the fixed IDs if you want the
     supplied automations to work, or edit both files together.
   - `radar_url`: replace `YOUR_SITE` with your local NWS radar site ID (for
     example a `..._loop.gif` URL from https://www.weather.gov/radar), or use
     another public radar image URL.
3. Start the hub from the repository root:

```bash
python3 assist/hub/kayock_hub.py
```

The hub writes `state.json`, `radar_cache.gif` and its runtime files next to
its source (all ignored by Git). For a service account, point
`KAYOCK_HUB_STATE`, `KAYOCK_HUB_CONFIG` and `KAYOCK_HUB_RADAR_CACHE` to
writable runtime paths outside the repository if preferred.

4. Check the health endpoint:

```bash
curl -s http://127.0.0.1:8098/healthz
```

If the hub binds to a LAN address, test that address instead.

## 6. Configure Home Assistant integrations

In the Home Assistant UI:

1. Add the **LiteLLM** integration:
   - provider URL: `http://127.0.0.1:8788/v1` (or your gateway host);
   - API key: any placeholder string if the local gateway does not require
     authentication; do not reuse a real secret;
   - confirm the models `bryce-als` (chat), `portable-stt` (speech-to-text) and
     `kayock-voice` (text-to-speech, voice `eve`) are listed.
2. Add the **ESPHome** integration and let it discover the converted Echo
   (`hassmic`). Assign the Echo to your Assist pipeline.
3. Create or update the Assist pipeline:
   - conversation agent: LiteLLM / `bryce-als` (the tested setup used
     `conversation.bryce_als` with the Assist API tools enabled);
   - speech-to-text: LiteLLM / `portable-stt` (`stt.portable_stt`);
   - text-to-speech: LiteLLM / `kayock-voice`, voice `eve`
     (`tts.kayock_voice` in the tested setup).
4. Confirm the TTS entity ID matches `echo_tts_entity` in the hub config and
   the templates. If your HA version creates different entity IDs, update the
   YAML and hub config to match.
5. Reload automations and REST commands, or restart Home Assistant. Check the
   Home Assistant log for errors.
6. Optional: add Fleet Monitor integration by pointing `fleet_url` at a
   compatible local Fleet Monitor API (`/healthz`, `/metrics`). Without it,
   leave the placeholder; lab-health commands will report unavailable.

## 7. Test

From the repository root:

```bash
python3 assist/test_offline.py
python3 -m unittest discover -s tests -v
```

Expected: `OFFLINE PIPELINE PASS` and all unit tests passing. The tests use
loopback mock servers and temporary state; no live service or Echo is changed.

Then test live in Home Assistant Developer Tools → Actions:
- `conversation.process` with text `hello` → signature greeting;
- `cooking mode`, `desk mode`, `bedtime mode`, `conversation mode`, `normal mode`;
- `personality status`, `personality intensity low`, `quiet hours off/on`;
- `what timers are running`, `what is on the grocery list`;
- `stop` or `be quiet` → no speech and media stop on the Echo media player.

Finally ask the Echo a question using the wake word. Check that the reply is
spoken on the Echo and that the Home Assistant log stays free of pipeline
errors.

## 8. Keep secrets out of Git

Before any commit, confirm `git status --ignored` shows only intended tracked
files and that no `config.json`, `personality_state.json`, `hub/state.json`,
`.storage/`, token, key, certificate, log, firmware, model or audio file is
staged. See [`security-and-privacy.md`](security-and-privacy.md).
