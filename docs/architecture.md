# Architecture

Kayock Show is a local-network voice and household-companion stack around an
Echo Show 5 running Echo Dot Assist (`hassmic`). Voice audio, prompts, replies,
personality state and household data stay on the local host and LAN. The only
optional external calls are weather data (Open-Meteo) and radar imagery (NWS,
or another URL you configure).

```mermaid
flowchart LR
    subgraph ECHO["Echo Show 5 (1st gen, H23K37, checkers)"]
        MIC["Microphone front end and<br/>local wake-word engine<br/>(Alexa, Computer, ...)"]
        HASSMIC["hassmic satellite daemon<br/>native face and light ring"]
        KIOSK["Optional Kiosk Satellite<br/>Command Center homepage"]
    end

    subgraph HOST["Local host / trusted LAN"]
        HA["Home Assistant 2026.12.3<br/>Assist pipeline, LiteLLM,<br/>ESPHome, TTS, automations"]
        GW["assist_gateway.py<br/>127.0.0.1:8788"]
        HUB["kayock_hub.py<br/>API and voice commands<br/>127.0.0.1:8098"]
        PERSONA["personality.py<br/>prompt, profiles, quiet hours,<br/>reply cleanup"]
        STT["Local STT endpoint<br/>(OpenAI-compatible)"]
        CHAT["Local chat endpoint<br/>(OpenAI-compatible)"]
        TTS["Local TTS endpoint<br/>(OpenAI-compatible)"]
        FLEET["Optional Fleet Monitor API"]
        WEATHER["Open-Meteo API<br/>(optional)"]
        RADAR["NWS radar image URL<br/>(optional)"]
    end

    MIC --> HASSMIC
    HASSMIC <-->|"ESPHome native API<br/>Assist pipeline"| HA
    KIOSK -->|"dashboard / HTTP"| HA
    HA -->|"LiteLLM aliases:<br/>bryce-als, portable-stt,<br/>kayock-voice"| GW
    GW --> STT
    GW --> CHAT
    GW --> TTS
    GW <-->|"persona prompt +<br/>reply cleanup"| PERSONA
    HA -->|"local REST commands<br/>(bypass chat model)"| HUB
    HUB <-->|"personality state"| PERSONA
    HUB -->|"TTS, media stop,<br/>device status"| HA
    HUB --> WEATHER
    HUB --> RADAR
    HUB -.->|"health and host stats"| FLEET
    HA -.->|"optional homepage<br/>redirect (homepage_url)"| KIOSK
```

## Voice request flow

1. The Echo's stock microphone front end and wake-word engine detect the wake
   phrase and capture the request.
2. `hassmic` sends audio to Home Assistant over the ESPHome native API, with no
   Amazon cloud connection.
3. Home Assistant's Assist pipeline uses LiteLLM:
   - STT alias `portable-stt` → gateway → configured local STT endpoint;
   - conversation alias `bryce-als` → gateway → configured local chat endpoint;
   - TTS alias `kayock-voice` → gateway → configured local TTS endpoint.
4. When personality is on, the gateway appends the local persona to the existing
   system message and cleans non-streaming chat replies. With personality off,
   the request is unchanged.
5. Home Assistant returns the reply through `hassmic` to the Echo speaker, with
   the native face/light-ring states handled by the upstream build.

## Local trigger flow (bypasses the chat model)

Home Assistant sentence triggers in `assist/ha-config/automations.yaml` match
fixed local commands and call REST commands in `rest_commands.yaml`. The hub
returns plain text for TTS and handles personality controls, timers, reminders,
grocery items, recipes, weather, device status and optional Fleet health.
Because the commands are fixed and local, they do not consume chat-model
inference and do not send free-form speech to the hub.

## Household hub

`kayock_hub.py` runs on loopback or the trusted LAN. It stores timers,
reminders, grocery items, routine opt-ins and alert queues in `state.json`
(mode 600, ignored by Git). It calls Home Assistant with a long-lived token
stored outside the repository (configured by `ha_token_file`). It can announce
timers/reminders through Home Assistant TTS and the Echo speaker. The optional
Command Center homepage URL is configured with `homepage_url`; the hub redirects
`/` there instead of serving a duplicate dashboard.

## Configuration and secrets boundary

- Tracked files are source, templates, tests and documentation only.
- `assist/config.json`, `assist/hub/config.json`, runtime state files, secrets,
  logs, certificates, private keys, Home Assistant storage, TTS cache, firmware,
  binaries, models and audio are excluded by `.gitignore` and were not copied
  from the live system.
- Example configs use loopback addresses, documentation IP `192.0.2.10` in the
  Home Assistant template, placeholder entity IDs, and paths under
  `/etc/kayock-show/` for secrets.
