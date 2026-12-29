# Architecture

## Goals and constraints

The emulator was built to satisfy these constraints from the session:

- Keep the original `Game/` directory untouched.
- Do not spoof the game version; instead implement the missing server
  behaviour for the 0.1.1.11 APK with 0.1.1.17 resource content.
- Keep the offline runtime on-device, using loopback only. The final patched
  APK needs no hosts-file entries beyond localhost and no iptables redirects.
- Preserve real player state across launches/restarts (profile, inventory,
  currency, loadouts, settings, lottery, chat, etc.).
- Make matchmaking work offline with a fake queue and make the resultant
  match actually playable locally without a dedicated game server.

## Runtime topology

All processes run on the Android device and communicate over loopback:

| Port | Process | Protocol | Role |
| ---: | --- | --- | --- |
| 11001/TCP | `dirsrv.py 11001 ... 11002` | custom binary/Protobuf | Dir server: `get_token_req` (2001), forwards/points lobby address at `127.0.0.1:11002`. |
| 11002/TCP | `dirsrv.py 11002 ...` | custom binary/Protobuf | Lobby server: login, all syncs, rooms, fake queue, battle handoff, chat, economy, etc. |
| 8085/TCP | `update_srv.py` | GCloud version protocol | Replays captured handshake, answers version request with "no update", handles pings and Puffer metadata. |
| 8086/TCP | `local_http_srv.py` | HTTP/1.1 | MSDK gateway responses (`announcement/showContext`, generic `code:0` JSON) and optional `puffer_res.eifs`. |
| 8700/UDP | `tconnd_srv.py` (optional) | Captured gcloud handshake | Local fallback responder; **not contacted** in the final offline flow. |

Processes are plain Python scripts using the standard library only (no
protobuf runtime dependency at runtime; protocol bodies are encoded/decoded
manually). On the device, the historical scripts run from Termux's home
(`/data/data/com.termux/files/home/strinova/`), with `work/tmp/` state one
directory above.

## Client-side changes (summary)

The patched APK (`strinova-emu/out/…`, gitignored) contains:

1. **`libUE4.so`** — at file offset `0x53eeb60`, replace the fatal
   "resource corrupted / pak chunk signature check failed" callback with
   `ret` (`c0 03 5f d6`). This lets repacked paks mount.
2. **`libgcloud.so`** —
   - `0xfbc70`: force `CNetwork::GetNetworkState` to return 2 (`online`), so
     GCloud accepts local version checks in airplane mode.
   - `0x20e9b4`: two instructions in `gcloud_dns_localdns` force the
     hostname passed to `getaddrinfo` to the static string `"127.0.0.1"`.
     The configured `UpdateUrl` hostnames remain valid patterns, so GCloud
     config validation passes while connections go to loopback.
3. **`assets/msld/config/msCompanyConfig`** — set `ms_host_online` and
   `ms_host_online_pure` to `http://127.0.0.1:8086/...`.
4. **`pakchunk0`** inside `assets/main.obb.png` — `DefaultGame.ini` changes
   `DirServerIP=127.0.0.1` and `ResVersion=0.1.1.17`.
5. **`pakchunk1`** inside `assets/main.obb.png` — six Lua override modules:
   offline dev login, one-time PC prompt, chat fixes, and fake-queue local map
   entry. Details in [`CLIENT_PATCHES.md`](CLIENT_PATCHES.md).

The OBB is then packed back into the APK, zipaligned, and signed with a debug
key (v1+v2+v3).

## Boot and version/update flow

1. App starts (`SplashActivity` → `GameActivity`), GCloud initialises
   Dolphin/Puffer update checks. The patched `libgcloud.so` forces network
   state online and resolves the update hosts to `127.0.0.1`.
2. `update_srv.py` on 8085 replays the captured handshake and answers the
   version request with captured template protobuf edited to indicate
   "no update", using the right version numbers for app (0.1.1.11) and
   resource (0.1.1.17). Puffer requests receive a local metadata response.
3. MSDK boot HTTP calls go to `local_http_srv.py` on 8086 and receive generic
   success JSON. Privacy/age/consent UI paths are bypassed by the Lua login
   override (`LoginPageBase`/`LoginPageMobile`), which sends a develop-channel
   login directly.
4. Title screen shows `App v0.1.1.11 Res v0.1.1.17` from the patched config
   and bundled resource tree.

## Login and sync flow

1. Client native layer calls `2001 get_token_req` on 11001.
2. `dirsrv.py` (dir instance) replies `2002 get_token_res` with
   `lobby_addr = 127.0.0.1:11002` and a fixed lobby token.
3. Client connects to 11002 and sends `2051 login_req`. The server:
   - optionally sends early tutorial notification (`2403/2416`) before
     `2052 login_res` so the client's one-time Lua cache sees the right guide
     step;
   - returns `2052 login_res` with persisted account/nick/level/icon data;
   - runs a large series of login pushes: player sync, settings, tutorial
     state, unlocks (roles, skins, voices, items, collectibles), salon/OATH,
     battle pass/season, maps/play modes, chat channels/history, mail, store,
     tasks/events, lottery config/info, career/rank data, and finally
     `2057 init_state_sync_finish_ntf`;
   - starts background tickers for guide and player attributes for a bounded
     period (for clients that construct HUD widgets late).
