# Rollback

Rollback has three independent layers. Choose the smallest layer that fixes the
problem. No firmware, boot image, vendor binary, private backup, credential or
user data is stored in this repository.

## 1. Echo conversion / Echo Dot Assist

Kayock Show `v0.1.0` does not modify the Echo filesystem, boot image, renderer,
wake-word models or Android packages. If you need to undo the upstream
conversion, use the Echo Dot Assist recovery and uninstall procedure for
`checkers` at the pinned upstream commit:
<https://github.com/Gamer92000/echo-dot-assist/tree/b4016c4371298fbbaeee1867ddc8322161757c41/devices/checkers>.

- Follow the upstream guide's functional uninstall and recovery steps.
- Keep a private backup of your own device files and firmware outside this
  repository; do not publish them.
- Do not write bootloader partitions (`lk`, `preloader`, `tee1/tee2`). A full
  stock restore is high risk and should follow the upstream/XDA procedure with
  the matching `checkers` firmware only.
- If the Echo is still on its original stock partition layout and only software
  services were added, stopping/removing the local services and Home Assistant
  integrations is usually enough.

## 2. Native face prototype

The prototype was **never installed** on the Echo. If a future owner-approved
deployment replaces native UI files:

1. Stop `hassmic` on the Echo.
2. Restore the backed-up native UI files from your private backup (kept outside
   this repository).
3. Verify their hashes match the recorded pre-deployment values.
4. Restart `hassmic` and check the wake/voice pipeline and native face.

No firmware or boot-image flash is involved. If you never deployed the
prototype, no action is needed.

## 3. Kayock Show gateway, hub, personality and Home Assistant layer

Keep a private pre-change backup of your local configuration and HA files
outside the repository. To roll back the application layer:

1. Stop the services you started (gateway, hub, Home Assistant) using your
   service manager or terminal; do not stop unrelated services.
2. Restore your previous copies of:
   - `assist/assist_gateway.py`, `assist/personality.py`, `assist/hub/kayock_hub.py`;
   - `assist/config.json`, `assist/hub/config.json` (your local, untracked configs);
   - Home Assistant `configuration.yaml`, `automations.yaml`,
     `rest_commands.yaml` or your previous HA backup.
3. Remove local runtime state only if you want to reset it:
   `assist/personality_state.json`, `assist/hub/state.json`,
   `assist/hub/radar_cache.gif`. These are untracked and contain user data; keep
   or delete them as appropriate.
4. Start the services again and check:
   - `http://127.0.0.1:8788/health` (gateway);
   - `http://127.0.0.1:8098/healthz` or your hub bind address;
   - Home Assistant config check and logs.
5. Run the offline checks from the repository root:

```bash
python3 assist/test_offline.py
python3 -m unittest discover -s tests -v
```

### Faster partial rollback

- To disable only the personality layer temporarily, use the hub API
  `POST /api/personality/power` with `{"enabled": false}` or the voice command
  `personality off`. With personality off, gateway chat requests are forwarded
  unchanged.
- To return to the default profile, select `normal mode` / `default mode`.
- To remove only the local voice triggers, remove the `kayock_*` automations and
  `kayock_voice_*` REST commands from your Home Assistant config and reload.
- To roll back repository code for a later release, use Git to check out the
  previous tag (for example `git checkout v0.1.0`) in a separate checkout or
  deployment directory, after backing up your untracked local configs.

### Native-face prototype rollback note

If you later apply `assist/native-face-prototype/face-expression.patch` and
build a replacement renderer, restore the private pre-deployment native UI
files and verify hashes as described in
[`../assist/native-face-prototype/README.md`](../assist/native-face-prototype/README.md).
