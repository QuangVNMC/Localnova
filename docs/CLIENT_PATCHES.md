# Client patches and APK build pipeline

The final artifact is `strinova-emu/out/strinova-0.1.1.11-offline-patched.apk`
(local, gitignored). It keeps package `com.idreamsky.strinova`, version
`0.1.1.11` / versionCode `41`, and is signed with the debug key at
`strinova-emu/tools/debug.keystore` (alias `androiddebugkey`, store/key
password `android`, v1+v2+v3).

This document records every client-side change and the build steps used.

## 1. Native library patches

Original 0.1.1.11 files (for reference):

| Library | Original MD5 | Size | Patched MD5 |
| --- | --- | ---: | --- |
| `lib/arm64-v8a/libUE4.so` | `6ce73e46181d9a772b02bdecc2417998` | 176,686,200 | `775e18c3ce685b7629b214e4efd924e0` |
| `lib/arm64-v8a/libgcloud.so` | `55c1fe0d973e06b4ef8120bb66f69c8f` | 11,307,720 | `cb5d79fd824d4463c00cfea5c9532bf9` |

### `libUE4.so`

- **Offset `0x53eeb60`**: replace the fatal "game resource file is corrupted
  / pak chunk signature check failed" callback entry with `ret`
  (`c0 03 5f d6`). Without this patch, repacked paks load far enough to invoke
  the signature check and the process aborts with SIGABRT in
  `FChunkCacheWorker` (message string around `0x288b96c`).
- This weakens the pak integrity check globally; only use the patched library
  for a private offline client.

### `libgcloud.so`

1. **Offset `0xfbc70`** — `CNetwork::GetNetworkState`: write
   `40 00 80 52 c0 03 5f d6` (`mov w0,#2; ret`) so the function reports
   "online" in airplane mode. Without it, GCloud refuses the version
   connection when no network interface is up.
2. **Offset `0x20e9b4`** — in `gcloud_dns_localdns` before `getaddrinfo`,
   replace `mov x0,x23; bl AString::c_str` with two instructions:
   `adrp x0,0x7b0000` + `add x0,x0,#0xe05` so `x0` points to the static
   `"127.0.0.1"` string inside `libgcloud.so`. The configured `UpdateUrl`
   hostnames stay the original `download.26894530-1-1.dmpplat.com` /
   `puffer.26894530-11-1.dmpplat.com` patterns, so GCloud config validation
   still passes while connections always go to loopback. Using
   `localhost`/`127.0.0.1` directly as `UpdateUrl` fails config validation
   with `[154140707]`.

A patched `libgcloud.so` is staged at
`strinova-emu/build/work2/stage/lib/arm64-v8a/libgcloud.so` (gitignored).

## 2. `assets/msld/config/msCompanyConfig`

Set online endpoints to loopback (staged copy MD5
`4ce3f913478b2f93bd26bba96909a162`):

```json
{
  "ms_host_online": "http://127.0.0.1:8086/public-gateway",
  "ms_host_online_pure": "http://127.0.0.1:8086",
  ...
}
```

The other environments (`sandbox`, `test`, `develop`) are left as shipped.
`local_http_srv.py` on 8086 answers boot announcement/connectivity requests.

## 3. `assets/main.obb.png` (a ZIP of base paks)

The OBB is rebuilt as a stored (uncompressed) ZIP, preserving all untouched
entries and timestamps where practical, replacing only the changed paks. The
`.sig` sidecar files are left unchanged; signature verification is what the
`libUE4` patch neuters.

### `PM/Content/Paks/pakchunk0-Android_ASTC.pak`

Patched inside `DefaultGame.ini`:

- `[/Script/PMGame.PMOnlineServiceHandle_Dir] DirServerIP=127.0.0.1`
  (dir server now localhost without hosts/iptables).
- `[DolphinAndroidSection] ResVersion=0.1.1.17` (title shows
  `App v0.1.1.11 Res v0.1.1.17` on a fresh install without Saved/Game.ini).

