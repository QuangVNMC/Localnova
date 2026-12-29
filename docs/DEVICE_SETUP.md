# Device deployment runbook

Tested environment: OnePlus PKG110, Android 17, arm64-v8a, rooted with
KernelSU, adb serial `3B659R00RHQ00000`, screen `2780x1264` landscape. App
package `com.idreamsky.strinova`, version `0.1.1.11` (versionCode 41),
resource content `0.1.1.17` (77 Puffer paks).

The final offline runtime does **not** require hosts edits, iptables, DNS
proxies, or root-only network redirection. Root was used on the test device
for convenience (deploying to Termux, inspecting state via `su`), while the
servers themselves are ordinary Termux/Python processes listening on loopback.

## 1. Prerequisites on device

- The original 0.1.1.17 resource content in external app files
  (`/sdcard/Android/data/com.idreamsky.strinova/files/PufferResUpdate/` and
  related directories). Back it up before uninstalling/reinstalling the app;
  Android removes external app data on uninstall.
- **Termux** with Python 3 installed (tested with Python 3.14). For
  convenience the device used
  `/data/data/com.termux/files/home/strinova/` for scripts and logs; state
  defaults to `../work/tmp/` relative to the script directory
  (`/data/data/com.termux/files/home/work/tmp/`).
- `adb` access from the host, and root (`su`) if you want to push files
  directly into Termux's private home as the session did.

## 2. Install the patched APK

The patched APK is debug-signed. Android refuses to update an app with a
different signing key, so uninstall the official install first (back up app
data/resources if needed), then:

```sh
adb install strinova-emu/out/strinova-0.1.1.11-offline-patched.apk
# Subsequent debug-signed rebuilds:
adb install -r strinova-emu/out/strinova-0.1.1.11-offline-patched.apk
```

Launch:

```sh
adb shell am start -n com.idreamsky.strinova/com.epicgames.ue4.SplashActivity
```

(`GameActivity` is not exported; `SplashActivity` is the launcher.)

First launch flow:

1. Title screen shows `App v0.1.1.11 Res v0.1.1.17`.
2. Tap **Log In** (in the tested resolution around `x=1388, y=990`).
3. Answer the one-time "Have you played Strinova on PC?" question (CONFIRM
   around `1388, 1113`); it writes marker files and is skipped on later
   launches.
4. On a fresh server profile, the naming page appears; enter a nickname and
   confirm (`2406`). The lobby opens.
5. On relogin, the client goes straight to the lobby.

Manual taps are resolution-specific; `strinova-emu/tools/tap_login.sh` has the
tested coordinates and optional `CONFIRM_TAP`/`SKIP_TAP` overrides, but that
script was written for the earlier online-assist flow (it taps consent/MSDK
screens that the final APK no longer shows). Use it as a coordinate reference,
not as a required step.

## 3. Deploy the offline server files

Files needed on the device (copy to Termux home, e.g.
`/data/data/com.termux/files/home/strinova/`):

- `dirsrv.py`, `player_state.py`, `tutorial_state.py`, `unlocks_data.py`
- `update_srv.py`, `upd_s1.bin`, `upd_s3.bin`
- `local_http_srv.py`
- optionally `tconnd_srv.py`, `tconnd_reply.bin`
- `responses.json` (empty `{}` by default; hot-reloadable overrides)

Also make `re/proto/catalog.json` and `re/proto/usage.json` available at
`<tools dir>/../../re/proto/` (or `../work/` relative to `dirsrv.py`) for
schema-aware fallback. On the device session these were placed appropriately;
if absent, `dirsrv.py` falls back to bare `code=0` responses (some panels will
be less complete).

Example deployment from the host (adjust Termux paths):

```sh
A="adb -s 3B659R00RHQ00000"
$A push strinova-emu/tools/dirsrv.py /data/local/tmp/dirsrv.py
$A push strinova-emu/tools/player_state.py /data/local/tmp/player_state.py
$A push strinova-emu/tools/tutorial_state.py /data/local/tmp/tutorial_state.py
$A push strinova-emu/tools/unlocks_data.py /data/local/tmp/unlocks_data.py
$A push strinova-emu/tools/update_srv.py /data/local/tmp/update_srv.py
$A push strinova-emu/tools/upd_s1.bin /data/local/tmp/upd_s1.bin
$A push strinova-emu/tools/upd_s3.bin /data/local/tmp/upd_s3.bin
$A push strinova-emu/tools/local_http_srv.py /data/local/tmp/local_http_srv.py
# Then copy into Termux home and chown to Termux's uid (or use Termux itself).
```

## 4. Start the offline stack

On the device (Termux shell; commands assume cwd is the directory containing
the scripts):

```sh
python dirsrv.py 11001 d1.log 11002 > d1.out 2>&1 &
python dirsrv.py 11002 d2.log         > d2.out 2>&1 &
python update_srv.py /data/local/tmp  upd.log > upd.out 2>&1 &
python local_http_srv.py 8086 http.log       > http.out 2>&1 &
```

Notes:

- `update_srv.py` takes a template directory as arg 1
  (`/data/local/tmp` in the session; it needs `upd_s1.bin` + `upd_s3.bin`).
- `local_http_srv.py` takes `[port] [log] [optional eifs path]`. The 11 MB
  `puffer_res.eifs` is not tracked; the client accepted the advertised md5
  without downloading it in the verified flow. If you have a local copy, pass
  its path as the third arg.
- `tconnd_srv.py 8700 /path/to/tconnd_reply.bin tconnd.log` is optional and
  was not contacted in the final flow.
