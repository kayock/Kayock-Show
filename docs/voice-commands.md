# Voice commands

This page lists voice commands routed by the verified stable build. The source of
truth is the Home Assistant conversation triggers in `assist/ha-config/automations.yaml`
plus the local voice router. Commands with `{title}`, `{number}` or `{minutes}` take a
spoken value. Every listed trigger bypasses the chat model and calls a local hub route.

| Category | Routed now? | Example commands |
|---|---|---|
| Settings | Yes | `open settings`; `show settings`; `open show settings`; `open settings menu` |
| Brightness | No | Not available in this stable build. |
| Weather and radar | Yes | `what is the weather`; `what is the forecast`; `sky radar`; `weather radar`; `check the radar` |
| Radio | No | Not available in this stable build. |
| Scanners | No | Not available in this stable build. |
| Phone calls | No | Not available in this stable build; existing Bluetooth calling adapter is disabled by default. |
| Stories | Yes | `tell me a story`; `tell me another story`; `continue the story`; `pause the story`; `stop the story` |
| Audiobooks | Yes | `play audiobook {title}`; `pause the audiobook`; `resume my audiobook`; `next chapter`; `previous chapter`; `go to chapter {number}`; `sleep timer for {minutes} minutes`; `where did i leave my audiobook` |
| Clock and routines | Yes | `what time is it`; `what is the date`; `good morning`; `bedtime`; `dinner time` |
| Nightlight | No | Not available in this stable build. |
| Camera | Yes, when camera look is enabled | `what is this`; `read this label`; `what am I holding`; `look at this recipe` |
| Timers and alarms | Yes | `what timers are running`; `list timers`; `what alarms do I have`; `next alarm`; `alarm status` |
| Household and personality | Yes | `reminders`; `grocery list`; `system status`; `device status`; `lab status`; `personality status`; `quiet hours on`; `quiet mode off`; `read this to me`; `tell me more`; `show me the pictures` |
| Stop and help | Yes | `stop`; `stop talking`; `be quiet`; `cancel` |

## Detailed routed commands

### Settings
`open settings`, `open the settings`, `show settings`, `show the settings`,
`open show settings`, `open the show settings`, `show show settings`,
`open settings menu`, `open the settings menu`, `show settings menu`,
`show the settings menu`, `open menu`, `open the menu`, `show menu`,
`show the menu`.

### Weather and radar
Weather: `what is the weather`, `what's the weather`, `how is the weather`,
`weather`, `weather report`, `forecast`, `weather in Pueblo`, `local weather`,
`weather today`, `current weather`, `check the weather`, `tell me the weather`,
`is it going to rain`, `will it rain`, `is it going to snow`, `will it snow`.
Radar: `sky radar`, `weather radar`, `radar status`, `check the radar`,
`is the radar working`.
Current information: local, weather, AI/robotics, astronomy, spaceflight, science
and all-topics briefings from the local Current Info routes.

### Stories and audiobooks
Stories: `tell me a story`, `tell me an original story`, `tell me another story`,
`start a story`, `start an original story`, `story mode`, `continue the story`,
`pause the story`, `resume the story`, `repeat that`, `stop the story`.
Audiobooks: `play audiobook {title}`, `play the audiobook {title}`,
`listen to audiobook {title}`, `resume my audiobook`, `continue the audiobook`,
`pause the audiobook`, `stop the audiobook`, `next chapter`, `previous chapter`,
`go to chapter {number}`, `audiobook progress`, `where am i in my audiobook`,
`list audiobooks`, `what audiobooks do i have`, `where did i leave my audiobook`,
`audiobook bookmark`, `set a sleep timer for {minutes} minutes`, `cancel sleep timer`.

### Clock, timers and household
Clock and routines: `what time is it`, `what is the time`, `tell me the time`,
`what is the date`, `what day is it`, `good morning`, `morning briefing`,
`bedtime`, `time for bed`, `dinner time`.
Timers and alarms: `what timers are running`, `any timers running`, `list timers`,
`what alarms do i have`, `next alarm`, `when is my alarm`, `alarm status`,
`bedside alarm status`.
Household: reminders (`reminders`, `what are my reminders`), grocery list
(`grocery list`, `what is on my grocery list`), kitchen recipe navigation,
fixed family announcements (`dinner is ready`, `come to the kitchen`, `time to go`,
`all hands`), Echo light ring color/brightness commands, personality profiles and
power, quiet hours, intensity, current eye color, send to screen, `read this to me`,
`summarize this article`, `tell me more`, `show me the pictures`, `device status`,
`system status`, `lab status`.

### Camera
When camera look is enabled in local configuration: `what is this`,
`what's this`, `what am i looking at`, `read this label`, `read the label`,
`what am i holding`, `look at this recipe`.

### Stop
`stop`, `stop talking`, `stop speaking`, `stop narration`, `stop playing`,
`stop playback`, `stop audio`, `be quiet`, `quiet`, `silence`, `cancel`.
Stop always uses the shared Stop path and works while other features are active.

## Not yet supported in the stable build

Brightness control, nightlight, Radio Browser stations and favorites, public
shortwave/numbers stations, scanner feeds, Bluetooth phone calls, native pull-down
shortcuts, and the `Echo, what can I say?` voice guide are roadmap work. They must
not be documented as supported until approved, deployed and physically verified.

A separate local candidate adds `Echo, what can I say?` and a categorized guide
built from the same routed triggers. It is not deployed and is not included in this
stable update.

## Notes

- `stop`, `be quiet`, `cancel` and similar Stop phrases always route to the shared Stop path.
- Weather and radar answers come from NWS Pueblo data; radar status comes from the existing NWS radar cache.
- Camera commands need camera look enabled in your local configuration.
- Entity IDs in reference configuration use generic placeholders; replace them with your local values.