The rebuilt pakchunk0 MD5 is
`abaf2914b18494ba649b818bfb8aa0d8`. The original was repacked with
`repak -a <key>` (AES key from the game's `libUE4.so`; not included here) to
read/extract paks.

### `PM/Content/Paks/pakchunk1-Android_ASTC.pak`

Base: unpacked original pakchunk1 (4,511 Lua script files, XOR-obfuscated Lua
5.4 bytecode). Six files are replaced with our modified Lua compiled by Lua
5.4.7 `luac -s` and XOR-obfuscated with the same 256-byte key from
`tools/decrypt_lua.py`:

```
PM/Content/Script/Business/Login/ViewComponents/LoginPageBase.lua
PM/Content/Script/Business/Login/ViewComponents/Mobile/LoginPageMobile.lua
PM/Content/Script/Business/Login/ViewComponents/Mobile/WhetherPlayPageMobile.lua
PM/Content/Script/Business/Chat/Proxies/WorldChatProxy.lua
PM/Content/Script/Business/ChatNew/Mediators/Mobile/ChatChannelPageMobileMediator.lua
PM/Content/Script/Business/Room/Proxies/RoomCommonMobileProxy.lua
```

The readable source for the overrides is in `strinova-emu/tools/offline_lua/`.
Final pakchunk1 MD5: `b7c4a425a700c8c75377b87f102053ac` (17,746,123 bytes,
4,511 entries, V9/Zlib, mount point `../../../PM/`).

### Final OBB and APK

- `strinova-emu/build/queuefix/main.obb.new` MD5
  `e5c062de8ed9a8f08e4b4a17b5e384b6` (1,023,464,582 bytes; all entries STORED,
  `main.obb.png` entry replaced).
- `strinova-emu/out/strinova-0.1.1.11-offline-patched.apk` MD5
  `1a0b2e1c6f521831f79d4735f3159460` (1,122,863,075 bytes), `.idsig` MD5
  `e19ab39d23cb5caa2fcec35c53015c03`.

## 4. Lua override details

All six files are derived from decompiled game Lua (Lua 5.4) and adapted for
offline operation. They are tracked in the repo for documentation/rebuild;
the game-derived baseline remains the property of the game owners.

### `LoginPageBase.lua`

- `OnClickedLogin()` no longer requires the privacy policy checkbox.
- Sets `GameInstance:SetLoginIsSkipSequence(true)` and calls
  `NewPlayerGuideProxy:SkipLoggingStep()`.
- Fills `Txt_OpenId` with the fixed dev open_id
  `95be8ae9fa454920d5e5f58bab7700abef0e6464fd03b40b649e00ac6d47a831` and
  `Txt_Token` with `012345678`, then sends
  `NotificationDefines.Login.NtfDoLogin` with `LoginChannelType.LCT_Develop`.
- Bypasses MSDK guest login entirely (no network, no consent UI).
- `OnClickedLoginSkipSequence()` performs the same skip-sequence/login
  without writing the credential fields.

### `LoginPageMobile.lua`

- `ShowLoginPage`, `OnClickEnter`, and `OnClickedLoginSkipSequence` all call
  `self:OnClickedLogin()`, so the title-screen buttons go straight into the
  patched dev login.

### `WhetherPlayPageMobile.lua`

- Native login opens the "Have you played Strinova on PC?" page on every
  launch; there is no server flag for it.
- Override checks marker files
  `/data/data/com.idreamsky.strinova/files/.has_played_pc` and
  `/sdcard/Android/data/com.idreamsky.strinova/files/.has_played_pc`.
- If missing: page behaves normally; confirming writes `1\n` to both markers,
  logs the analytics event, and calls `LoginSubSystem:StartGuideStep()`.
- If present: `OnOpen` collapses the page, polls until guide/prepare data is
  ready (needs the `6101` prepare map, current role, and `8002` role
  settings), then calls the same confirm routine. Calling confirm too early
  used to leave the lobby without role data; waiting fixes that.

### `WorldChatProxy.lua`

- Adds fallback region names (`6 = North America`, 1..5 East
  Asia/Southeast Asia/Europe/South America/Oceania, otherwise `"Area <id>"`)
  because `ConfigMgr:GetRegionChannelName` / `CyRegionChannelNameTableRow` is
  missing in this content set.
- Makes language name and `GetBattleArea` lookups safe.
- Keeps own messages from history polls so persisted sent messages survive
  relogin (the preview still ignores own messages).

### `ChatChannelPageMobileMediator.lua`

- Adds `EnsureChatHistory()` to lazily initialise per-channel/message-tab
  history maps before `CacheNewMsgToHistoryMsg`, `OnSelectionMsgTab`,
  `LoadPublicChannelHistoryMsg`, `CreateChatGroup`, and a timer after
  registration. Without it, the missing region-name config caused a Lua error
  during `ActivateChatChannel`, leaving `historyMsgMap = {}` and dropping all
  incoming messages.
- `GetGroupChatList` handler calls `CreateChatHistory()` and
  `SetChannelMsgUpdateSpeed()` so Region/Language poll immediately.
- Region/language name fallbacks; language mapping fixed (`en=2`,
  `zh-Hans=1`, `ja=3`, `ko=4`, ...).

### `RoomCommonMobileProxy.lua`

In `OnNtfStartGame(data)`:

- If `data.code == 0` and `data.ip` is `"offline"` or `"local"`:
  - best-effort close GCloud webview, `GeneralRoomProxy:SetTicket(0)`;
  - set `RoomCommonProxy.dsRoomInfo = data` and room status `InGame`;
  - send `NotificationDefines.Room.EnterBattleMobileCmd`;
  - resolve `ConfigMgr:GetMapCfgTableRows():ToLuaTable()[tostring(data.map_id)].Scene`
    (fallback `/Game/PaperMan/Maps_MB/Envi_Umeda/Envi_Umeda_Bomb/Envi_Umeda`);
  - log `"OFFLINE enter battle map_id=... scene=..."`;
  - after a 0.4 s timer call
    `UE4.UGameplayStatics.OpenLevel(LuaGetWorld(), scenePath, true, "")`;
  - return without touching the dedicated-server path.
- All non-sentinel `ip` values (including real `DIRSRV_BATTLE_HOST` handoff)
  execute the original `TransferGlobalPlayingState_Pvp(data.map_id, ...)`
  flow unchanged.

## 5. Build pipeline (manual steps used)

These are the steps that produced the final queuefix build. Paths are relative
to the repo root; `REPO=$PWD`.

### 5.1 Compile and obfuscate Lua overrides

```bash
# Lua 5.4.7 luac (summary used /tmp/opencode/lua-5.4.7/src/luac)
LUAC=/path/to/luac-5.4.7
python3 - <<'PY'
import os, subprocess, sys
sys.path.insert(0, "strinova-emu/tools")
from decrypt_lua import KEY
src = "strinova-emu/tools/offline_lua"
tree = "strinova-emu/build/queuefix/pk1"
mapping = {
  "LoginPageBase.lua": "Business/Login/ViewComponents/LoginPageBase.lua",
  "LoginPageMobile.lua": "Business/Login/ViewComponents/Mobile/LoginPageMobile.lua",
  "WhetherPlayPageMobile.lua": "Business/Login/ViewComponents/Mobile/WhetherPlayPageMobile.lua",
  "WorldChatProxy.lua": "Business/Chat/Proxies/WorldChatProxy.lua",
  "ChatChannelPageMobileMediator.lua": "Business/ChatNew/Mediators/Mobile/ChatChannelPageMobileMediator.lua",
  "RoomCommonMobileProxy.lua": "Business/Room/Proxies/RoomCommonMobileProxy.lua",
}
for name, rel in mapping.items():
    bc = "/tmp/" + name + ".luac"
    subprocess.run([os.environ.get("LUAC", "luac5.4"), "-s", "-o", bc,
                    os.path.join(src, name)], check=True)
    data = open(bc, "rb").read()
    enc = bytes(b ^ KEY[i & 255] for i, b in enumerate(data))
    out = os.path.join(tree, "PM/Content/Script", rel)
    open(out, "wb").write(enc)
PY
```

### 5.2 Pack pakchunk1

```bash
tools/repak/repak pack -m '../../../PM/' --version V9 --compression Zlib \
  strinova-emu/build/queuefix/pk1/PM \
  strinova-emu/build/queuefix/pakchunk1-Android_ASTC.pak
```

(`tools/repak/repak` is the repak binary in the local workspace; in this repo
it lives under gitignored `tools/`. `tools/repak` is the same tool documented
in `docs/dev-toolchain.md`.)

### 5.3 Rebuild `main.obb.png` / OBB

Starting from the original OBB's extracted tree (or the previous `new_obb`
tree with patched pakchunk0), copy the new pakchunk1 to
`PM/Content/Paks/pakchunk1-Android_ASTC.pak`, then create a ZIP with all
entries **STORED** (no compression) and the entry timestamps used by the
original (e.g. `2025-06-20 15:27:14`), writing `main.obb.png` at the ZIP root.
In the session a Python zipfile script rebuilt the OBB; the final artifact is
`strinova-emu/build/queuefix/main.obb.new`. The original OBB entry layout is
`PM/Content/Paks/...` inside a stored ZIP named `main.obb.png`.