4. The client enters the apartment lobby; Lua prepared proxies consume the
   sync pushes.

Most of the details of each sync live in [`SERVER.md`](SERVER.md) and
[`FEATURES.md`](FEATURES.md).

## State and persistence

Two JSON files hold mutable state, written atomically (`mkstemp` + `fsync` +
`os.replace`) with a process-local `RLock`:

- `player_state.json` (module `player_state.py`): nickname, profile
  customization, equipped skins/weapons/extras, settings, salon settings,
  mail, store purchases, tasks, lottery pools/tickets, chat history, bag
  counts, currencies, proficiency, battle pass stats, etc.
- `tutorial_state.json` (module `tutorial_state.py`): tutorial completion
  flag/source/history and optional confirmation gate mailbox.

`unlocks_data.py` is static generated game data (IDs/default loadouts/maps/
modes/task definitions/level table) created by `gen_unlocks.py` from extracted
CSV JSON. It is generated once and shipped with the server source so the
device does not need the game data dumps.

## Room, fake queue, and local match entry

```
Play menu
  └─ 4001 team_create_req (comb_mode encodes room type + selected modes)
       └─ dirsrv decodes mode/map → 4002 + 4051 map_sync_ntf + 4017 team_info_ntf
            └─ room screen
                 └─ 4092 team_call_ready_req
                      └─ 4093 team_call_ready_ntf + 4021 self ready=1
                           └─ button becomes START MATCHING
                                └─ 3001 match_join_req
                                     ├─ 3002 match_join_res
                                     ├─ 3007 match_join_ntf (ticket, expect=3s)
                                     └─ worker thread waits 3 s → 3005 match_complete_ntf
                                          (10 players: self + 9 bots, ready_left_time=15)
                                           └─ client auto-confirm → 3010 ready_confirm_req
                                                ├─ 3011 ready_confirm_res
                                                ├─ 3012 ready_confirm_ntf (self)
                                                └─ after 0.8 s → 3006 enter_battle_ntf
                                                     ip="offline", port=0, map_id
                                                      └─ Lua RoomCommonMobileProxy
                                                           sees sentinel → resolves
                                                           MapCfg.Scene → OpenLevel
                                                                └─ local UE4 map runs
```

Important design points:

- **Per-connection queue cancellation**: each connection context stores a
  `queue_cancel` event and current ticket. `3003 match_quit_req` sets the
  event and replies `3004`/`3008`; stale worker threads check the ticket.
- **Concurrency safety**: sockets are wrapped in `LockedConn` so worker/ticker
  threads and the main read loop never interleave frames. Message building is
  stateless per handler; shared state reads/writes go through `player_state.py`
  locking.
- **Optional real server handoff**: if `DIRSRV_BATTLE_HOST` is set, `2408`
  tutorial and `3001` matchmaking use the traditional `BATTLE_HOST:PORT`
  response instead of the offline path. The Lua override only triggers on
  `ip == "offline"` or `"local"`, leaving real-server paths intact.
- **Local level loading**: `RoomCommonMobileProxy.lua` gets
  `ConfigMgr:GetMapCfgTableRows():ToLuaTable()[tostring(map_id)].Scene`, falls
  back to `/Game/PaperMan/Maps_MB/Envi_Umeda/Envi_Umeda_Bomb/Envi_Umeda`, logs
  the chosen scene, and opens it after a 0.4 s timer (`OpenLevel(..., true,
  "")`). It also closes the GCloud webview, clears the ticket, updates
  `dsRoomInfo`/room status to `InGame`, and fires `EnterBattleMobileCmd` so
  existing Lua state stays consistent.

## Why the offline build needs no root network tricks

Earlier iterations used a hosts bind mount, iptables `STRINOVA` NAT chain,
`dns_proxy.py`, and a root-run Termux server. Those were needed because the
unmodified 0.1.1.11 client talked to real hostnames. The final APK bakes
loopback targets into `libgcloud.so`, `msCompanyConfig`, and
`DefaultGame.ini`; all traffic is already `127.0.0.1`. The servers bind normal
unprivileged ports. Root was used on the test device for convenience
(deploying files to Termux and inspecting app data), not by the final runtime
protocol.

## Legacy/optional pieces

- `tconnd_srv.py` / `tconnd_fwd.py` / `dns_proxy.py` / `sinkhole.txt`: earlier
  online-assist network tooling, kept for reference/fallback.
- `rules.sh`, `hosts`, `boot_restore.sh`, `device_server_setup.sh`,
  `start_core.sh`: old deployment helpers. Some reference `tconnd2.py` or
  `work/sessions/r12/reply.bin`, which exist only in the private backup, not
  in a clean checkout.
- `re/REPORT.md`: early protocol report. Statements about "no battle server"
  describe the pre-offline situation and are superseded by the local
  `OpenLevel` flow.
