> **AI-generated project / historical snapshot.** This report documents an
> early phase of the reverse-engineering work. Later fixes superseded some
> "open" items (notably: a local fake queue and playable local matches via
> `OpenLevel` now work offline, and the final patched APK needs no hosts/
> iptables tricks). For current documentation see the repository
> [`README.md`](../README.md) and [`docs/`](../docs/), including
> [`docs/AI_DISCLOSURE.md`](../docs/AI_DISCLOSURE.md).

# Strinova reverse-engineering report

Master index for the decompiled Android client and game data of
**Strinova** (`com.idreamsky.strinova`, UE 4.25.4, version 0.1.1.11 /
content 0.1.1.17), produced to reimplement the login/lobby protocol in the
local server under `strinova-emu/`.

Everything in `re/` is derived from the shipped APK (`main.obb.png` base
paks + the 77 downloaded Puffer paks). Nothing here modifies the working
local server; the only runtime injection point remains `pakchunk1020`.

## Documents

| document | contents |
| --- | --- |
| [`report/apk_flow.md`](report/apk_flow.md) | Java startup, MSDK bridge, GCloud/Puffer/Dolphin update layers, config values |
| [`report/native_flow.md`](report/native_flow.md) | `libUE4`/`libgcloud` exports, wire format, native login/lobby/battle flow |
| [`report/protocol_catalog.md`](report/protocol_catalog.md) | all 1,186 command-bound messages + 360 unbound structs, fields, source file |
| [`report/protocol_usage.md`](report/protocol_usage.md) | which commands Lua sends/registers, at which file:line, which response fields it reads |
| [`report/datatables.md`](report/datatables.md) | DataTable inventory, Lua `ConfigMgr:Get*TableRow()` → table mapping |
| [`proto/src/`](proto/src/) | 50 reconstructed `.proto` files (validated against the embedded FileDescriptorSets) |
| [`proto/catalog.json`](proto/catalog.json) | machine-readable catalog (id, NID, Lua name, fields, response id) |
| [`proto/usage.json`](proto/usage.json) | machine-readable Lua usage map |
| [`proto/lobby_protocol.py`](proto/lobby_protocol.py) | generated `CMD_TO_MESSAGE` map for the local server |

## Tree layout

| path | size | contents |
| --- | ---: | --- |
| `re/apk/jadx/` | 44 MB | 7,998 decompiled Java files |
| `re/apk/apktool/` | 1.3 GB | decoded manifest/resources/`assets` (includes `main.obb.png`) |
| `re/apk/native/lib/arm64-v8a/` | 214 MB | 47 ELF libraries (incl. 169 MB `libUE4.so`) |
| `re/lua/src/` | 30 MB | 4,499 decompiled Lua files (`PM/Content/Script/...`) |
| `re/lua/listings/` | — | unluac disassembly listings |
| `re/proto/` | 5.5 MB | 50 `.proto`, catalog, usage, Python bindings |
| `re/ue/obb/` | 1.1 GB | original base paks from `main.obb.png` |
| `re/ue/base/` | 1.7 GB | unpacked base paks (pakchunk 0,1,2,3,5,10,11,300) |
| `re/ue/by_chunk/` | 11 GB | 77 unpacked downloaded paks (171,278 files) |
| `re/ue/json/` | 52 MB | 636 DataTables → 50,836 rows of compact JSON |
| `re/native/` | — | Ghidra project/log for `libgcloud_skipapp3.so` |
| `re/report/` | 0.5 MB | this report set |

## Headline findings

### Client / SDK

- Launcher is `SplashActivity` → `GameActivity` (UE4 `NativeActivity`);
  `GameApplication` bootstraps MSDK before any activity.
- Login is **native**, not Lua: MSDK (Java) → `I18NMsldSdkBridge` →
  `libUE4.so` → dir server `get_token_req` (2001) → lobby
  `login_req` (2051).
- Three update/verification layers exist (`Dolphin` app, `Dolphin`
  resource, `Puffer` resource); all live in `libgcloud.so`. The Puffer eifs
  MD5 check is the effective content gate and is patched at
  `libgcloud+0x416db4` so the staged content tree mounts.
