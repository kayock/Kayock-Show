# Release notes — v0.7.0 Show settings, voice guide, radar/alerts, drawer, radio and Bluetooth status (2026-12-29)

Base public release: `v0.1.0`. This update publishes the verified stable Show settings
and clock rendering source, the stable local voice router and STOP helper, the
corrected spoken voice guide, and the deployed and physically qualified radar/alerts,
native drawer, radio/scanner and disabled Bluetooth readiness features. No
credentials, private Home Assistant configuration or private data are included.

## Corrected voice guide (live, physically verified)

The spoken guide gives a short categorized summary with one or two useful examples
per category and starts with the enabled wake words, Echo and Alexa. It no longer
reads long alias lists or obsolete Computer wake-word examples.

- Full searchable guide remains at `/voice-guide`, with a search box and topic
  filtering (for example `/voice-guide?topic=audiobooks`).
- Topic follow-ups such as `What can I say about audiobooks?` answer with the
  category examples and point to the searchable page on the Show.
- A spoken guide request opens the page visibly through `?open=1` and the existing
  standby special-page path.
- Priority notifications and STOP close the guide. It auto-returns to the clock
  after 60 seconds while open.
- Home Assistant `rest_command.kayock_voice_guide` calls `/api/voice/guide?open=1`.

Physical verification on the Echo Show 5:

1. The guide topic request returned the short audiobooks summary in 1.68 s:
   `Audiobooks: try "where did i leave my audiobook" or "play the audiobook plus the title". The full searchable list is on the Show.`
2. The Show visibly opened the searchable page filtered to audiobooks, with
   `Wake words currently enabled: Echo, Alexa` and no Computer examples.
3. `/api/voice/stop` completed in 132 ms, hid the guide and returned the native
   face; Bay 07 then returned on the clock.
4. Live `/voice-guide?topic=audiobooks` and `/api/voice/guide?topic=audiobooks`
   still return 200 with the corrected short answer.

Rollback backup and script are local at `verification/voice-guide-fix-2026-12-29/`;
they are not part of the public release.

## Pueblo weather radar and proactive alerts (live, physically verified)

- Live `/pueblo-radar` shows the official NWS radar loop and timestamp, current
  weather from the existing Open-Meteo cache, official NWS alerts, and separately
  labelled forecast storm risk. Forecast risk is never presented as an official
  warning.
- `?open=1` opens `/pueblo-radar` through `standby_clock.show_special_page` and
  passes the requested topic/query; the page auto-returns after 90 seconds.
- Open special pages are protected during short voice replies; STOP still closes
  them.
- Home Assistant `rest_command.kayock_voice_radar` calls
  `/api/voice/pueblo-radar?open=1`; the radar automation is named
  `Kayock voice: Pueblo radar and weather alerts` with phrases such as
  `pueblo radar` and `weather alerts`.

Physical and live verification:

1. `/api/radar.gif` returned HTTP 200 `image/gif`, 98,043 bytes, `GIF89a`.
   `/api/pueblo-radar/status` showed KFTG radar, an updated timestamp of
   `2026-12-28T23:07:38-07:00`, current weather 21F Clear, 0 alerts and 0 risks
   at that check; the final check showed fresh KFTG imagery updated at
   `2026-12-28T23:43:36-07:00`.
2. Physical Show screenshots showed the official NWS radar loop and the
   `Updated 2026-12-28T23:07:38-07:00` timestamp.
3. Home Assistant `/api/conversation/process` for `weather radar` returned the
   radar briefing and opened `special_page=pueblo_radar`, `visible=true`.
   STOP `/api/voice/stop` closed the special page and cleared it in 181.7 ms;
   Bay 07 then restored.
4. Simulated alert handling was tested against the live module in isolation with
   a fake alert queue and temporary state. It produced the clearly labelled
   `Official NWS warning for Pueblo: SIMULATED TEST WARNING - NOT A REAL EMERGENCY...`
   and the separately labelled forecast-risk message. The second tick deduplicated
   it, quiet mode suppressed it, and live status remained 0 alerts and 0 risks.
   No false real emergency was announced live.

Rollback backup and script are local at `verification/deploy-radar-2026-12-29/`.

## Native pull-down drawer (live, physically verified)

- The top-edge drawer is part of the installed native app (`drawer.c`), not a web
  overlay. The prototype patch is published at
  `assist/native-face-prototype/native-drawer-shortcuts.patch`.