- Check listeners: `ss -tln | grep -E '1100[12]|808[56]'` (or `netstat`).
- Logs: `d1.log`/`d2.log` (protocol traffic), `upd.log`, `http.log`; files are
  opened append-mode by the scripts.

## 5. Verify offline operation

1. Enable airplane mode; confirm only `lo` is up (no Wi-Fi/cellular).
2. Confirm `/system/etc/hosts` only has localhost entries (if you previously
   used the old hosts bind mount, flush it).
3. Confirm no `STRINOVA` iptables NAT rules remain.
4. Launch the patched APK, log in, and check `d2.log` for login sync,
   `4051`/`2315`, `2057`.
5. Play menu → Challenge/Ranked → GO → Ready Up → START MATCHING:
   - expect `4092`, `3001`, `3002`, `3007`, `3005`, `3010`, `3011/3012`,
     `3006 ip=offline` in `d2.log`;
   - expect the ENTERING prepare screen with 5 player cards; after
     auto-confirm the selected map loads locally.

## 6. State, backup, and reset

Default state paths (relative to server script directory):

- `../work/tmp/player_state.json` — live profile/economy (override
  `PLAYER_STATE`).
- `../work/tmp/tutorial_state.json` — tutorial state (override
  `TUTORIAL_STATE`).
- `../work/tmp/tutorial_confirm` — optional gate mailbox.

Backup/restore (device paths used in the session):

```sh
# backup
adb shell "su 0 cat /data/data/com.termux/files/home/work/tmp/player_state.json" \
  > player_state.backup.json
# restore
adb push player_state.backup.json /data/local/tmp/player_state.json
adb shell "su 0 cp /data/local/tmp/player_state.json /data/data/com.termux/files/home/work/tmp/player_state.json"
```

CLI helpers:

```sh
python player_state.py status     # show nick/level/summary
python player_state.py name Nova  # set nickname
python tutorial_state.py status
python tutorial_state.py done     # complete + release gate
```

To reset progress, stop the server, move/delete the two JSON files, restart.

## 7. Updating server scripts without losing state

The state files live outside the script directory (`work/tmp`), so replacing
`dirsrv.py`/`player_state.py`/`unlocks_data.py` and restarting the processes
preserves profile/economy state. Restart commands used in the session:

```sh
pkill -f dirsrv.py
python dirsrv.py 11001 d1.log 11002 > d1.out 2>&1 &
python dirsrv.py 11002 d2.log > d2.out 2>&1 &
```

Avoid killing the Termux process itself; the app reconnects on its next
heartbeat/relogin or on relaunch.

## 8. Legacy scripts (online-assist / earlier rooted setup)

The `tools/` directory still contains scripts from the earlier online-assist
phase:

- `device_server_setup.sh` — pushes scripts, starts `dirsrv` + `tconnd2.py`,
  sets up iptables rules (`rules.sh`), optional `dns_proxy.py`. References
  `../work/sessions/r12/reply.bin` and `tconnd2.py`, which are in the private
  backup and **not** in a clean checkout.
- `start_core.sh`, `run_servers.sh` — start `dirsrv` + `tconnd2.py`.
- `boot_restore.sh` — after reboot, re-binds a hosts file, re-applies NAT
  rules, kills/starts servers. Requires root, `/data/local/tmp/{hosts,rules.sh,start_core.sh}`
  and the legacy `tconnd2.py`.
- `rules.sh` — iptables `STRINOVA` NAT chain for 11001/11002/8700.
- `hosts` — localhost + `klbqom-prod-dir.strinovam.com → 127.0.0.1` (needed
  only by the unpatched client / earlier setup).
- `dns_proxy.py`, `sinkhole.txt`, `udp_probe.py`, `udpcap.py`, `udp_reach.py`,
  `tconnd_fwd.py`, `tconnd_server.py` — earlier network analysis/tools.

The final patched APK does not use these. They are kept for historical
reference and fallback experiments. Do not run `boot_restore.sh` expecting it
to work without restoring the private backup files first.

## 9. Troubleshooting

| Symptom | Check |
| --- | --- |
| App stuck at update/offline error | `update_srv.py` on 8085 and templates `upd_s1.bin`/`upd_s3.bin` present; patched `libgcloud.so` is in the installed APK. |
| Login/network errors | `dirsrv.py` on 11001 and 11002; patched `DirServerIP=127.0.0.1` in APK's pakchunk0; check `d1.log`/`d2.log`. |
| Title shows old version / weird resources | Installed APK has patched OBB; uninstall previous app and reinstall debug-signed build; resource content version 0.1.1.17 must be present. |
| PC question every launch | Marker files not writable (app data / external files); check `WhetherPlayPageMobile` override is in pakchunk1. |
| Start button runs guidance instead of queue | Server `2482`/`2481` guide battle list must include `[1,2,3,4,6]`; update `dirsrv.py` and restart. |
| Queue find never appears | `DIRSRV_FAKE_QUEUE` not `0`; check logs for `3001` then `3005`. |
| Stuck on prepare screen | Auto-confirm sends `3010`; check `FAKE_QUEUE_READY_SECONDS`; a manual confirm tap may be needed if auto-confirm is delayed. |
| Map loads but no HUD / wrong map | Verify `3006` has `ip="offline"` and `map_id`; check Lua log / logcat for `OpenLevel` errors. |
| Changes to server state not saved | Check Termux storage/uid permissions on `work/tmp`; `PLAYER_STATE` path; atomic writes. |
| App crashes on launch after other APK mods | Restore original libs/APK backup; debug-signed install must match OBB; `Game/` original kept pristine. |
