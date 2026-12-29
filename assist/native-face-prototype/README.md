# Kayock Show native face expression prototype (offline only)

Status: **prototype and test record only. Not installed on the Echo Show 5.**
The working release and the native face on the Echo were not changed, replaced
or reflashed. The live personality layer uses the native face states that
already exist; this folder preserves the source changes for extra expressions
so they can be reviewed and, only with owner approval, built and deployed later.

## Upstream source

This patch applies to [Gamer92000/echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist)
at commit `b4016c4371298fbbaeee1867ddc8322161757c41`. Echo Dot Assist is MIT
licensed; see [`LICENSES/echo-dot-assist-MIT.txt`](../../LICENSES/echo-dot-assist-MIT.txt)
and [`LICENSES/echo-dot-assist-NOTICE.txt`](../../LICENSES/echo-dot-assist-NOTICE.txt).
No upstream source tree, firmware, binaries, fonts or wake-word models are
included in this repository.

## What the current native renderer supports

The installed Echo Dot Assist build provides:

- natural random blink while awake;
- idle and setup saccades/glances;
- touch poke: a squinting smile that follows the finger;
- listening, thinking, speaking (mouth follows live audio level), timer,
  error, microphone off, Do Not Disturb, identify, and call/login/pairing/setup
  states;
- a screen-saver clock after the configured idle timeout.

There is **no external expression API**. The core sends fixed pattern names
only (`active-start`, `active-thinking`, `active-talking`, `active-end`,
`ready-timer`, `anim_start_error_short`, `do_not_disturb`, `zzz_rainbow`, etc.).
Home Assistant can call Identify and the light ring, but cannot send an
arbitrary face style or intensity.

No Android NDK or host FreeType development files were available for an ARM
rebuild here. No existing Echo system file or renderer binary was modified.

## What this prototype adds (offline source patch)

[`face-expression.patch`](face-expression.patch) applies to the upstream source
(`src/ui/face.c`, `src/ui/ui.h`, `tools/uishot.c`). It adds:

- prototype-only patterns `kayock-curious`, `kayock-delight`,
  `kayock-surprise`, `kayock-playful`, `kayock-sleepy` (the stock `hassmic`
  core does not send these names yet);
- curious glance, delighted squint with a small smile, brief wide-eyed
  surprise with a small round mouth, playful wink and smirk;
- slow sleepy idle after 30 s without activity: drooping lids, dimmer blue eyes
  and an occasional slow yawn; the existing screen-saver clock still takes over
  at its own timeout;
- speaking: subtle brightening/lift with audio level while the existing mouth
  still follows the voice level;
- `face_set_intensity(scene, 0..100)` (default 60), scaling glance range and
  expression depth, not blinking or poke eye-following;
- poke squint and eye-following code kept unchanged;
- `tools/uishot.c` snapshot hooks to render the prototype states offline.

## Offline build and snapshots

A temporary copy of the upstream UI sources and harness was patched outside the
project tree. Host gcc compiled `tools/uishot.c` with local Roboto font files and
the host runtime FreeType/zlib libraries. The harness completed: `uishot expr: ok`.
It wrote 11 PNG frames plus a labelled contact sheet, included in
[`docs/images/native-face/`](../../docs/images/native-face/):

- `face.png` — baseline face
- `expr_curious.png`, `expr_curious_low.png`, `expr_curious_high.png`
- `expr_delight.png`, `expr_surprise.png`, `expr_playful.png`
- `expr_thinking.png`, `expr_speaking.png`, `expr_poke_follow.png`
- `expr_sleepy_idle.png`
- `sheet.png` — labelled contact sheet

These are host-rendered `uishot` frames, not Echo screenshots. No font files,
binaries, firmware or wake-word models are included. Roboto is licensed under
Apache-2.0.

## Future deployment path (not done; requires approval and tools)

Only attempt this if the owner explicitly approves replacing the renderer, after
building with an Android NDK for the `checkers` target:

1. Back up the installed native UI files to a host folder outside the public
   repository and record their hashes.
2. Apply `face-expression.patch` to a clean Echo Dot Assist checkout at commit
   `b4016c4371298fbbaeee1867ddc8322161757c41`.
3. Extend the hassmic core/Home Assistant intent mapping to emit the new
   pattern names only when the matching interaction state occurs, and map the
   personality intensity setting into `face_set_intensity`; neither exists in
   the stock core today. Do not fake expressions with blind timers.
4. Test offline with `uishot` and test on a spare/temporary path first. If
   deployed, use the normal reversible update path, verify native
   poke/eye-following and the wake/voice pipeline, and keep the backups.
5. Rollback: restore the backed-up native UI files, verify their hashes, and
   restart `hassmic`. No firmware or boot-image flash is involved.

Do not deploy the prototype as part of `v0.1.0`; the Echo's native renderer and
working release remain untouched.


## Native drawer shortcuts (installed 2026-12-29)

`native-drawer-shortcuts.patch` adds the top-edge drawer brightness slider beside
Volume and shortcuts for Settings, Radar, Radio, Audiobooks and Current Info in
the native app (`drawer.c`), plus a small hub client (`hub_net.c/h`) that writes
to a socket with `write()` to avoid libhmui symbol interposition. It applies to
the same upstream tree as the face patch. The built `libhmui.so` (361,696 bytes,
MD5 `5fbc06edb0fc4610707d26d924a7abd7`) was installed and physically verified on
the Echo Show 5.