- The drawer preserves the existing Home, Music, DND and Screen off controls and
  adds Display brightness beside Volume plus Settings, Radar, Radio, Audiobooks
  and Current Info shortcuts.
- Tapping the brightness slider changed the actual Show brightness to 40%, confirmed
  by `/api/show/settings`. Brightness was restored to 100%.
- Tapping Settings opened the existing `SHOW MENU · v0.7.0` panel
  (`settings_open=true`); Back to clock closed it (`settings_open=false`).

Rollback backup and script are local at
`verification/deploy-drawer-radio-2026-12-29/`.

## Radio and scanner (live, playback physically verified)

- Radio Browser station search and favorites are live; favorites are stored in
  `assist/hub/radio_favorites.json`.
- Playback uses the existing Echo Show Home Assistant media player. Controls are
  STOP only: pause and resume were intentionally removed because the media player
  rejects `media_player.media_pause` and `media_player.media_play_pause` with
  HTTP 400. `/api/radio/pause` and `/api/radio/resume` are not present.
- Scanner feed entries list the verified public Pueblo-area Broadcastify pages
  (47719, 47703, 60) with coverage and encrypted-channel notes. No direct
  unauthenticated audio stream is configured; scanner voice truthfully reports
  that no directly playable feed is available.
- Physical verification: search for `news` in the United States returned 5 stations;
  favorite add saved `Fox News Radio`; the drawer Radio shortcut opened `/radio`;
  playback put the Home Assistant media player in `playing` for more than 10 s;
  `/api/radio/stop` and `/api/voice/stop` returned it to `idle`.

Rollback backup and script are local at
`verification/deploy-drawer-radio-2026-12-29/`.

## Bluetooth calls (deployed disabled; phone pairing needed)

- The enhanced Bluetooth adapter and natural voice phrases are deployed with the
  adapter disabled. Live `/api/bluetooth-calling/status` reports `enabled=false`,
  `configured=true`, `available_actions=[]`, empty states, `pairing_touched=false`,
  `permissions_changed=false` and no Home Assistant calls made.
- `/api/voice/bluetooth-call?action=status` and `?action=answer` both return
  `Bluetooth phone calls are not enabled on this Show yet.`
- Home Assistant has no phone-call entities, and the Echo Show config entry is
  ESPHome with `allow_service_calls=False`. Eric needs to enable Bluetooth calls
  and pair his phone in the Echo Show / Echo Dot Assist settings before calls can
  be qualified. No phone settings, pairing or permissions were changed, and no
  test call was placed.

Rollback backup and script are local at `verification/deploy-bluetooth-2026-12-29/`.

## Regression fixes: radio/scanner/radar routing and native drawer (2026-12-29)

Physical tests found radio and scanner phrases falling through to Plex audiobook
search, weather radar hard to discover, and a second web pull-down overlay layered
over the native drawer. The following fixes are live and published here.

### Voice routing and truthful scanner status

- Radio, scanner and radar intents route before generic playback/audiobook
  matching, including natural variations, and never redirect to Plex.
- `play the radio` resumes the selected station when one is saved and available,
  otherwise opens the radio page; `open radio` opens the radio page. The selected
  station is persisted on play, and STOP leaves the selection but stops playback.
- `show weather radar`, `show me the radar` and related phrases visibly open the
  Pueblo NWS radar page and return the radar briefing.
- `play the local radio scanner` checks configured lawful public feeds. No direct
  unauthenticated Pueblo-area stream is available: Broadcastify feed pages 47719,
  47703 and 60 are online, the static audio URL requires a Broadcastify login
  (HTTP 401), the page player needs an authenticated session, and Pueblo Police
  and Fire channels are encrypted and unavailable. The spoken answer explains
  this clearly instead of claiming access or opening Plex.
- World radio search/favorites and STOP are preserved. Home Assistant REST
  commands and exact triggers for radio, scanner, radar and settings are in
  `assist/ha-config/`.

### Native drawer integration

- The separate web pull-down (`native-drawer.css` / `native-drawer.js`) was
  removed from the standby page. Brightness, Settings, Radar, Radio, Audiobooks
  and Current Info are integrated into the existing top-edge drawer in
  `drawer.c`; no second pull-down exists.