### 5.4 Replace `assets/main.obb.png` in the APK

```bash
python3 strinova-emu/tools/repack_raw.py \
  Game/Strinova-Android-SEA-technical-test-0.1.1.11-universal.apk \
  strinova-emu/build/queuefix/apk_work.apk \
  assets/main.obb.png \
  strinova-emu/build/queuefix/main.obb.new
```

`repack_raw.py` copies unchanged APK entries raw from their local headers
(never recompressing the huge stored assets), drops old v1 signature files,
and deflates the replacement entry.

### 5.5 Zipalign and sign

```bash
ZIPALIGN=/opt/android-sdk/build-tools/37.0.0/zipalign
APKSIGNER=/opt/android-sdk/build-tools/37.0.0/apksigner
$ZIPALIGN -f -p 4 strinova-emu/build/queuefix/apk_work.apk \
  strinova-emu/build/queuefix/apk_aligned.apk
$APKSIGNER sign \
  --ks strinova-emu/tools/debug.keystore --ks-key-alias androiddebugkey \
  --ks-pass pass:android --key-pass pass:android --min-sdk-version 21 \
  --v1-signing-enabled true --v2-signing-enabled true --v3-signing-enabled true \
  --out strinova-emu/out/strinova-0.1.1.11-offline-patched.apk \
  strinova-emu/build/queuefix/apk_aligned.apk
```

