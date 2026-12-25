# Security, privacy and excluded material

## Privacy model

- Voice capture, wake-word detection, speech-to-text, chat inference, TTS and
  personality state are local to the Echo and local network.
- The gateway forwards only to the endpoints configured in your local
  `assist/config.json`. No cloud AI service is included or called by the
  default local path.
- Home Assistant, the hub, timers, reminders, grocery list, recipes and
  personality state stay on the local host.
- Optional external calls: Open-Meteo weather requests (when the hub fetches
  weather) and NWS radar imagery (when the hub fetches radar). Disable or
  change these URLs if you want a fully offline setup.
- The upstream Echo Dot Assist firewall/lockdown must remain in place so the
  Echo does not contact Amazon.

## Deliberately excluded from this repository

The public release does **not** contain, and must not contain:

- Echo firmware images, stock/patched boot images, vendor binaries, APKs,
  Android libraries, `libhmui.so`, `screen.dex`, `adbd`, `magiskpolicy`, TWRP,
  Magisk, qemu, platform-tools or unlock packages;
- wake-word models, speech models, chat model weights, voice models, ONNX
  files, GGUF files or other large model artifacts;
- copyrighted audio, generated TTS files, recordings, sleep/pet recordings or
  media files;
- Wi-Fi credentials, SSIDs, API tokens, Home Assistant long-lived tokens,
  passwords, session cookies, TLS private keys, signing keys, certificates or
  environment files;
- private identifiers such as Echo serial numbers, device IDs, account IDs,
  MAC addresses, private hostnames, personal usernames or file paths from the
  lab host;
- live LAN IP addresses, live router/firewall configuration or private network
  topologies;
- Home Assistant `.storage/` (auth, users, entity registry, encryption keys),
  logs, caches, TTS cache, backups, private rollback archives or user records;
- Kiosk Satellite or Simple Keyboard binaries/source (only links and credits are
  provided).

## Template and placeholder policy

- Example configs use loopback addresses (`127.0.0.1`) and documentation IP
  `192.0.2.10` in the Home Assistant template.
- Entity IDs use placeholders such as `media_player.echo_show_5_media_player`.
- Secrets belong in `/etc/kayock-show/` (or your own private directory), mode
  `600`, outside Git.
- `assist/config.json`, `assist/hub/config.json`, runtime state files,
  `.storage/`, tokens, keys, certificates, logs and media are ignored by
  `.gitignore`.

## Network exposure

- The gateway and hub default to loopback. Bind the hub to a LAN address only
  on a trusted network when needed by the Echo or Home Assistant.
- Keep Home Assistant on the LAN; never port-forward it to the internet.
- Do not expose the hub or gateway to untrusted networks. The hub has no
  user-authentication layer and is intended for a trusted household LAN.
- Use the upstream Echo Dot Assist firewall/lockdown rules as instructed; do
  not weaken them.

## Before committing a change

1. Run `git status --ignored` and review every staged file.
2. Search the tree for IP addresses, tokens, keys, serials, hostnames, live
   entity IDs and personal data.
3. Confirm no firmware, binary, model, audio or archive file is staged.
4. Run `python3 assist/test_offline.py` and
   `python3 -m unittest discover -s tests -v`.
5. Keep upstream licences/notices in `LICENSES/` and update
   `THIRD_PARTY_NOTICES.md` if you add or adapt material.

This repository's history was scanned for secrets and licensing issues before
the `v0.1.0` push. The live lab system was not modified by the public release
preparation.
