# Kayock Show local Assist stack

This directory contains the public, sanitised source for the Kayock Show local
assistant layer. It runs on the local network and does not call Amazon or a
hosted AI service. Live configuration and private files are intentionally not
included; use the example files as templates.

## Files

- `assist_gateway.py` + `config.example.json` — local OpenAI-compatible gateway
  (default bind `127.0.0.1:8788`).
- `personality.py` — local persona, opt-in profiles, quiet hours, intensity,
  greeting and reply cleanup. State is written to `personality_state.json`
  (mode 600, ignored by Git) or `KAYOCK_PERSONALITY_STATE`.
- `hub/kayock_hub.py` + `hub/config.example.json` + `hub/recipes.json` —
  household hub for timers, reminders, grocery list, recipes, weather, radar,
  device/Fleet status, and voice command text endpoints. Runtime state is
  written to `hub/state.json` (ignored by Git).
- `ha-config/` — sanitised Home Assistant templates:
  `configuration.yaml`, `automations.yaml`, `rest_commands.yaml`.
- `test_offline.py` — offline end-to-end pipeline test with mock STT, chat and
  TTS servers and the real gateway process. No live service or cloud is called.
- `verify_endpoints.py` — optional read-only health probe of configured local
  endpoints.
- `benchmark_voice.py` — optional latency benchmark through a running gateway.
- `native-face-prototype/` — offline native-face expression patch and notes.
  Not installed on the Echo.

## Gateway endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Local config/token presence; no inference. |
| GET | `/v1/models` | Aliases `bryce-als`, `portable-stt`, `kayock-voice`. |
| GET | `/v1/model/info` | LiteLLM-compatible modes for the three aliases. |
| POST | `/v1/audio/transcriptions` | Forwards audio to the configured STT endpoint. |
| POST | `/v1/chat/completions` | Forwards chat to the configured chat endpoint, adding the local persona when enabled. |
| POST | `/v1/audio/speech` | Forwards speech to the configured TTS endpoint. |

The gateway keeps the caller's Home Assistant system prompt and tool messages
when personality is on, appends the persona to the existing system message,
caps an omitted `max_tokens` at 180, and cleans non-streaming JSON chat replies
(greeting and giggle rules). With personality off, requests are unchanged.
STT token handling is optional and configurable with `token_env` or
`token_file`; never commit the token. If your STT proxy handles upstream auth
itself, set `require_token` and `route` to match your deployment.

## Personality layer

- Default state: personality on, profile `default`, intensity `60`, quiet hours
  enabled `21:00`–`07:00`, all opt-in profiles disabled.
- Opt-in profiles: `cooking`, `desk`, `bedtime`, `conversation`.
- Profile, intensity, power, quiet-hours and status controls are exposed by the
  hub API and by plain-text `/api/voice/...` endpoints used by Home Assistant
  sentence triggers.
- Quiet hours soften tone and suppress optional jokes/laughter; timers and
  reminders still ring. The personality layer does not replace the native
  Echo renderer, wake-word engine or audio pipeline.

## Home Assistant templates

Copy the YAML templates into your Home Assistant configuration directory and
replace all placeholders:

- `http.server_host` (`192.0.2.10` is a documentation placeholder);
- `homeassistant.time_zone` and locale/units;
- `echo_show_5_` entity prefixes to match your Echo's Home Assistant entity IDs;
- `127.0.0.1:8098` in `rest_commands.yaml` if the hub runs on another host;
- `tts.kayock_voice` if you use a different TTS entity ID.

The LiteLLM, ESPHome and TTS integrations are configured in the Home Assistant
UI. Keep long-lived tokens and API keys outside this repository (for example,
under `/etc/kayock-show/` with mode `600`). See `docs/installation.md`.

## Run the offline checks

From the repository root:

```bash
python3 assist/test_offline.py
python3 -m unittest discover -s tests -v
```

These tests use loopback sockets and temporary state only. They do not call
live services, Home Assistant, wake-word models, or the cloud.