`zipalign` prints `WARNING: header mismatch` on this APK but produces a valid
aligned output; `apksigner verify` reports v1/v2/v3 true. The `.idsig` is
written next to the output APK.

Notes:

- The `.so` and `msCompanyConfig` replacements happen in the APK staging tree
  (see `build/work2/stage/...`, e.g. with `zip`/Python zipfile or
  `apktool`/manual zip update) before the OBB replacement and signing. The
  exact order used in the session: stage patched libs + msCompanyConfig, build
  new OBB, swap `assets/main.obb.png` via `repack_raw.py`, align, sign.
- `Game/` is never modified. Work on copies under `strinova-emu/build/`.
- Rebuilding from scratch requires your own original APK. The original pakchunk0
  needs the game's AES key to extract/repack; the final `build/new_obb` tree
  contains the already-patched pakchunk0 and `build/work2/stage` the patched
  native libs/config (all gitignored).
- `tools/build_tutorial_shim.py` is an older helper for the separate
  `pakchunk1020` persistent-tutorial shim; it is not used by the final
  pakchunk1-only/offline build.

## 6. What is *not* in git

All of the following are local-only (see `.gitignore`):

- `Game/` (pristine APK + content), `backup/`, `work/`
- `strinova-emu/build/` (patched libs, paks, OBB, intermediate APKs)
- `strinova-emu/out/` (final APK + idsig)
- `strinova-emu/work/` (live state/logs)
- `re/lua/` and `re/ue/` (decompiled game Lua, extracted game tables)
- `tools/` (local third-party binaries)
- `strinova-emu/tools/puffer_res.eifs` (11 MB captured Puffer asset)

With the six Lua sources, `unlocks_data.py`, the documented offsets/hashes,
and your own original APK, the patched client can be reproduced by following
the steps above.
