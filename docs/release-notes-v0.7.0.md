# Release notes — v0.7.0 Show settings access update (2026-12-29)

Base public release: `v0.1.0`. This update publishes notes for the verified stable
Show settings access work. It does not include any unapproved holiday or roadmap
candidate.

## Verified stable changes

- **Amber Show settings button**: the existing Engineering Clock overlay shows the
  amber-outlined **Show settings** button, 44 px high, and **Back to clock** closes
  the same existing settings panel.
- **Spoken settings access**: local voice phrases such as `open settings`,
  `show settings` and `open show settings` route through the local hub and open the
  same settings panel. No second menu was added.
- **Panel stability**: touch/voice-response interrupts do not close the panel while it
  is open; the stage tap keeps it open; Back to clock returns to the Bay 07 clock.
- **Brightness persistence**: brightness changes through the panel persist to the
  existing Show settings state and restore on reload.
- **Preserved behaviour**: Bay 07 animation, brightness persistence, camera
  recognition, Plex audiobooks, local voice, wake words and STOP behavior were not
  replaced.

## Physical verification

On the physical Echo Show 5:

1. The wake word and spoken command were transcribed by Home Assistant.
2. The local intent called the hub settings-open route.
3. The hub sent keep-awake and show-page commands to Kiosk with `settings=1`.
4. The spoken confirmation started and finished without closing the panel.
5. Brightness changed 28 seconds after the reply, proving the settings panel was
   still open and usable after the spoken confirmation.
6. The amber **Show settings** button and spoken settings command were confirmed
   working by the device owner.

A later screen showing Command Center while the hub still reported
`settings_open=true` was traced to leaving the Kiosk page without sending the close
report; the runtime flag was cleared without changing configuration or user data.

## Rollback

Back up the affected `assist/` paths and hub state before applying the source update
to an installation. To roll back, restore those files, restart the hub and reload
the Show page. Settings changes write only local hub state and do not migrate or
delete user data.

## Not included / not approved

- New Year 2027 and January 18 birthday candidate: previewed on the physical Show
  and kept as a separate local candidate; not deployed and not included here.
- Weather radar upgrade, native pull-down changes, nightlight, Radio Browser and
  scanner support, Bluetooth calls, and the full `what can I say` voice guide:
  roadmap candidates only; not verified for deployment.
