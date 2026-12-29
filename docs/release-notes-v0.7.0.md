# Release notes — v0.7.0 Show settings, voice guide and roadmap status (2026-12-29)

Base public release: `v0.1.0`. This update publishes the verified stable Show
settings and clock rendering source, the stable local voice router and STOP
helper, and the corrected spoken voice guide notes. No unapproved roadmap or
holiday candidate is deployed or included as live code.

## Live voice-guide correction

The spoken guide now gives a short categorized summary with one or two useful
examples per category and starts with the enabled wake words, Echo and Alexa.
It no longer reads long alias lists or obsolete Computer wake-word examples.

- The full searchable guide remains at `/voice-guide`, with a search box and
  topic filtering (for example `/voice-guide?topic=audiobooks`).
- Topic follow-ups such as `What can I say about audiobooks?` answer with the
  category examples and point to the searchable page on the Show.
- A spoken guide request opens the page visibly through `?open=1` and the
  existing standby special-page path.
- Priority notifications and STOP close the guide. The guide auto-returns to the
  clock after 60 seconds while open.
- Home Assistant `rest_command.kayock_voice_guide` now calls
  `/api/voice/guide?open=1`.

Physical verification on the Echo Show 5:

1. The guide topic request returned the short audiobooks summary in 1.68 s:
   `Audiobooks: try "where did i leave my audiobook" or "play the audiobook plus the title". The full searchable list is on the Show.`
2. The Show visibly opened the searchable page filtered to audiobooks, with
   `Wake words currently enabled: Echo, Alexa` and no Computer examples.
3. `/api/voice/stop` completed in 132 ms, hid the guide, and returned the native
   face; Bay 07 then returned on the clock.
4. New Year schedule remained `2026-12-31T23:59:50-07:00` prepare and
   `2027-01-01T00:00:00-07:00` midnight, phase `idle`; nightlight was inactive
   and brightness was 100%.

Rollback backup and script are local at
`verification/voice-guide-fix-2026-12-29/`; they are not part of the public
release.

## Roadmap candidates — prepared, undeployed, pending approval

All candidates are under `dev/v0.7.0/engineering-clock/roadmap-candidates/` and
were tested without touching live Show files:

- **Pueblo radar/alerts** — recent animated official NWS radar page, timestamps,
  current weather, public NWS alerts, separate risk and official-warning
  announcements, quiet-hours handling and deduplication. Unit tests: 6/6 pass.
  Not physically tested; live NWS/alert announcement behavior is unverified.
- **Native pull-down drawer** — preserves existing controls and adds brightness,
  existing Settings, Current Info/radar, Radio and Audiobooks shortcuts with no
  duplicate menu. Unit tests: 6 pass, 1 skipped because Node is unavailable.
  Not physically tested; Radio shortcut remains unavailable until the radio
  candidate is installed.
- **Radio/scanners** — Radio Browser search/favorites, shortwave and
  numbers-station reference links, lawful Pueblo-area scanner configuration with
  truthful unavailable status; playback is disabled by default. Unit tests:
  10/10 pass. No live station/scanner playback test.
- **Bluetooth calls** — qualification notes, natural command routing and
  rollback; existing pairing/permissions untouched and adapter remains disabled.
  Unit tests: 8/8 pass. No live Home Assistant or hardware call/pairing test.

No new feature above is approved for deployment. Approval is required before
installing any candidate.

## Published stable source

On `main`:

- `assist/extras/__init__.py`, `assist/extras/common.py`
- `assist/extras/show_settings.py`, `assist/extras/standby_clock.py`
- `assist/extras/stop_control.py`
- `assist/voice_commands.py`
- `assist/standby-clock/index.html`, `show-settings.js`, `standby-clock.css`
- `assist/standby-clock/engine.js` (blob `c4e0483e5318a99ba191379d2f337a6951f975a3`)
- `docs/voice-commands.md`

Stable source blobs for `assist/voice_commands.py`
(`adb47217314b7f0f39ba7d1622b149d3dd5e3a84`) and
`assist/extras/stop_control.py`
(`fdc00df693ca44b196795523387eb389b2fef3e1`) match the sanitized local release.
`assist/extras/show_settings.py` differs slightly from the local release in one
camera error code (400 vs 502).

Still to publish from the large rendering bundle: `standby-clock.js`,
`renderer.js`, `mockup-atlases.js` and `mockup-renderers.js`. The GitHub
integration rejected the 53 KB `renderer.js` single call, so those files remain
local in `release/Kayock-Show/assist/standby-clock/` and are not claimed as
published.

## Not included / not approved

- New Year 2027 / January 18 birthday candidate: previewed on the physical Show
  and kept as a separate local candidate; not deployed and not in this public
  update.
- Nightlight candidate: tested as a candidate; not deployed in this public
  update.
- Weather radar, native pull-down, Radio Browser/scanners and Bluetooth calls
  candidates: pending approval and not deployed.
- Full live hub, personal Home Assistant configuration and credentials are not
  published; use sanitized templates and local placeholders.