- The installed `libhmui.so` is 361,696 bytes with MD5
  `5fbc06edb0fc4610707d26d924a7abd7`. The upstream patch adds `hub_net.c/h`
  and is published as `assist/native-face-prototype/native-drawer-shortcuts.patch`.
- Drawer swipe, brightness drag (40%, then restored to 100%), and each shortcut
  were physically exercised on the Show with screenshots. Current Info opens the
  Kiosk display and the Settings shortcut hides that overlay before showing the
  existing Show settings page.

### Live verification summary

1. Home Assistant `/api/conversation/process` (actual STT automation and
   gateway, agent `conversation.bryce_als`):
   - `play the radio` -> `Playing Fox News Radio.` when selected; media player
     `playing`; previously `Opening radio.` when no station was selected.
   - `stop the radio` -> silent response; media player `idle`.
   - `show weather radar` / `show me the weather radar` / `show me the radar` ->
     Pueblo NWS radar briefing; radar page visibly opened.
   - `play the local radio scanner` / `play scanner` -> truthful no directly
     playable public feed explanation; no Plex search.
   - `open radio` -> `Opening radio.`
2. Native drawer and shortcuts verified with physical-touch event injection and
   screenshots; no crash in logcat after the updated native build.
3. World radio endpoints remained healthy (`/api/radio/search?q=jazz` returned
   stations; favorites loaded; selected station preserved).
4. Show restored to Bay 07 standby, brightness 100%, settings closed, media
   player idle. Camera enabled; nightlight, holiday schedules and audiobook
   bookmarks were not modified.

Backups and rollback script are local at
`verification/fix-regressions-2026-12-29/`.

## Published stable source and hash verification

On `main`, the four outstanding rendering files were published to
`assist/standby-clock/` in commit `a2994a94a033` (full SHA in the commit history)
by unpacking temporarily uploaded compressed chunks through GitHub Actions. The
temporary workflow `.github/workflows/unpack-rendering-source.yml` and unpack
folder were removed in commit `f8954e919f657`.

Remote blob hashes verified against `release/Kayock-Show/assist/standby-clock/`:

| File | Bytes | Remote blob SHA-1 | Result |
| --- | ---: | --- | --- |
| `standby-clock.js` | 56292 | `165fe063f2c570be50e4767bb1dfff0e1ac24e75` | match |
| `renderer.js` | 53197 | `deb92854dd73253575fbc4fb14ca65f66e1ccc8d` | match |
| `mockup-atlases.js` | 94359 | `0628242d0857e1529893994477eecedae0a951f7` | match |
| `mockup-renderers.js` | 83911 | `8165fd4033c95d21b9d8ade94642811ec9fcb81b` | match |

Previously published stable source remains on `main`, including
`assist/voice_commands.py` blob `adb4721...`, `assist/extras/stop_control.py` blob
`fdc00df...`, `assist/standby-clock/engine.js` blob `c4e048...`,
`assist/extras/pueblo_radar_alerts.py`, `assist/extras/radio_browser.py`,
`assist/extras/bluetooth_calling.py`, the native drawer files and the clock UI files.

## Preserved live features checked after deployment

- New Year 2027 schedule intact: prepare `2026-12-31T23:59:50-07:00`, midnight
  `2027-01-01T00:00:00-07:00`, phase `idle`; birthday schedule January 18 with
  morning hours 5–12 intact.
- Nightlight feature intact and inactive, with brightness restored.
- Camera enabled (`camera.enabled=true` in `/api/show/settings`).
- Audiobooks voice guide live and searchable; corrected short answer returns 200.
- Wake words in Home Assistant remain `Alexa` and `Echo`; assistant selections remain
  `preferred`.
- Show runtime: Bay 07 visible, brightness 100%, settings closed, no special page,
  and the media player idle. Hub `/healthz` reports ok.

## Not included / not approved

- Phone pairing, Bluetooth call enabling, permissions changes and test calls were
  not performed and require Eric’s approval and action on the phone/Show.
- No directly playable public Pueblo-area scanner audio stream is configured;
  no scanner audio playback is claimed. Broadcastify pages are listed with
  login/encryption limitations.
- Radio pause/resume is intentionally not included because the Echo Show media
  player rejects those Home Assistant actions.
- Full live hub, personal Home Assistant configuration and credentials are not
  published; use sanitized templates and local placeholders.