- Base paks ship inside the APK as `assets/main.obb.png` (a ZIP), so a
  repacked APK does not need re-signing for a rooted device install.

### Protocol

- Wire format: `[u16le total][u16be seq][u32le msg_id][u32le result][protobuf]`.
- Dir server TCP **11001**, lobby TCP **11002**.
- 50 proto files reconstructed; 1,595 messages total; 1,186 bound to
  command ids; 360 unbound structs; 11 `NID_*` ids with no Lua binding;
  0 schema mismatches. `protoc` compiles the reconstructed tree cleanly.
- 877/1,186 commands are referenced by Lua (458 send sites, 587
  register sites); the rest are native-only, including login, matchmaking
  and battle handoff.
- Core Lua network layer:
  `base/network/LuaServiceHandle.lua` and
  `base/global/ProtobufMgr.lua`.

### Login handshake

```
MSDK → open_id/access_token
2001 get_token_req  {open_id, device_id}
2002 get_token_res  {code, lobby_access_token, lobby_addr, ping_list}
2051 login_req      {open_id, access_token, lobby_access_token, platform_id, ...}
2052 login_res      {code, account_id, player}
... server-driven sync ...
2057 init_state_sync_finish_ntf
```

`get_lobby_info_req` (2003) / `get_lobby_info_res` (2004) is a second
native exchange (`magic_code → addr_list`), typically for a cluster
address.

### Battle / tutorial

```
3001 match_join_req → 3002 match_join_res
3005 match_complete_ntf → 3006 enter_battle_ntf {ip, port, room_id, token}
2408 player_guide_battle_req → 2409 player_guide_battle_res {ai_host, ai_port, room_id, token}
```

`enter_battle_ntf` and `player_guide_battle_res` are handled natively. The
client then opens a separate connection to the UE4 dedicated server with
the returned token. **No battle server exists in this workspace**, so
tutorial matches and real matches cannot be completed yet; the Lua
`NewPlayerGuideProxy` patch only skips the Lua-side guide, not the native
tutorial match.

### Game data

- 636 DataTable assets parsed from the base + downloaded paks into
  `re/ue/json/` (50,836 rows, 318 distinct row structs, 0 parse failures).
- 122/132 Lua `ConfigMgr:Get*TableRow()` getters map to a table asset;
  10 have no matching asset (code constants or C++-built rows).
- The lobby motherlode is `pakchunk3/PM/Content/PaperMan/CSV` (324 tables),
  including `ReqPendingCfg`, `Item`, `ItemIdInterval`, `Activity*`,
  `BattlePass*`, `Role*`, `Weapon`, `MapCfg`.
- JSON schema: `asset`, `source`, `engine`, `struct_name`, `row_count`,
  `fields` (name → UE type), `rows` (one object per row, key `Name`).
  Arrays are JSON arrays, maps are `[{key,value}]`, enum bytes are names.

## Reproducing the artifacts

```sh
# APK / Java
jadx -d re/apk/jadx <apk>
apktool d -o re/apk/apktool <apk>

# Lua (unluac 5.4)
java -jar /tmp/unluac/unluac.jar <in.luac> > <out.lua>

# base paks (main.obb.png is a ZIP)
unzip -q re/apk/apktool/assets/main.obb.png -d re/ue/obb
./bin/repak -a $PAK_KEY unpack -q -f -o re/ue/base/pakchunkN \
    re/ue/obb/PM/Content/Paks/pakchunkN-Android_ASTC.pak

# downloaded paks (already extracted at re/ue/by_chunk)

# proto
python3 re/proto/fds2proto.py
python3 re/proto/build_catalog.py
python3 re/report/analyze_protocol_usage.py

# DataTables
find re/ue/by_chunk re/ue/base -name '*.uasset' -print0 \
  | xargs -0 grep -l -a -m1 'DataTable' | sort > /tmp/datatables_all.lst
tools/dotnet8/dotnet tools/uasset2json/bin/Release/net8.0/uasset2json.dll \
  --batch /tmp/datatables_all.lst re/ue/json VER_UE4_25
python3 re/report/build_gamedata_report.py
```

