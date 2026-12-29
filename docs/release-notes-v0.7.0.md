# Release notes — v0.7.0 Show settings/clock source (2026-12-29)

Base public release: `v0.1.0`. This update publishes the verified stable Show
settings access and Engineering Clock source, not only documentation.

## Verified stable source published

- `assist/extras/__init__.py` — local module loader.
- `assist/extras/common.py` — local state and helper support.
- `assist/extras/show_settings.py` — Home Assistant brightness, adaptive
  brightness and camera setting bridge with `/api/show/settings` and
  `/api/voice/show-settings`.
- `assist/extras/standby_clock.py` — Engineering Clock runtime, Bay 07 default,
  settings persistence, priority arbitration, settings-open route and Kiosk
  show/restore helper.
- `assist/standby-clock/index.html` — Show settings menu page structure.
- `assist/standby-clock/show-settings.js` — display brightness, volume and camera
  settings UI bindings.
- `assist/standby-clock/standby-clock.css` — Show settings/priority styling.

The existing documentation, templates and base `v0.1.0` source remain in the
repository. The local sanitized release set is commit `7865a63`; direct git
push was unavailable, so the source was published through the authorized
GitHub integration in commits on `main`.

## Physical verification

The physical Echo Show 5 was tested with the existing voice stack:

1. Physical wake word and utterance were transcribed by Home Assistant.
2. The local intent called the hub settings-open route.
3. The hub sent keep-awake and show-page commands to Kiosk with `settings=1`.
4. The spoken confirmation started and finished without closing the panel.
5. Brightness changed 28 seconds after the reply, proving the settings panel was
   still open and usable after the spoken confirmation.
6. The amber **Show settings** button and spoken **Echo, open settings** were
   confirmed working by the device owner.

## Local candidate status after this public update

- **New Year 2027 / January 18 surprise:** deployed locally after this public
  source update with pre-deploy backups and rollback preserved. The local hub
  reports prepare `2026-12-31T23:59:50-07:00` and midnight
  `2027-01-01T00:00:00-07:00` America/Denver. No event state files were created
  and the real event was not consumed. January 18 remains intact. This candidate
  is not part of the published stable source.
- **Nightlight and voice-command guide:** qualified locally on the physical Show
  with backups preserved. Nightlight was verified at 15% with real brightness
  restore to 100% and return to Bay 07; voice guide page and HA routing were
  verified. Both remain reversible local candidates, not part of the published
  stable source.

## Not yet published / remaining limitations

- The large clock visual bundles (`engine.js`, `renderer.js`,
  `mockup-atlases.js`, `mockup-renderers.js`, `standby-clock.js`) and the local
  `assist/voice_commands.py` router remain only in the local release set, not yet
  published here.
- Roadmap items for interactive Pueblo radar/alerts/proactive warnings, native
  pull-down drawer, Radio Browser/stations/scanners and Bluetooth call voice
  commands are not completed; existing `radar.py`, `radio_watch.py` (future
  receivers placeholder) and `bluetooth_calling.py` adapter foundations remain
  local candidates/unqualified.

## Rollback

Before applying updates to an existing installation, back up the affected
`assist/` paths and hub state. Restore those files and restart the hub; then
reload the Show page. The update writes only local hub state and does not
migrate or delete user data.