`PAK_KEY=0x7456667CCC6BF87AAD3DAA2DDAC3B02564C5B9D74565BB36645C46AC210CDE40`.
Use `VER_UE4_25` for UAssetAPI to match the APK's 4.25.4 engine; 4.27
happens to parse the same tables but 4.25 is the correct version.

## Local server status (`strinova-emu/tools/dirsrv.py`)

Working:

- 2001 → 2002 with `lobby_addr` pointing at `127.0.0.1:11002` and a
  fixed token.
- 2051 → 2052 with a valid `account_id` + `player`.
- Server-driven sync after login: role cfg/sync, role skin, player sync,
  setting sync, credit info; then `2057`.
- 2063/2064 player create, 2304/2305 player setting, 6900/6901
  achievements, 11132/11133 social list, 11518/11519 shop cfg, several
  empty-list sync handlers.
- Generic `REQ2RES` fallback: any known `NID_*_REQ` gets the correct
  response id (hardcoded map first, then `catalog.json`'s `response_id`)
  so unknown panels do not hang.
- Schema-aware generic replies (`DIRSRV_SCHEMA=1`, the default): the body
  is generated from `re/proto/catalog.json` + `re/proto/usage.json` and
  fills exactly the scalar fields the Lua handler reads (`code=0`,
  `is_end=1`, typed defaults), instead of a bare `code=0`. Set
  `DIRSRV_SCHEMA=0` to restore the old behaviour.
- Opt-in battle handoff (`DIRSRV_BATTLE_HOST` / `_PORT` / `_TOKEN` /
  `_ROOM`): answers `player_guide_battle_req` (2408) with a
  `player_guide_battle_res` (2409), and `match_join_req` (3001) with
  `match_join_res` (3002) followed by `match_complete_ntf` (3005) and
  `enter_battle_ntf` (3006). Disabled by default because no UE4 DS is
  shipped here.
- `responses.json` hot-reloadable overrides for tuning individual
  responses without restarting.

Still open:

- Verify the schema-aware defaults against a live client (the current
  device is offline); in particular nested messages are emitted as empty
  messages, so handlers that read sub-fields of a nested struct may still
  need explicit handlers.
- Match/tutorial handoff needs a reachable UE4 DS; the opt-in env vars
  only produce the handoff messages, they do not emulate the battle.
- Device verification: `adb` device `3B659R00RHQ00000` is currently
  disconnected, so the deployed `pakchunk1020` shim and current
  lobby/tutorial behavior could not be re-verified.

## Known blockers

1. **No UE4 battle server.** Tutorial and real matches require a DS that
   speaks the token handshake in `enter_battle_ntf` /
   `player_guide_battle_res`.
2. **Native tutorial handoff.** Patching Lua `NewPlayerGuideProxy` cannot
   bypass the native `player_guide_battle_res` path.
3. **Puffer eifs gate.** Mounting local content requires the
   `libgcloud` `0x416db4` patch (documented in `strinova-emu/NOTES.md`).
4. **Device offline.** No on-device verification until the tablet
   reconnects.

## Key configuration values

| key | value |
| --- | --- |
| package / version | `com.idreamsky.strinova` / `0.1.1.11` (code 41) |
| engine / project | `4.25.4` / `PM` |
| dir server | `klbqom-prod-dir.strinovam.com:11001` |
| dir audit | `klbqom-tishen-dir.strinovam.com:11001` |
| GCloud GameId / Key | `26894530` / `1a34fea810cb430547c4d735d775622e` |
| TDM AppId / AppKey | `26894530` / `bee7313332a88b053071f89d6a4cddd3` |
| MSDK app id | `700018` (`GG0S0N10000`) |
| Dolphin channel | `1001735` |
| Dolphin/Puffer content | `0.1.1.17` |
| `ClientVersion` | `181131` |
| Puffer URL | `pre-puffer.58745941-11-2.gcloudgbs.com` |
| Dolphin URL | `download.26894530-1-1.dmpplat.com` |
