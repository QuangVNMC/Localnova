> **AI-generated project / historical log.** This raw engineering log was
> written during an AI-agent session (OpenCode / DeepSeek V4.1 Flash) and
> contains superseded experiments and obsolete online-assist approaches. For
> the final verified state and documentation, start with the repository
> [`README.md`](../README.md) and [`docs/`](../docs/), especially
> [`docs/AI_DISCLOSURE.md`](../docs/AI_DISCLOSURE.md).

# Strinova local-server progress notes

Working dir: `/home/quang/Documents/PS/strinova-emu`
Environment: Waydroid (192.168.240.112, adb `192.168.240.112:5555`, houdini) AND
**real device: OnePlus PKG110 tablet, adb `3B659R00RHQ00000`, arm64-v8a, Android 17,
ROOTED (KernelSU `su` works)**. Root is available on BOTH.
Client: `com.idreamsky.strinova` 0.1.2.50 (versionCode 41).
Server: `tools/dirsrv.py` — now runs ON-DEVICE in Termux (see below).

---

# 2026-11-18 — hosts-file block + continuous guide push

The version check was failing for a second reason: the iptables DNS redirect
sent *every* query through `dns_proxy`, and unknown names were forwarded
without the netId `SO_MARK`, so they timed out (`FWD_ERR … TimeoutError`).
The game's boot check then died with `[154140713]`.

Switched to a **hosts-file block instead of DNS**:

- `/data/local/tmp/hosts` → `127.0.0.1 klbqom-prod-dir.strinovam.com`
  (normal system DNS is left alone; `sv-pub-gw` resolves for real).
- `chcon u:object_r:system_file:s0`, then
  `mount --bind /data/local/tmp/hosts /system/etc/hosts` in the global
  namespace.  The zygote/app namespaces receive it (verified: `ping` inside
  the app's resolver returns 127.0.0.1).
- The `STRINOVA` nat chain now only holds 11001/11002 (tcp+udp) and udp/8700;
  the port-53 redirects are gone and `dns_proxy` is not started.

**Tutorial skip timing (important).** `dirsrv` now pushes 2403 + 2416 every
5 s for 240 s after login (`guide_ticker`).  The client answers each push with
`2404 type=1 value=8`, and with the ticker running the apartment state machine
starts directly in `IsAllGuideComplete()` → lobby, no intro/naming.

Do **not** stop the ticker on the first 2404 ack: that was tried
(`ctx["guide_acked"]`) and it made the tutorial replay after an app restart,
because the ack arrives during login while `BeginnerGuidanceState:Start` reads
the native step much later (the 25–60 s load).  Continuous ticks are the fix.

`tools/tap_login.sh` now also presses the PC-question CONFIRM
(`1388 1113`) and a tutorial Skip (`2652 96`, both overridable via
`CONFIRM_TAP` / `SKIP_TAP`) after the final Start Game tap.

---

# ---- test profile (level / currency) ----

`dirsrv.py` advertises a test profile: **level 67** and **69,420** of every
currency (Crystal, Ideal, Weapon Scrap, Role Scrap).  The lobby renders these
from `PlayerProxy.playerAttr`, so they go out in `attribute_sync_ntf` (`6200`)
right after login; `login_res.player.level` (field 17) is set to 67 as well.

The sync must also carry **nick** (`emNick`, id 1) and **sex** (`emSex`, id 2),
plus **battle-pass explore** (`emExplore`, id 10), and the default head/frame
ids (`emIcon` 7 = 3010001, `emIconFrame` 32 = 3020001, from
`PaperMan/CSV/Mobile/HeadSculpture.json`): the mobile navigation bar does
`string.len(nickName)`, `Switcher_Sex:SetActiveWidgetIndex(sex)` and
`BattlePassProxy:GetBattlePassLevelData()` (which compares against
`tonumber(explore)`) before it calls
`WBP_Head:UpdatePlayerSelfHeadSculptureInfo()`.  A missing value raises a Lua
error and leaves the avatar level at its default, even though
`playerAttr[emLevel]` is 67.  `attr_ticker()` re-sends the packet every 5 s
for 120 s so the HUD picks it up whenever the nav bar is finally constructed.

- Override with `PLAYER_LEVEL`, `PLAYER_CURRENCY`, `PLAYER_EXP`.
- `PLAYER_EXP` defaults to 440000: cumulative EXP through level 66 is 433800
  and level 67 needs 10000 (`PaperMan/CSV/PlayerLevel.json`), so the bar shows
  6200/10000.
- `tools/test_naming_flow.py` asserts the 6200 push carries 67 + 69420.
- Nickname is **Localnova** (saved in `work/tmp/player_state.json` on the
  device, i.e. `/data/data/com.termux/files/home/work/tmp/`).  It appears next
  to the avatar and rides in `login_res` + `6200`.
- Known gap: the small "Lv." plaque under the avatar still shows no number.
  The value is correct server-side (`login_res.player.level=67`,
  `playerAttr[emLevel]=67`) and drives unlock gates, but the embedded
  `WBP_Head` widget's `actionUpdateSelfHead` has no mediator in this build, so
  `Txt_LV` never receives it.  The top-bar currency (**69,420**) does render.

# ---- everything unlocked ----

`UNLOCK_ALL=1` (default) makes the test profile own all content right after
login. `tools/gen_unlocks.py` extracts the ID tables from the decompiled CSVs
into `tools/unlocks_data.py` (regenerate after changing the game data):

| content | notification | source table |
|---|---|---|
| 14 characters | `2076` `role_sync_ntf` (`owned=true`) | `RoleProfile.json` |
| 102 skins + advanced skins | `2084` `role_skin_sync_ntf` | `RoleSkin.json` |
| 115 weapon skins + advanced skins | `5051` `bag_all_items_sync_ntf.weapon_list` | `Weapon.json` |
| 7683 voices | `2097` `role_voice_sync_ntf` (chunked) | `RoleVoice.json` |
| 27 sprays / 116 flutterings / 28 emotes / 20 weapon FX / 9 big heads | `5051` | `Decal`, `FxFlying`, `Emote`, `FxWeapon`, `RoleMascotHeads` |
| 13 avatars + 2 frames | `6840` `career_header_icon_ntf` | `Mobile/HeadSculpture.json` |
| 11 chat bubbles | `13602` / `13601` | `ChatBubbles.json` |

`tools/test_unlocks_flow.py` verifies the generated sync bodies. Set
`UNLOCK_ALL=0` to disable and fall back to the single default character.

# ---- "Have you played Strinova on PC?" prompt ----

`WhetherPlayPageMobile` is opened by **native** login code on every launch;
there is no server flag for it. Tested and ruled out: `player.is_today_first_login`
(field 25), `player.time` (field 9), the `Has_Played_PC` analytics rows in
`ms_dlog.db`, and the fields in `LoginSaveData.sav`. The page's CONFIRM button
logs the analytics event and calls `LoginSubSystem:StartGuideStep()`.

`tools/tap_login.sh` therefore auto-confirms it on every run (`CONFIRM_TAP`,
default `1388 1113`) and then confirms the follow-up NOTICE dialog, landing in
the lobby. `PC_PROMPT=0` / `SKIP_NOTICE=0` disable those taps when debugging the
pages themselves.

The apartment **dorm quest** cutscene ("Navigator, you made it! Welcome...") is
`ApartmentStateMachineProxy` switching to `BeginnerGuidance` when
`NewPlayerGuideProxy:IsAllGuideComplete()` is false. The native guide step is
read before our 2403/2416 push on a fresh process, so it replays after a kill
even though `tutorial_state.json` is complete. `tap_login.sh` now taps the
cutscene's top-right SKIP (`DORM_QUEST_SKIP`, default on), confirms the NOTICE,
and taps SKIP once more for any queued second sequence. Verified: with the
default script every launch ends in the lobby. Debug with
`DORM_QUEST_SKIP=0` / `SKIP_NOTICE=0`.

Server-side attempts that did NOT suppress it: pushing 2403/2416 before every
other login sync, empty `2419/2462/2482` guide lists, and the
`FirstGoApartmentFlag` (999) in `salon_role.settings`. They remain harmless.

Native `.so` patch attempt (2026-11-19): backed up the deployed library to
`.../lib/arm64/libUE4.so.bak_20261119` on device (md5
`1344b3af3bfbdd6e42e8e9a01661c453`) and copied it to
`work/libUE4_deployed.so` on the host. `work/patch_lib.py` patches
`GetPlayerGuideCurStep` (0x6218794, BL at 0x6218810) to return a constant
guide step, and `GetTodayFirstLoginStatus` (0x6219674, 0x6219698) to return a
constant bool. Both variants (step 8 / 3, bool 0 / 1) were deployed and
tested; neither screen was suppressed, so the **original library was restored
from the backup**. `work/libUE4_patched.so` and `work/find_xrefs.py` are kept
for reference. The script-based skip remains the working solution.

# ---- minimal-file cleanup 2026-12-25 ----

Workspace reduced to ~11 GB, keeping only what is required to run or restore
the local server:

- `backup/device-2026-11-21/` (11 GB, `checksums.md5` verified) -- full device
  backup: server scripts + live state, appdata tarballs, installed signed APK
  + natives, both Puffer pak sets, debug keystore.
- `strinova-emu/tools/` -- server scripts, generated `unlocks_data.py`, boot
  restore rules/hosts, test suite, `NOTES.md`, debug keystore.
- `re/ue/json/` (52 MB) -- game CSV/JSON used by `gen_unlocks.py`.
- `re/proto/` (1.8 MB) -- `catalog.json` + `usage.json` used by `dirsrv.py`
  for schema-aware generic responses (plus the `.proto` sources).
- `re/lua/src/` (30 MB) -- decompiled Lua reference.
- `tools/` -- `repak`, `aapt2`, `uber-apk-signer.jar`, `platform-tools`
  (~37 MB); `README.md`, `activate.sh`, `bin/`.

Deleted: duplicate/original APK in `Game/`, `re/lua/listings`, `re/native`,
`re/report`, `strinova-emu/work/` (old shims/analysis), and all unused heavy
dev tools (Ghidra, Wine prefixes, .NET, JDK, Frida, jadx, apktool, etc.).
All five regression tests and `gen_unlocks.py` still pass.

# ---- wine prefix cleanup 2026-12-02 ----

Removed both Wine prefixes: root `.wine` (~967 MB, stale copy) and
`tools/wineprefix` (~966 MB, the one `bin/_wine.sh` used for FModel /
UAssetGUI / umodel). Workspace total is now ~16 GB. This only affects those
optional Windows GUI analysis tools -- they need a fresh prefix (with .NET
runtimes, corefonts and `micross`) before they will run again. The local
server and all regression tests are unaffected (all five still pass).

# ---- game-data cleanup 2026-12-02 ----

Removed derived game-data extractions now that the decompiled sources and a
full backup exist:

- `re/ue/base`, `re/ue/by_chunk`, `re/ue/obb` (~13.8 GB) -- extracted pak/OBB
  contents. All JSON/CSV needed by `gen_unlocks.py` stays in `re/ue/json`.
- `re/apk/{apktool,jadx,native}` (~1.6 GB) -- APK extraction/decompilation
  intermediates; `re/lua`, `re/native`, `re/proto` and the APK in `Game/` and
  the backup remain.
- `Game/com.idreamsky.strinova/.stage0117` (5.0 GB) -- device-pak mirror; all
  155 files are present in `backup/device-2026-11-21/resources/paks.tar`.

Kept: `Game/Strinova-Android-SEA-technical-test-0.1.1.11-universal.apk`
(only pristine APK copy), `backup/` (11 GB), `re/ue/json`, `re/lua`,
`re/native`, `re/proto`, all server scripts and tests. Workspace dropped from
38 GB to about 17 GB. All five regression tests and `gen_unlocks.py` still
pass. No device-side changes were made.

# ---- backup / cleanup 2026-11-21 ----

Old `backup/device-2026-11-05` (12 GB) was replaced by
`backup/device-2026-11-21` (11 GB, with `checksums.md5`): server scripts and
live state, internal+external app data tarballs, installed signed APK + both
natives, and both Puffer pak sets. The debug keystore used for re-signing is
kept at `tools/debug.keystore` and inside the backup.

Derived experiment artifacts were removed: `work/` root (APK/OBB/pak/lib
extracts and the failed native-patch scripts) and the bulky intermediates in
`work/patch17/` (old APK variants and patched libs); `re/`, `Game/` and the
Lua/pak analysis trees were left intact. All five regression tests still pass.

Note: `/data/local/tmp` is cleared on reboot; canonical copies of `hosts`,
`rules.sh`, `start_core.sh` and `boot_restore.sh` now live in `tools/` and in
the backup.

# ---- post-reboot restore ----

Everything in `/data` survives a reboot: the app install (libUE4 md5
`1344b3af3bfbdd6e42e8e9a01661c453`, i.e. the **original** library -- the
native patch experiment was reverted), the 157 Puffer paks, savegames, Termux
scripts and `work/tmp/{player,tutorial}_state.json`, plus the deployed
`dirsrv.py` / `unlocks_data.py` (md5s match the host copies).

What is LOST on reboot and must be re-applied -- no server code needs to be
reimplemented:
1. `/system/etc/hosts` bind mount (DNS override) -- `chcon` + `mount --bind`.
2. `iptables`/`ip6tables` `STRINOVA` redirect chain (`rules.sh`).
3. The three processes (`dirsrv.py` on 11001/11002, `tconnd2.py` on UDP 8700).

`tools/boot_restore.sh` (deployed as `/data/local/tmp/boot_restore.sh`) does
all three idempotently. After a reboot run:
`adb shell "su -c 'sh /data/local/tmp/boot_restore.sh'"`.
Verified after the 2026-11-19 reboot: lobby loads with Lv.67/69,420,
SEASON Lv.110, OATH 10, nickname Localnova, and the script skips the PC/dorm
screens.

# ---- cached events on device (audit, not deleted) ----

`/data/user/0/com.idreamsky.strinova/databases/ms_dlog.db` contains **1,849**
rows in `reportData` (all `report_state=0`, ids 1734–3582) and 53 rows in
`heartBeat`. Event breakdown: FunnelAnalysis 499, Apartmentevent 223,
mssdk_pay 212, mssdk_login 200, mssdk_online_config 108, GDPR 100,
ossdk_login 100, DeviceStart 54, PlayerLogin 52, plus smaller groups. These
are queued analytics reports, not gameplay unlock state; they were **left
untouched**. Also present: 41 files in `files/AFRequestCache` (AppsFlyer) and
6 WebView Local Storage leveldb files. GCloud SDK logs live under
`/storage/emulated/0/Android/data/com.idreamsky.strinova/cache/GCloudSDKLog/`.

# ---- battle pass unlock / medals / season level ----

`battlepass_info_ntf` (`7400`) now sets `battlepass_vip=1` and
`battlepass_super=1` with a `vip_buy_time`, and `7405 battlepass_vip_ntf` is
pushed with the same flags. `7403 battlepass_reward_req` echoes level/vip and
`7421 battlepass_reward_all_req` returns code=0 so "claim all" marks every
level. Verified: the Battle Pass page shows Lv.110 with all reward cards
checked.

# ---- medals and season level ----

`vcard_resource_sync_ntf` (`6403`) now includes **Badge.json** ids (14) in
addition to the 26 `IdCard.json` avatar/frame ids, so every player-chip skin,
case and medal is marked obtained. Verified: Profile → Custom Personalization
→ Player Chip → Medals shows the full list with "Show Owned Only" enabled and
all items still visible ("Medals 0/1" is the equipped-slot count, not
ownership).

The lobby "SEASON Lv.0" badge was 0 because no `battlepass_season_ntf` (`7410`)
was sent, so `BattlePassProxy.seasonId` stayed 0 and its level table was empty.
The server now pushes `7410` with season 2 plus `7400 battlepass_info_ntf`
(all rewards claimed), and `attribute_sync_ntf.emExplore` is set to the
cumulative explore for `SEASON_LEVEL` (default **110**, the max; explore
10,900, from `BattlePassPrize.json`). Override with `SEASON_ID` /
`SEASON_LEVEL`. Verified: the lobby badge reads **Lv.110**.

# ---- inventory items and character audio ----

`bag_all_items_sync_ntf.item_list` (field 1) now carries **every** item from
`Item.json` (39 entries; EItemType resolved via `ItemIdInterval.json`) with a
count of **10,000** each (`UNLOCK_ITEM_COUNT` overrides). Cosmetics are still
granted through their dedicated lists/syncs (roles, skins, weapons, voices,
sprays, emotes, FX, avatars, bubbles); the item list covers only item-form
inventory entries. Verified in-game: the Inventory page shows rows of items
with `X10000`.

Character audio ownership is `2097 role_voice_sync_ntf` (all 7,683 ids,
chunked). The missing piece was the equipped communication loadout:
`role_prepare_sync_ntf.role_prepare_data.communications` (field 4,
`communication_info{id, type=2 VOICE}`) now carries six default quick-chat
voice ids per role, generated from `RoleVoice.json` rows with
`VoiceType=1, DefaultGet, AvailableState in {1,2}`. Without it
`EquipRoomPrepareProxy:GetRoleEquipCommunication()` returned nil and the
in-game voice/communication list was empty. Verified: the Agents → Voice page
lists all voice lines without lock icons; no Wwise/audio errors in logcat.
If a specific line is still silent, the remaining cause is client-side sound
bank loading (`audio.GetID(...)` returns an invalid id), which the server
cannot fix.

# ---- custom room / training ground ----

`team_create_req` (`4001`, sent by both Create Room and the training selector)
previously only got a bare `code=0`; the room screen never opened. The server
now answers `4002 team_create_res` and pushes, in order:

- `4051` `map_sync_ntf` — `RoomCommonMobileProxy` ignores `team_info_ntf` until
  `room_set_datas` is populated; one benign entry per repeated list.
- `4017` `team_info_ntf` — positive `team_id` (`ROOM_TEAM_ID`), self as leader,
  mode 3 (`RoomMode_ROOM`), a member list containing the player, a `room_rule`
  with one rule (otherwise `table.sort(rule.rules, ...)` errors), and room
  settings. This is what actually opens the room page.

Also handled: `4201 -> 4202` room list (one local room), `4003 -> 4004 + 4021`
ready state, `2417 -> 2418` training score, and `4043 -> 4044 + 4045` now
pushes `team_enter_practice_ntf`. `tools/test_room_flow.py` covers the create
and training exchanges.

Verified in-game: Create Room opens the custom room page (Ready Up, AI
options, room code) and Training → Range → Confirm enters the shooting-range
gameplay with the gun and tactical HUD visible.

# ---- oath / promise quest and level ----

The lobby "OATH" button is the Apartment Promise (誓约) page. Its level is the
character's `intimacy_lv` and its quest is a role-favorability mission.
`unlock_syncs()` now pushes:

- `8002` `salon_roles_ntf` (body built by `salon_roles_ntf_body()`): role 101,
  `intimacy=11000`, `intimacy_lv=10` (max in `RoleFavorability.json`),
  `upgrade_rewards` 1..10 claimed, missions 40001/40002 unlocked, and the
  role's four pledge items at `step=2` (clears the OATH red dots).
  Field numbers follow `lobby_salon_cs.proto`:
  1 role_id, 2 intimacy, 3 intimacy_lv, 10 upgrade_rewards, 11 tasks,
  17 pledges.  The older decompiled Lua struct uses 7/8/12; those do not
  clear the in-game OATH badge, so the proto numbering is authoritative.
- `7406` `battlepass_task_progress_ntf`: **all six** apartment missions from
  `RoleFavorabilityMission.json` (40001/40002 for role 101, 40003/40004 for
  105, 40007/40008 for 146), each with `task_type=4` (apartment task) and
  `state=5` (PRIZE_TAKEN = completed/claimed). Completing only the level-10
  task left the level-5 quest reward (grid card 6) locked; all tasks must be
  sent.  `salon_roles_ntf_body(role_id)` also lists that role's tasks and
  pledge items, and is re-pushed when the displayed role changes via `7997`.

Overrides: `OATH_LEVEL`, `OATH_INTIMACY`, `OATH_TASK_ID`, `OATH_TASK_TARGET`
(the last two are legacy single-task overrides; all generated tasks are sent).
`tools/test_unlocks_flow.py` checks both notifications.

Verified in-game: OATH page shows **10 / MAX**, every reward card checked, and
"You've earned all Oath rewards for Michele".

# ---- applying skins on the Agents screen ----

`role_skin_select_req` (`2090`) and `equip_weapon_req` (`6103`) must be answered
with the **selected ids echoed back**, not just `code=0`:
- `2091` carries `role_id` (field 2), `role_skin_id` (3), `advanced_skin_id` (4).
  `EquipRoomPrepareProxy:OnResRoleSkinSelect` uses them to update the equipped
  skin and fires the 3D-refresh notification.
- `6104` carries `role_id` (2), `weapon_id` (5), `slot_pos` (4), `advanced_id`
  (7) **and the full repeated `weapons` list (field 6)** — the handler replaces
  the whole loadout with it and calls `RoleModelEquipWeapon()` for the new gun.
- `6117` (`equip_multi_weapon_req`) has only a `code` in its response, so the
  server pushes `role_prepare_ntf` (`6102`, roles in field 3) afterwards.
The chosen skin/weapon is kept in `EQUIPPED_SKINS` / `EQUIPPED_WEAPONS` and
rebuilt into `6101` on the next login. `tools/test_skin_apply.py` covers this.

# ---- 3D / HUD models (roles, weapons, tactical items) ----

Three notifications were missing, so several models stayed unrendered even
though the collectible data was present:

- `6101` `role_prepare_sync_ntf` (built by `role_prepare_sync_body()`): one
  `role_prepare_data` per character with `skin_id` and four `weapon_slot`s
  (primary, secondary, tactical 1/2). `EquipRoomPrepareProxy` reads this to
  fill the weapon slots in the Agents screen and the in-game HUD; without it
  `GetEquipWeaponMapByRoleID()` returns nil and the slots/gun are blank. The
  weapon ids come from `CyRoleTableRow.DefaultWeapon1/2/4/5`
  (`Characters/AirdropJiaRen/BP_Character_AirdropJiaRen.json`).
- `7996` `salon_playerinfo_ntf` + `7999/7997` handlers: `show_role_id` sets
  `KaNavigationProxy.DefaultRoleId`, which drives the apartment/main-menu
  character model. Without it no character is spawned. `SHOW_ROLE_ID=101`
  by default.
- `6800` -> `6801` `career_info_res`: the old generic `code=0` reply left
  `career_info.player` and `role_module` nil; `PlayerMainProxy:OnCareerInfoRes`
  dereferences both, breaking the profile/HUD model. The reply now includes
  `career_player` and `career_role_module` (role/skin/weapon).

Verified in-game on 2026-11-18: the Agents screen lists all characters and
switching to e.g. Celestia works (no lock badge); the Weapon Skin screen lists
all 115 weapon skins with their advanced/colour variants and all three
currencies read 69,420. The apartment/main-menu character now renders (after
`7996` was added). The unlock syncs are re-sent on every login, so they also
survive a force-stop / relaunch.
Note: *function/mode* unlocks remain level-driven (`FunctionUnlock.json`); at
level 67 all normal functions are open, only entries marked level 999
(store/gift-panel placeholders) stay closed.

# CURRENT STATE — snapshot 2026-11-17 (device re-setup from backup)

The tablet was wiped / re-flashed, so everything was restored from
`backup/device-2026-11-05/`:

- APK: the backed-up `base.apk` had its signature stripped (it was patched
  post-install), so `pm install` failed with
  `INSTALL_PARSE_FAILED_NO_CERTIFICATES`. Re-signed it with
  `work/patch17/debug.keystore` (`apksigner sign`, v1+v2+v3 because minSdk 21)
  and installed with `pm install -r -g`. New UID is **u0_a196 (10196)**.
- Patched libs copied back into the fresh install dir
  (`/data/app/~~.../lib/arm64/libUE4.so` md5 `1344b3af...`,
  `libgcloud.so` md5 `9c6fcda0...`), owner `system:system`, 755,
  `restorecon` → `u:object_r:apk_data_file:s0`.
- App data restored into `/data/user/0/com.idreamsky.strinova`, chowned to
  10196. External files dir was created and populated by streaming both
  resource tars straight through `adb shell 'su -c tar -x'` (the device only
  has ~30 GB, so pushing 10 GB of tars first does not fit):
  `PufferResUpdate` 4.9 GB / 157 entries, `PufferResUpdate_1251` 4.5 GB /
  119 entries, plus `external-files-small.tar`. The shim paks survived:
  1020 in `PufferResUpdate` md5 `5a50bdbd...` (r8), in `_1251`
  `b3bca407...`.
- Termux home restored (`strinova/` + `work/tmp/`), new Termux UID
  **u0_a191 (10191)**. Python had to be reinstalled; `apt` cannot resolve DNS
  from a `su`-spawned process (supplementary `inet` group 3003 is dropped), so
  a tiny CONNECT proxy on the host was exposed with `adb reverse tcp:8118`
  and apt was pointed at `-o Acquire::https::Proxy=http://127.0.0.1:8118`.
  Installed `python 3.14.10`.
- `reply.bin` (602 B, r12) restored to `/data/local/tmp/reply.bin`.
- Servers verified: dirsrv 11001 + 11002, tconnd2 udp/8700, dns_proxy 5353.
- DNS map changed: `sv-pub-gw.ldoverseas.com` **must** resolve to its real IP
  (`43.159.104.191`); with it sinkholed the boot check dies with
  `Failed to connect to version server [154140713]`. The map now lives in
  `tools/sinkhole.txt` (was previously only on the device, and the setup
  script pushed an empty file).
- `tools/device_server_setup.sh` rewritten: auto-detects the Termux UID,
  pushes `tools/sinkhole.txt` + `reply.bin`, starts tconnd2, adds the
  udp/8700 redirect, takes `--no-iptables`, and uses the router
  (`192.168.15.1`, override with `DNS_UPSTREAM`) as the DNS upstream
  (8.8.8.8 times out from the device).

Note: the tablet's USB mode flipped to PTP mid-session, which removes the
adb interface; after replugging set USB preferences back to file transfer
and re-accept the debugging prompt.

---

# CURRENT STATE — snapshot 2026-11-04 (post-tutorial naming fix)

The tutorial itself completed on-device; the confirmation gate fired on
`4046 team_leave_practice_req` at 22:55 and `tutorial_state.py done` saved the
completion and released `4047`.  The remaining "tutorial keeps coming back"
bug is the **post-intro naming page**, not the tutorial match.

## What the naming page does

`DT_Guide_NewPlayerGuide` step 2 is `OpenUIPage PlayerNamePage`.  The page
(`Business/Apartment/ViewComponents/Mobile/Naming/NamingPageMobile.lua`) calls
`LoginSubsystem:OnPlayerBeName(name)`.  With a profile already present (our
`login_res` always returns one) the native login subsystem sends
`player_rename_req` **2406**, not `player_create_req` 2063.  On success it runs
`PlayerBenameComplete()` and `NewGuideProxy:SetCurComplete()`, which persists
the guide step and closes the page.

dirsrv did not answer 2406 at all, so the page could never finish and guide
step 2 stayed pending.  That is why the new-player/tutorial flow replayed even
though the match was complete.

## Fix (server-side, no pak needed)

`tools/player_state.py` (new) stores the chosen nickname in
`work/tmp/player_state.json` (env `PLAYER_STATE`).

`tools/dirsrv.py` now:

- answers `player_create_req` 2063 with 2064 and the **requested** nick;
- answers `player_rename_req` 2406 with 2407 `code=0` and saves the nick;
- uses the saved nick in `login_res` (2052) and `player_sync_ntf` (2060).

Regression test: `python3 tools/test_naming_flow.py` (create → rename →
next login carries the saved nick).  `tools/test_tutorial_flow.py` still
passes.

## pakchunk1020 status (important)

The r6/r7 Lua shims are built and correct, but this content set **does not
mount pakchunk1020**.  Frida `hook_pak.js` shows `access()`/`faccessat()` on
`pakchunk1020-Android_ASTC.pak/.sig` and then **no `stat()`/`open()`**; the
client mounts every other Puffer pak (76 of 77).  Neither V8B nor V9 makes a
difference.  So the Lua wrapper/skip path is currently inactive and the live
fix must be server-side (or a native patch / merging into a mounted pak).

---

# CURRENT STATE — snapshot 2026-10-31 (0.1.1.17 content spoof — WORKING)

**Breakthrough: the client now runs the staged 0.1.1.17 asset tree with no
4.4 GB download, and can enter a playable tutorial match (60 FPS, 0 ms).**

How it was done (single code patch in `libgcloud.so`):
- Puffer's eifs validation is `libgcloud` `0x416cf0`. It calls `CheckMD5Block`
  (`0x3e6314`) which compares the local `puffer_res.eifs` header md5 against
  the expected md5 from the version response (`version_obj+0x28`, e.g.
  `a8b6ab7f8f8493f7fe9038792f148bd0` for 0.1.2.51) and a path string
  (`version_obj+0x10` = `.../PufferResUpdate/puffer_temp`).
- Decision: `0x416db4  uxtb w24,w0` (md5-check result). Patched to
  `mov w24,#1` (`38 00 80 52`) → check always "matches" → puffer accepts the
  existing 0.1.1.17 `puffer_res.eifs` and skips remove/refresh/verify-download.
- Installed file: `work/patch17/libgcloud_skipapp3.so`, md5
  `9c6fcda0e3299512ac8ff18083a139a2`, pushed over
  `/data/app/~~qZcp_bb9yosaYa31kEI5RQ==/com.idreamsky.strinova-XdPaRUUCOFNyq8KuGTc5vw==/lib/arm64/libgcloud.so`.
- The patched `libUE4.so` (`work/patch17/libUE4_1250.so`) stays as before.
- `Game.ini` `ResVersion=0.1.2.51` (client reports 0.1.2.51 to the gate).
- Result on screen: `App v0.1.2.50 Res v0.1.2.51`, `PufferResUpdate` stays
  4.9 GB / 155 files, eifs stays 10,909,239 B, no `puffer_temp` growth.

Device content state now:
- `PufferResUpdate/` = clean 0.1.1.17 tree re-extracted from
  `.stage0117/puffer` (155 files, 4.9 GB) + the Lua shim
  `pakchunk1020-Android_ASTC.pak` (624,042 B, md5 `b3bca407…`). The shim is
  **not** reverted by the puffer after the patch.
- Flow verified end-to-end: title → User Agreement → Start Game → PC question
  → intro cutscene → tutorial match ("Movement", FPS ~59-60).

Gotchas found while doing this:
- Frida `console.log()` in a *spawned* process goes to the process stdout, NOT
  to the Python message handler — use `send()` and log the payload.
- In Frida JS, `hexdump` is a reserved global name; don't define it.
- `readCString(400)` can throw across a page boundary; try several lengths.
- `su -c "cd X; a & b & c"` runs `b`/`c` in the original cwd; use a script.
- Root `su` has no Termux `python` in PATH; use
  `/data/data/com.termux/files/usr/bin/python` and a small start script.

Restart servers (on-device, needs full python path):
`/data/local/tmp/start_srv.sh` (created 2026-10-31) starts dirsrv 11001/11002
and `tconnd2.py` on UDP 8700.

---

# CURRENT STATE — snapshot 2026-10-29

Read this block first; everything below it is the chronological log.

## What works right now
Login → dir sync → **lobby / match-room UI**, stable, no crash, on the OnePlus
tablet alone (all servers run in Termux; the PC only drives `adb`).

The client sits in the match room (Agents / Skin tabs, map "花明弓道馆",
Ally-Attack timer, `localhost-…` name) and only stops there because **dirsrv
does not implement match start** — the timer stays at 00:00.

Interaction that has been verified safe on-device:
- open lobby, no fatal after 35 s (the old SuperStruct abort is gone)
- tap every agent card → detail panel renders (role/class/range/abilities/weapon)
- SELECT → SELECTED
- restart the app → shim md5 unchanged, same result (server side is idempotent)

Last verified good run: `work/sessions/live/char3.log` + `char3.png`.

## Versions (important — this mismatch is the root of every crash so far)
| thing | real version | notes |
|---|---|---|
| device content / res | **0.1.2.51** | Oct manifest, 58 paks, 4.4 GB |
| app (APK versionName) | **0.1.2.50** | versionCode 41 |
| `libUE4.so` engine build | **0.1.1.11** | version *strings* patched to read 0.1.2.50 (`work/patch17/libUE4_1250.so`) |
| base OBB content | June 20 2025 | |

Consequence: 0.1.2.x blueprints may derive from native classes that do not
exist in the 0.1.1.11 binary → `Could not find SuperStruct %s to create %s`
→ SIGABRT. Fixing that class of failure is the main ongoing work.

## Deployed overrides
Single shim: **`work/sessions/merged_pakchunk1020_r4.pak`**, 624,042 bytes,
md5 `b3bca40784a9b25ad57b7fa15c43864c`, installed as
`.../files/PufferResUpdate/pakchunk1020-Android_ASTC.pak`.

It contains:
- the 30 official pakchunk1020 FAMAS lobby assets (must not be dropped)
- Lua overrides (LoginMediator / LoginPageBase / PlayBgVideo shims)
- 3 reparented assets (FName rewrite) — see 2026-10-26 section
- 3 restored base-class packages taken from `pakchunk20`
  (`BP_Lobby_CharacterBase`, `LobbyWeapon`, `ViewTarget_Locked`)

`pakchunk1020` is the **only** usable injection point: pak mounting is
manifest-whitelist based, so novel chunk names (`pakchunk9998`) are never even
`open()`ed. Official paks stay byte-identical → the res verifier never
re-downloads (removing any manifest pak costs a full 4.0 GB re-download).

## Content inventory
- Device `PufferResUpdate/`: 59 `.pak` = 57 official + `pakchunk1020` (our shim)
  + `pakchunk20` (donor, **not mounted** — not in manifest) + `pakchunk9998`
  (probe, unused/never opened).
- Manifest/unpacked working copy: `work/dev_all/` — 58 paks unpacked, 9.7 GB,
  67,174 uassets. This is the scan/patcher input.
- Raw device paks: `work/devpaks/` (4.5 GB, 59 files). The 17 identical
  `pakchunkNNN.pak` duplicates were removed 2026-10-29; only the
  `pakchunkNNN-Android_ASTC.pak` names remain.
- Removed 2026-10-29 to free space (all regenerable): `work/unpack_all/`
  (stale July unpack tree, 11 GB — the donor `pakchunk20` pak itself is safe in
  `Game/com.idreamsky.strinova/files/PufferResUpdate/`), `work/apkscan/` and
  `work/apk/` (APK extraction, 1.5 GB), `work/obb_all/` + `work/obb_paks/`
  (2.8 GB, re-extract from the OBB in the Game APK when needed).

## Known remaining defects — 11 unpatched assets
`tools/scan_missing_native.py` found 14 assets whose native parent is absent
from 0.1.1.11. 3 are fixed. The other 11 only load **in-match**, which the
server cannot reach yet, so they are not urgent — but expect them as fatals the
moment match start works.

| pak | asset | missing parent | easy reparent? |
|---|---|---|---|
| 15 | `BP_GSEA_UpdatePlayerScore_MassFight` | `CyCalcPlayerCombatEvaluationScore_MB` | needs analogue |
| 15 | `BP_GPA_AddGiftAttributeSet` | `CyGPAction_AddGiftAttributeSet` | needs analogue |
| 15 | `BP_GPA_AddQuestInGift_Gift` | `CyGPAction_AddQuestsInGiftSystem` | needs analogue |
| 15 | `BP_GPA_AddQuestInGift_UniqueGift` | `CyGPAction_AddQuestsInGiftSystem` | needs analogue |
| 15 | `BP_GPA_RemoveAttributeSet` | `CyGiftAttributeSet` | needs analogue |
| 15 | `BP_GPA_RemoveQuestsInGift_UniqueGift` | `CyGPAction_RemoveQuestsInGiftSystem` | needs analogue |
| 40 | `WBP_FXWindow_Mobile` | `PMFXWindowWidget` | needs analogue |
| 40 | `WBP_CompetitiveSupply_Mobile` | `CyUWCompetitiveSupplyMB` | needs analogue |
| 40 | `WBP_CompetitiveSupplyBox_Mobile` | `CyCompetingComponent` | needs analogue |
| 40 | `WBP_MiniMapScene_Mobile` | `CyMiniSceneMap2D_Mobile` | **yes** — clean strip to `CyMiniSceneMap2D` |
| 40 | `BP_ModeFeedbackTipsArousal` | `CyFeedbackArousalTipsMonitor` | needs analogue |

Full paths are in the 2026-10-26 section. Re-scan after any content change:
```bash
tools/scan_missing_native.py work/dev_all work/patch17/libUE4_1250.so
```

## Running it again (after reboot / adb comes back)
Everything is on-device and **nothing survives a reboot**: servers, hosts
mount, iptables rules, and the Frida helper all go away. Restore with
`work/start_all.sh` in Termux (dirsrv on 11001 + 11002, tconnd on 8700), then
launch the app.

Device-side base: `/data/data/com.termux/files/home/strinova`, logs `d1.log`,
`d2.log`, `t.log`.

## Immediate next steps
1. Tablet is back on adb (`3B659R00RHQ00000`). It still drops off USB
   occasionally — re-check `adb devices` after every reboot/unplug.
2. On reconnect: confirm `pakchunk1020` md5 is still
   `b3bca40784a9b25ad57b7fa15c43864c` (the res updater replaces it if the
   version check runs) and that agent selection still works.
3. Implement **match start** in `tools/dirsrv.py` (the real blocker — the
   client is parked at 00:00).
4. Pre-emptively patch the 11 assets above before/while doing (3), starting
   with the trivial `CyMiniSceneMap2D_Mobile` → `CyMiniSceneMap2D`.

---

## 2026-10-29 — workspace cleanup (no behaviour change)
Freed ~17 GB of derived data; everything below can be regenerated:
- removed `work/unpack_all` (11 GB stale July tree), `work/apkscan` +
  `work/apk` (1.5 GB APK extraction), `work/obb_all` + `work/obb_paks`
  (2.8 GB, re-extract from the OBB inside the Game APK)
- de-duplicated `work/devpaks` (17 byte-identical `pakchunkNNN.pak`, 617 MB)
- dropped stray logs/`__pycache__`
Kept: `work/dev_all` (9.7 GB patcher input), `work/devpaks` (4.5 GB),
`work/patch17` (patched engine + installed APK), `work/sessions`,
`Game/com.idreamsky.strinova/.../PufferResUpdate` (device mirror).

---

## 2026-10-26 — PAST LOGIN: the SuperStruct fatal is fixed

**Status: login → dir sync → lobby/agent-select screen, stable, no crash.**
The app now sits on the match-room UI (Agents/Skin tabs, map "花明弓道馆",
Ally-Attack timer, `localhost-…` player name) and only stops there because
dirsrv has no match-start protocol.

### Root cause (confirmed, no more guessing)
The device content is Oct **0.1.2.51** while `libUE4.so` is June **0.1.1.11**.
Some 0.1.2.x blueprints derive from native classes that do not exist in the
old binary, so the async loader hits
`Could not find SuperStruct %s to create %s` and SIGABRTs ~35 s after login.

Three offenders, all in the *new* Oct content:
| asset | needs native class | in 0.1.1.11? |
|---|---|---|
| `.../Reiichi/Mobile/ArousalThree/BP_SSA_AddAimAssistIgnoreActor_ArousalThree` | `CySSAtomAddAimAssistIgnoreActor` | **no** |
| `.../Shared/GA/GA_Shared_UseProps/BP_Trigger_UseInteractProps` | `CyGATriggerUseInteractProps` | **no** |
| `.../Shared/GA/GA_Shared_UseProps/BP_Check_HasInteractProps` | `CyCheckHasInteractProps` | **no** |

(`pakchunk111` holds the first, `pakchunk105` the other two.)

### The fix — reparent by patching FName strings (tools/patch_uasset_names.py)
A cooked `.uasset` stores its parent class as a *string* in the name table,
referenced by index. So we replace the string with an existing native class
and leave every offset/index untouched; the package path (and therefore all
references to it) is unchanged.

```bash
tools/patch_uasset_names.py in.uasset out.uasset \
    OldClass=NewClass Default__OldClass=Default__NewClass
```
Replacements must be the same length or shorter (the freed bytes are zero-padded
after the name table; nothing else shifts). Applied mapping:
- `CySSAtomAddAimAssistIgnoreActor` → `CySSAtomAddAISightIgnoreActor`
- `CyGATriggerUseInteractProps` → `CyGATriggerInteraction`
- `CyCheckHasInteractProps` → `CyCheckSupportUse`

The patched `.uasset` **and** its `.uexp` are shipped inside our
`pakchunk1020` shim, which mounts *after* pakchunk105/111 and therefore
overrides the same paths. Official paks stay byte-identical, so the res
verifier never re-downloads anything (verified: md5 unchanged across restart).

Result: `work/sessions/merged_pakchunk1020_r3.pak` (616 KB, deployed).

### Tools added this session
- `tools/remote_list.py` — list a device pak **without pulling it**: fetch the
  footer + index with `dd`, rebuild a sparse file of the original size,
  `repak list`. ~100 KB per pak. Used it to index all 58 device paks.
- `tools/uasset_dump.py` — header / name table / import table dump.
- `tools/patch_uasset_names.py` — the FName rewrite above.

### Device pak inventory (authoritative, from remote_list)
58 paks, 4.4 GB, 146,160 entries. This is the **Oct 0.1.2.51** set, which is
NOT the same as the July set in `work/unpack_all` (that mirror is stale and
missing `pakchunk501-514`, `pakchunk51`, and the `Mobile/` ability content).

### Gotcha: pak mounting is a whitelist
The client only `access()`/`stat()`s paks named in its manifest — a new
`pakchunk9998` is **never opened**, so config-override paks under a novel
chunk name are silently ignored. `pakchunk1020` is whitelisted and is the
only place to inject overrides.

### Second crash: selecting a character
Tapping an agent fataled:
`Could not find SuperStruct BP_Lobby_CharacterBase_C to create
BP_Character_LobbyMichele_C`.

This one is a **missing blueprint**, not a version mismatch:
`PM/Content/PaperMan/Core/Characters/BP_Lobby_CharacterBase` only exists in
`pakchunk20`, and `pakchunk16/20/21/22` are **PufferPakRes supplemental packs**
that the Oct manifest does not install. The lobby BPs in `pakchunk100-114`
still import it — and they are byte-identical to the July copies, so the July
`pakchunk20` asset is exactly what they were cooked against.

Dropping `pakchunk20-Android_ASTC.pak` into `PufferResUpdate/` does **not**
work: the client only mounts paks in its manifest whitelist (confirmed with
`hook_open.js` — the new file is never opened). So the assets have to come
through the 1020 shim.

`tools/dep_closure.py <device-content> <donor-tree> <seed.uasset>...` resolved
the minimal set — only three packages:
- `PaperMan/Core/Characters/BP_Lobby_CharacterBase`
- `PaperMan/CyWeapons/Lobby/LobbyWeapon`
- `WwiseAssets/AkSwitch/ViewTarget_Locked`

Result: `work/sessions/merged_pakchunk1020_r4.pak` (624 KB, deployed).
All agent taps work, the detail panel renders (role/class/abilities/weapons),
SELECT turns into SELECTED, and it survives a restart (shim md5 unchanged).

### Full defect inventory (tools/scan_missing_native.py)
Unpacked all 58 device paks (`work/dev_all`, 9.7 GB) and scanned 67,174
uassets against the binary: **14 assets have a parent class that does not
exist in 0.1.1.11**. The three above are the ones the lobby load path touches
and are fixed; the other eleven are in content that only loads later:

| pak | asset | missing parent |
|---|---|---|
| 15 | `CyGameplay/GameMode/MassFight/.../BP_GSEA_UpdatePlayerScore_MassFight` | `CyCalcPlayerCombatEvaluationScore_MB` |
| 15 | `CyGameplay/Shared/GiftSystem/GameplayAction/BP_GPA_AddGiftAttributeSet` | `CyGPAction_AddGiftAttributeSet` |
| 15 | `.../BP_GPA_AddQuestInGift_Gift` | `CyGPAction_AddQuestsInGiftSystem` |
| 15 | `.../BP_GPA_AddQuestInGift_UniqueGift` | `CyGPAction_AddQuestsInGiftSystem` |
| 15 | `.../BP_GPA_RemoveAttributeSet` | `CyGiftAttributeSet` |
| 15 | `.../BP_GPA_RemoveQuestsInGift_UniqueGift` | `CyGPAction_RemoveQuestsInGiftSystem` |
| 40 | `UI/BP/Mobile/Frontend/Common/WBP_FXWindow_Mobile` | `PMFXWindowWidget` |
| 40 | `UI/BP/Mobile/InGame/Escort/WBP_CompetitiveSupply_Mobile` | `CyUWCompetitiveSupplyMB` |
| 40 | `UI/BP/Mobile/InGame/Overhead/WBP_CompetitiveSupplyBox_Mobile` | `CyCompetingComponent` |
| 40 | `UI/BP/Mobile/InGame/SceneMap/WBP_MiniMapScene_Mobile` | `CyMiniSceneMap2D_Mobile` |
| 40 | `UI/BP/PC/InGame/Escort/Feedback/BP_ModeFeedbackTipsArousal` | `CyFeedbackArousalTipsMonitor` |

Same fix applies: reparent by FName rewrite and ship through the 1020 shim.
Re-run the scanner after any client-content change:
```bash
tools/scan_missing_native.py work/dev_all work/patch17/libUE4_1250.so
```

### Also learned
- `CoreRedirects` (`+ClassRedirects`) does **not** affect SuperStruct import
  resolution in this cooked build — tried in both DefaultGame.ini and
  DefaultEngine.ini from inside pakchunk1020, no effect.
- The binary stores class names with the UE prefix (`UCyCheckSupportUse`);
  package imports use the name without it, so a raw substring test misses
  everything unless the prefix is stripped.
- The client re-downloads the whole 4.0 GB pack (6.4 MB/s) if any manifest
  pak is missing — the res state is verified by presence + hash, not merely
  by version.

## 2026-10-25 afternoon — REAL DEVICE progress (huge)

### Setup on the real device (all working)
- APK `work/patch17/base1111man1250.apk` installed; 4.4 GB paks tar-streamed to
  `/sdcard/Android/data/com.idreamsky.strinova/files/PufferResUpdate/`
  (tar-over-adb is fast, ~1 min for 4.4 GB).
- **App dir ownership matters**: dirs created via adb shell (owner `shell`)
  made the game fail `copyResFileFromApp` with FileNotFoundException.
  FIX: `chown -R 10030:10030 /sdcard/Android/data/com.idreamsky.strinova/files`.
- **Termux** installed (arm64 APK from GitHub releases); python installed
  (`pkg install -y python` typed via `adb shell input text ... %s ...` + ENTER);
  dirsrv.py + gwproxy.py copied to `/data/data/com.termux/files/home/strinova/`
  (root cp + chown 10188:10188 = termux uid).
- **dirsrv runs ON DEVICE** (Termux python, root-spawned so it survives):
  `su -c 'cd .../home/strinova && nohup $PREFIX/bin/python dirsrv.py 11001 d1.log 11002 > d1.out 2>&1 &'`
  plus a second instance on 11002. Verified: on-device `nc 127.0.0.1 11001`
  connects and logs. After a PHONE REBOOT: rerun both (processes die) —
  servers + hosts-mount + iptables rules do NOT survive reboot.
- `adb reverse` NOT needed on the real device (server is local).
- DnsConfig.ini written to 4 paths (external files root, external
  UE4Game/PM/, internal files root, internal UE4Game/PM/) in two formats:
  `[GameSetting] DirServerIP/Port` AND `[DirSetting] DirServer=127.0.0.1:11001`.

### THE VERSION GATE — SOLVED
The APK ships an UNPATCHED libUE4.so (md5 bb867d… = libUE4_1117.so) whose
compiled engine version is **0.1.1.11**. The Dolphin update flow compares that
against the cached filelist version (0.1.2.50/51) → "The latest game version
0.1.2.50 is available" dialog → dead end. FIX: replace the device's
`lib/arm64/libUE4.so` with **`work/patch17/libUE4_1250.so`** (md5 1344b3…, the
previous session's version-patched build, made with `patch17/patchver.py`
which rewrites UTF-16 version strings 0.1.1.11→0.1.2.50). Root-swap like
libgcloud. After this: update check passes → TITLE SCREEN with
"App v0.1.2.50 Res v0.1.2.51". (Originals backed up in /data/local/tmp:
libUE4.so.orig, libgcloud.so.orig.)

### Other fixes on the way to the title
- **libgcloud_skipapp2.so** (md5 4352bd…) root-swapped over libgcloud.so —
  it's a single-instruction patch: at 0x66f4f8 `cbnz x19,…` (b5000073) → NOP
  (d503201f) — skips one app-update branch.
- The res update RE-DOWNLOADED the official pakchunk1020 and REPLACED our
  merged Lua-shim pak (md5 changed). Re-pushed `merged_pakchunk1020.pak`
  (md5 2febc708…) after the res state settled (Res v0.1.2.51) — it persists now.
- Bootstrap assets: the APK carries `assets/first_source.ifs.res.png` +
  `assets/filelist.json.png` (disguised, placeholder "http://defulturl") which
  `DolphinHelper CopyResFileFromApp` copies to files/DolphinAppUpdate/ at every
  start. The real update filelist (cures 0.1.2.51) came from
  `dolphin-asia.ldoverseas.com` — STILL ALIVE (curl 200, 4.47 MB = exact local
  copy in work/analysis/dolphin/cures_0.1.2.51.ifs).
- Flow now: update check (HTTPS to online gateway, sv-pub-gw.ldoverseas.com —
  CNAME eo.dnse1.com, alive) → title "Log In" → consent → MSDK picker (Guest) →
  age/DOB+country form (defaults 2008-10-25 = exactly 18, Non-EU) → title
  "Start Game".

### THE REMAINING BLOCKER: dir-server address (error 104)
Tapping Start Game → shim bypasses CheckServerState → DoEnterGame → the client
tries to reach the dir server and fails: **"Your link to Strinova has timed
out. Try again later (104)"**. dirsrv on-device logs ZERO connections.

What was tried (all failed to redirect it):
- DnsConfig.ini in 4 paths × 2 formats — the reader (xref to "DnsConfig.ini"
  utf16 at 0x287360c, code at 0x56276d4) reads section **[DirSetting]**, keys
  `DirServer` + `DirServerVersion` via manual file-parse (0x64ddba8), and
  checks a file-exists helper first — game ignores it regardless.
- `/system/etc/hosts` bind-mount (sv-pub-gw/dtpk/download→127.0.0.1): first
  attempt INVISIBLE to the app — SELinux denied the app reading the bind-mounted
  file (auditd: comm "Dns_100_10030" denied read on hosts). Fix = chcon
  system_file context; then it DID block (update check broke with
  [154140713] "Failed to connect to version server") → **unmounted again**.
  Mount-namespace gotcha: umount must be repeated/verified with `ping` from
  adb shell (app namespace lagged).
- iptables REDIRECT (v4+v6) tcp dport 11001/11002 → 11001/11002: VERIFIED
  working (`nc <gateway-ip> 11001` lands in dirsrv, logged). The game's
  dir-connect still doesn't arrive → the dir server host:port is NOT
  plain tcp:11001 v4/v6, OR the game resolves it to an IP and connects on
  another port. The update phase uses **HTTPS :443** (caught SYN_SENTs to
  0x6382F46D:01BB, 0xB598862B:01BB in /proc/pid/net/tcp6).
- The game's GCloud DNS thread ("Dns_100_10030") retries a hostname every
  ~2.1 s during the 104 timeout — the hostname is still unknown.

### NEXT STEPS (most promising first)
1. **DNS sinkhole/logger**: iptables redirect udp/tcp 53 → local python DNS
   proxy (Termux, port 5353) that LOGS every queried name and forwards. Tap
   Start Game, read the queried hostname → then blackhole exactly that name in
   /etc/hosts (with chcon fix) → client falls back to DnsConfig.ini
   (127.0.0.1:11001) → dirsrv gets the connect.
2. **MITM the online config**: install a root CA (system store, root), proxy
   sv-pub-gw.ldoverseas.com:443, capture the dir-server address in the config
   JSON, rewrite it to 127.0.0.1. (The response likely contains the same
   "dir server" entry the PC client used.)
3. Check whether `LoginSubsystem:OnClickReLoginDirServer(serverIpPort)` is
   Lua-callable from an AutoTest hook (TestUnitLogin has a dir-server IP:port
   editable text!) — a custom shim could SET the dir address before DoEnterGame.
4. The AutoTest debug page (TestUnitLogin) has Text_DirServerIpPort +
   Btn_ReLoginDirServer — reachable only in non-shipping builds
   (`BUILD_SHIPPING` gate seen in LoginPage.lua).

## 2026-10-25 evening — THE 104 MYSTERY SOLVED: dir protocol is UDP 8700

### New tools (all in tools/, deployed to the device)
- **`tap_login.sh [DEVICE] [--fresh] [--first]`** — blind tap-through of the
  whole login flow (title→consent→Guest→age form→Start Game). No screenshots
  needed. `--fresh` force-stops first, `--first` walks the age/country form.
- **`dns_proxy.py`** — on-device DNS logger/sinkhole (port 5353; iptables
  redirects the game's uid-10030 udp/53 to it). Sinkhole file format:
  `domain` → 127.0.0.1, `domain=1.2.3.4` → that IP; `.lan` suffixes stripped.
  Logs every queried hostname to dns.log.
- **`device_server_setup.sh [DEVICE] [--dns]`** — one-shot: pushes+starts
  dirsrv 11001/11002, applies iptables STRINOVA chain (tcp/udp 11001+11002
  redirects, v4+v6), optionally starts the DNS proxy. Re-run after reboot.
- **`udp_probe.py <log> [--echo]`** — binds udp/8700, hexdumps every datagram.

### The discovery chain
1. iptables LOG rule (filter table, `STRINOVA_LOG`, uid 10030, conntrack NEW)
   catches EVERY connection the game attempts — dmesg shows them. (LOG does
   NOT work in the nat table — the first attempt silently logged nothing.)
2. With everything else mapped, Start Game produces exactly ONE kind of
   connection: **UDP 101.32.162.200:8700** — twice (2 ping attempts, 159-byte
   datagrams, ~43 s apart), then the "Your link to Strinova has timed out
   (104)" toast. **The production dir/lobby protocol is UDP 8700**, not the
   TCP-11001 that Waydroid used (Waydroid's client was in the audit/DnsConfig
   fallback path because its online config fetch FAILED; the real device's
   config fetch succeeds via sv-pub-gw and selects production UDP).
3. Redirection works: iptables udp 8700 → 8700 + `udp_probe.py` receives the
   game's handshake requests (src port rewritten by REDIRECT).
4. DNS sinkhole identified the dir host: **klbqom-prod-dir.strinovam.com**
   (the client resolves it every ~5 s while retrying). Sinkholed to 127.0.0.1,
   the handshake now lands in OUR udp/8700 probe.

### Captured UDP 8700 handshake (151 bytes, definitive field map)
```
[0:2]   magic 'uu'
[2:4]   u16 BE 124 = payload len (total - 27)
[4:6]   u16 0x0014 (20)      [6:8]  u16 0x0000
[8:10]  u16 0x00e0 (224)     [10:12] u16 0x0000
[12:16] u32 BE 9 = appid length
[16:25] appid "26894530"
[26:30] u32 BE 0
[30:31] u8 65 = session length
[31:96] session "A" + 64 hex chars (token)
[96:100] u32 BE 0
[100]   u8 10 = addr length
[101:110] addr "127.0.0.1"   ← from our DnsConfig.ini!
[110:114] u32 0x6addc870 (nonce)
[114:118] u32 BE 33 = nonce2 length
[118:151] nonce2 "!" + 32 hex (changes per retransmit, byte[118] counts up)
```
The client retransmits every ~1 s with a fresh nonce2 — that's the 104 retry
loop. Protocol style: GCloud Tconnd session setup.

### Current DNS sinkhole map (/data/local/tmp/sinkhole.txt)
`klbqom-prod-dir.strinovam.com` → 127.0.0.1 (dir);
`sv-pub-gw.ldoverseas.com` blackholed or mapped depending on test;
`download.26894530-1-1.dmpplat.com=43.134.236.81`,
`dolphin-asia.ldoverseas.com=43.174.128.40`, `dl.listdl.com=23.33.126.140`,
`tdm.deltaverse-intl.com=43.134.152.181`, `sg.voice.gcloudcs.com=43.128.84.143`,
`rainbow/jdlog → 129.226.78.41` (guessed). Version check ([154140713]) passes
when sv-pub-gw is MAPPED to its real IP 43.159.104.191 and FAILS when
blackholed — the version/online-config fetch needs it.
NOTE: my proxy initially answered AAAA with ::1 — broke everything (clients
prefer v6); AAAA must return an empty NOERROR. Also Android routing needs
SO_MARK=netId fwmark (0x10064 for this wlan) for the proxy's own upstream
queries — or just use a static map (current design).

### NEXT STEP (the lobby is one protocol away)
Implement the UDP 8700 handshake RESPONSE (Tconnd session setup reply): echo
the header fields back with a session/conv-id assignment, then either keep the
data channel on UDP (needs the Tconnd data framing) or make the reply point
the client at the TCP dirsrv (the request carries "127.0.0.1" — the client
tells the server its addr; the response format decides where it connects).
Sources for the response format: Tconnd code in libUE4 (search 'uu' magic /
7575 const near the send site — find via the 0x6addc870-style nonce gen), or
capture a live response from the real server (101.32.162.200:8700 IS
reachable — tcpdump-style capture via the LOG rule won't show payloads; run
the probe WITHOUT the redirect to see if the real server responds, by
connecting from the device directly: `su -c 'cat payload | nc -u
101.32.162.200 8700'` and sniff the reply with a second socket).

## 2026-10-25 evening part 2 — Tconnd handshake response IMPLEMENTED

### The full UDP 8700 exchange now works
`tools/tconnd_server.py` (v2: `tconnd2.py`) binds udp/8700 on-device and:
1. Receives the client's 151-byte handshake → responds with the captured
   real-server reply (602 bytes, nonce field adjusted)
2. Echoes the client's 79-byte keepalive packets
3. Logs everything to tconnd2.log

**Result: the client ACCEPTS the handshake reply** — the 104 "timed out" error
is GONE. The client processes the auth_key JSON and returns to the title
screen silently (no error, no progress to lobby). The data-channel protocol
(what happens AFTER the Tconnd session setup) is the remaining work.

### Captured UDP 8700 handshake RESPONSE (602 bytes, definitive field map)
```
[0:2]   magic 'uu'
[2:4]   u16 BE 568 = payload len
[4:6]   u16 0x0015 (21) — request had 0x0014 (20)
[6:10]  u32 0x000000e0 — same as request
[10:12] u16 0x0000
[12:16] u32 BE 0
[16:20] u32 BE 16 = business_id length
[20:36] business_id "gcloud.26894530"
[36:44] 8 zero bytes
[44]    u8 3 = status length
[45:48] status "ok"
[48:52] u32 BE 0x00000001 = field count
[52:56] u32 BE 483 = JSON length
[56:538] JSON auth_key_info:
  {"version":"0.1.1","type":"auth_key_info","info":{
    "authkey":"C1F0A9991065D20EB0798E1C5A2FAF34B72E186F9A713EB37EE4BFE76ADAA0F5AA7755C9BD84780A7837F6E9AE878CD867D5DB3E66705174B0",
    "business_id":"gcloud.26894530",
    "open_id":"",
    "subbid":"04000020DECDDD6A67636C6F75642E32363839343533302D",
    "access_ips":["https://sg-offline.gcloud.gcloudsdk.com:443" ×4]}}
[538]   u8 0x00
[539:543] u32 nonce (echoed from request's [110:114])
[543:547] u32 BE 21 = f1 length
[547:568] f1 "wxk158ztg8lli234jgpu\x00" — 20-char conn/session ID
[568:572] u32 BE 37 = f2 length
[572:602] f2 "http://127.0.0.1/cgi-bin/wxvoicereco\x00" — echo of client's addr
```

### Also captured: 79-byte keepalive packets
The client sends 79-byte keepalives to udp/8700 BEFORE the handshake:
```
[0:2] magic 'uu', [2:4] u16 0x0034=52 (total-27)
[4:6] u16 0x0016 (22), [6:8] u16 0, [8:10] u16 0x00de=222, [10:12] u16 0
[12:16] u32 9 + "26894530"
[26:30] u32 0x00000002  ← different from handshake's 0x00000000
[30]   u8 0x30 = 48... actually u32 0x6addcf10 = nonce, then u32 0x21 = 33
       + 32-hex session ID "d24bf0e3058d6dae47c776617723a21"
[then] u32 0x00000001, u8 0x00
```
These are sent continuously (~every 60 s) even before Start Game — the client
already has a session ID and is trying to keep it alive.

### NEXT: Tconnd data-channel protocol
The client accepts the handshake reply (auth_key_info with authkey) but then
needs the DATA CHANNEL to carry the actual protobuf game messages. The
authkey from the real server is session-specific — the client may:
1. Use it to decrypt/encrypt subsequent UDP packets (Tconnd session crypto)
2. Or switch to a TCP data channel using the authkey as credentials
3. Or use it as a token to authenticate a separate HTTPS call

To find out: look at what the client does AFTER accepting the handshake —
it processes the authkey and tries to establish the data channel. Capture
the NEXT packets the client sends (if any) after the handshake reply. If
none: the client validates the authkey against its own credentials and
silently fails. The authkey generation depends on the server's private key
— we'd need to understand the Tconnd crypto to forge valid ones.

Alternative approach: instead of faking the Tconnd auth, intercept at a
HIGHER level — the actual game protobuf messages (the ones dirsrv handles on
Waydroid's TCP 11001). Make the DnsConfig.ini path work on the real device
(Why does the Waydroid client read it but not this one? Maybe the audit-mode
flag is different). Or patch libUE4 to skip the Tconnd handshake entirely
and go straight to the TCP dir protocol.

### Instrumentation knowledge (hard-won, real-device edition)
- iptables/ip6tables work via KernelSU su (one transient "Permission denied"
  that resolved on retry).
- SELinux blocks apps reading bind-mounted files with wrong context — ALWAYS
  `chcon u:object_r:system_file:s0` the bind source.
- Mount namespace lag: verify hosts changes with a ping from adb, and unmount
  twice; the app namespace can keep a stale view.
- `/proc/<pid>/net/tcp` polling (0.2 s) catches SYN_SENT remote addrs (v4-mapped
  in tcp6). awk '$4=="02"'.
- `pkg install` typing: `adb shell input text 'pkg%sinstall%s-y%spython'` +
  KEYCODE_ENTER — %s becomes a space. Wrong: `-ysqlite` merges.
- The device had NO lockscreen interference, but the screen must be ON
  (KEYCODE_WAKEUP) for input taps to land.

## Older Waydroid notes (2026-10-25 morning) — kept for reference


**THE CONFIRM-CRASH IS A STACK OVERFLOW — and it is now patched.**

The user's crash ("Have you played Strinova on PC?" → CONFIRM → crash) was
reproduced with full instrumentation. The ARM-side CrashSight backtrace showed
`EventDrivenSerializeExport` "Serial size mismatch", but the x86-side
**debuggerd tombstone** (`adb logcat -d -b crash` right after the crash)
reveals the true cause:

```
pid: ..., tid: ..., name: FAsyncLoading >>> com.idreamsky.strinova <<<
signal 0 (SIGSEGV), code 1 (SEGV_MAPERR)
Cause: stack pointer is in a non-existent map; likely due to STACK OVERFLOW.
```

Under houdini, translated frames use several× more stack than real ARM.
UE4 creates the FAsyncLoading thread(s) with **stack size 0** (platform
default ≈1 MB) — the loader's deep recursion (EventDrivenSerializeExport →
serial decompress → imports) exhausts it. The "Serial size mismatch" path was
just where the dying stack landed; it was a symptom, not the cause.

**Fix (deployed):** 5 thread-creation sites in libUE4.so pass the name
"FAsyncLoading" (UTF-16 at 0x288f51a / 0x2698014) to FRunnableThread::Create
(0x6424130) with `mov w2, wzr` (stack=0):
`0x65b45f0, 0x65b4888, 0x65b4eb8, 0x65d6078, 0x65d5e00` (VA==file offset).
Patched `mov w2, wzr` (e2 03 1f 2a) → `movz w2, #0x200, lsl #16`
(02 40 a0 52) = **32 MB stack** each. Patched lib:
`work/sessions/r11/libUE4_bigstack.so` (md5 37c73860c80c991c65dc623333319abd).
Deployed to
`/data/app/~~V5Hk8cZfTYRLn12ruHHhQw==/com.idreamsky.strinova-d2NIyB7LA3VL4d48bIZcqw==/lib/arm64/libUE4.so`
(owner system:system, 755). Original backed up at
`/data/local/tmp/libUE4.so.orig` (restore: `su -c cp ... back` + chown/chmod).

Earlier breakthrough the same morning: **per-session Lua crash found and fixed.**
CrashSight's local DB (`/data/data/com.idreamsky.strinova/databases/
crashSight_db_`, root required, table `t_cr`) showed EVERY session since
Oct 24 logged `CreditScoreProxy.lua:204: bad argument #1 to 'difftime'
(number expected, got nil)` — our server never sent credit data so
`creditBanChatTime` was nil. dirsrv.py now pushes `13102 NID_CREDIT_INFO_NTF`
(player_credit: score 100, voice_point 100, ban_chat_time 0) after login, and
handles `13100` req. With that fix the client reached the "Create Your
Investigator" (nickname) page for the first time — the flow is
PC-dialog → (confirm) → nickname creation → lobby.

dirsrv.py now also implements: `1053→1054` ACE login (client then sends its
1051 ACE report), `2063→2064` player_create (nick/sex/guide → code=0+player).
Full NCmdId map: `work/sessions/run6/ncmdid_full.txt` (1197 ids).

## Flow status details from earlier runs (2026-10-25 early)

**Working:** full login flow against the local server, no crash:
title → consent → login → GET_TOKEN(2001) → LOGIN(2051) → friends(11132) →
settings(2304) → achievements(6900) → 2057 INIT_STATE_SYNC_FINISH → shop syncs
(11518/11545/11520/11549/11601/8020) → heartbeats every 10 s (stable for 15+ min).

**Blocked:** the client then shows the Strinova-emblem loading screen frozen at
~55% (byte-identical screenshots for 15+ min = UI not animating), game process
alive at ~56% CPU, `FAsyncLoading` thread idle, no UE4 logcat output, no crash.
It never transitions `UPMGlobalStateMachine` → `EPMGlobalStateType.Lobby`.

**Ruled out this session:**
- FAMAS asset crash (fixed by merged pakchunk1020)
- missing network path (adb reverse — see below)
- missing post-login pushes: 2072 role_cfg_sync + 2076 role_sync (owns role 101)
  + 2084 role_skin_sync + 2060 player_sync + 2062 setting_sync — all delivered
  (both early after 2052 and late after 8020), accepted silently, connection
  stays healthy → **does not unblock the load**
- ACE anti-cheat gate: 1053 ts_ace_login_req now answered with 1054 code=0
  (client then proceeds to send 1051 ts_ace_report — flow advanced) → does not
  unblock the load either

(Note: the "~55% loading screen freeze" observed here was later explained —
the load simply takes 25-35 min under houdini and THEN the PC dialog appears.
It was never actually deadlocked.)

## Instrumentation knowledge (hard-won)

- **frida works under root** (frida-server-x86_64 pushed to /data/local/tmp,
  run via `su`), and hooks on ARM64 code INSTALL successfully under houdini —
  **but they never FIRE** (translated x86 code bypasses the trampolines).
  Useful only for module/memory inspection, not interception.
- **The authoritative crash record is the debuggerd tombstone**:
  `adb logcat -d -b crash` right after a crash (x86_64 truth incl. stack
  overflow diagnosis). CrashSight's ARM-reconstructed backtrace
  (`app_crashSight/tomb_*.txt` and its sqlite `t_cr`/`t_lr` tables) is
  useful for the Lua-side errors and ARM PCs, but can mislead about cause.
- CrashSight DB `t_cr` rows contain UTF-16 "Custom Report" blobs with Lua
  error messages — decode with `.decode('utf-16-le', 'ignore')`.
- libUE4.so on device: VA == file offset; base was 0x400022600000 in one run
  (changes per boot). The fatal checkf format string
  `"%s: Serial size mismatch: Got %d, Expected %d"` sits at 0x25bee06; the
  checkf BL is at 0x65acf88 (logger target 0x63e0800) inside
  EventDrivenSerializeExport (func 0x65acbe0..0x65ad1f8).

## How to run a test session

```bash
source /home/quang/Documents/PS/activate.sh
D=192.168.240.112:5555
cd /home/quang/Documents/PS/strinova-emu

# 1. servers
nohup python3 tools/dirsrv.py 11001 work/sessions/runN/dirsrv-11001.log &
nohup python3 tools/dirsrv.py 11002 work/sessions/runN/dirsrv-11002.log &

# 2. adb reverse tunnels — REQUIRED, and they are LOST whenever the container
#    restarts (NTP clock jump) or adb reconnects. Re-check with `adb reverse --list`.
adb -s $D reverse tcp:11001 tcp:11001
adb -s $D reverse tcp:11002 tcp:11002

# 3. launch (GameActivity not exported; SplashActivity is the launcher)
adb -s $D shell am start -n com.idreamsky.strinova/com.epicgames.ue4.SplashActivity

# 4. UI taps (1920x1050): title "Log In" (960,825) → consent "Agree" (1037,575)
#    → login page "Log In" (960,590). First run may show a 3D character
#    cinematic first (auto-advances ~30 s).
```

Gotchas:
- Waydroid container has its own netns — 127.0.0.1 inside ≠ host. Without the
  reverse tunnels the client hangs forever on "Connecting...".
- `adb push` into `.../PufferResUpdate/` fails ("remote fchown") — push to
  `/data/local/tmp/` and `cp` via shell.
- The Bash tool display corrupts long hex lines — parse logs with Python into a
  file and Read the file, never trust displayed hex.
- UE4 logcat lines are duplicated ~20x (build bug); dedupe.
- Device clock jumps (NTP) — correlate by host-side dirsrv timestamps.
- The game cannot write `UE4Game/PM/Saved/Logs/PM.log` ("CAUTION: UNABLE TO
  CREATE LOG FILE"). Creating the dir with 777 did not help — the path is
  likely created relative to something else; still no PM.log. (If we ever get
  PM.log working, it will likely show exactly what the loader waits for.)

## Crash diagnosis from previous session — RESOLVED

SIGABRT ~14 s after sync finish: symbolized (ue4_sym.py + ue4_func_strings.py,
libUE4_1250.so BuildId 8b6d0c30…) as `FAsyncLoadingThread →
EventDrivenSerializeExport → "Serial size mismatch: Got %d, Expected %d"`.
Cause: videomod2 pakchunk1020 (Lua-only) **replaced** the official pakchunk1020
which holds 30 FAMAS lobby assets (Skins/Lobby005-204 + S102/S107 Mesh_Lobby).
Fix: `work/sessions/merged_pakchunk1020.pak` = official 30 files + 6 Lua shims
(12 files incl. `_orig`). Pushed to device (md5 2febc708348471d04fb706d26ed70a73).
Verified: no more crash.

Lua shims (Puffer-XOR, key in tools/decrypt_lua.py): LoginMediator
CheckServerState→DoEnterGame; LoginPageBase CheckReadPolicy→true+show
Btn_EnterGame; PlayBgVideo no-ops on GameResUpdate/LoadingAssetPage/
LoadingAssetPageMobile/LoginPageBase. Markers: grep logcat for `PS_MOD`.

## Protocol reference (extracted)

- Full NCmdId map: `work/sessions/run6/ncmdid.txt` (parsed from ProtoEnumDefine.lua).
  Login phase: 2001/2002 GET_TOKEN, 2003/2004 GET_LOBBY_INFO (never sent by
  client so far), 2051/2052 LOGIN, 2057 INIT_STATE_SYNC_FINISH_NTF,
  2059 KICK_LOBBY, 2060 PLAYER_SYNC, 2062 SETTING_SYNC, 2063/64 PLAYER_CREATE,
  2067-70 SETTING_SYNC/UPDATE, 2071-76 ROLE_CFG/ROLE_SYNC,
  2077/78 WEEK_FREE_ROLES, 2079-84 ROLE_SKIN_CFG/ROLE_SKIN_SYNC,
  1051 TS_ACE_REPORT_REQ, 1052 TS_ACE_CALLBACK_NTF, 1053/54 TS_ACE_LOGIN.
- Full proto schemas in FileDescriptorProto text: `work/proto_txt/*.txt`
  (ncmd_cs.txt is the big one; common.txt has `player`).
- Valid role ids (from CSV/Role.uasset row prefixes): 101,105,107,108,109,110,
  112,124,128,131,132,133,137,146. Role 101 = Michelle.
- Wire format: `[u16le total][u16be seq][u32le msg_id][u32le result][protobuf]`.
- Observed client sync flow (fresh cycle): 2051 → 11132 → 2304 → 6900 →
  11518/11545/11520/11549/11601/8020. Relogin cycle: drops 2304, adds 1053
  (ACE login) after 6900 and 1051 (ACE report) after 8020.

## Current dirsrv.py behavior

- 2001 → 2002 (token 'local-lobby-token-0000000000000000', lobby 127.0.0.1:11002)
- 2051 → 2052 (account 4007305471, player "Player", level 1)
- 6900 → 6901 then 2057 (this ordering pushes the client past the sync phase)
- 11132/2304/11518/11545/11520/11549/11601/8020 → minimal empty/success bodies
- 1053 → 1054 code=0
- after 2052: pushes 2072 (role_cfg v1, 14 roles), 2076 (owns role 101),
  2084, 2060 (self in player list), 2062 (is_sync=1)
- heartbeats 1001 → 1002

## Where it's stuck + next steps

The loading screen freeze with byte-identical frames means the game thread is
blocked or busy in one long operation; FAsyncLoading idle suggests a
synchronous/blocking load on the game thread, or a wait on something
client-local. Ideas ordered by promise:

1. **Get UE4's own log** (PM.log or logcat from the loading phase). PM.log
   creation currently fails; investigate the exact path (maybe
   `/data/data/...` or the `-log` cmdline), or `adb logcat` full dump with a
   huge buffer during the stuck phase (we saw ZERO UE4 lines — suspicious).
2. **Ghidra `UPMLoginSubSystem::EnterGameAfterAuthed` + `UPMGlobalStateMachine`**
   (`EnterGameAfterAuthed` FName at 0x2a121dc) to find the exact wait
   condition between load-complete and Lobby state.
3. **Frida**: blocked — no root in Waydroid, game not debuggable, frida-gadget
   would need an APK repack (possible via existing repack_raw.py pipeline).
4. Try restoring real PlayBgVideo (remove one no-op) in case the flow expects
   the media player to reach an error/end state.
5. Check if the client expects GET_LOBBY_INFO (2003) or the login_queue flow
   (2049/2050) on some cycle.
6. Suspect environment: the whole load runs under houdini; consider testing on
   a real ARM device or ARM Windows emulator for comparison.

# ---- 2026-12-28: REA analysis of the pristine Game/ set + offline plan ----

## What is in Game/ (original, unspoofed set)

- `Strinova-Android-SEA-technical-test-0.1.1.11-universal.apk`
  (sha256 `72eb4ed0f80bea64615faf4d881c2dc2ce03d9450789a8d3b183930ebef549cb`,
  1,177,233,379 B).  REA `inspect_android_package`: package
  `com.idreamsky.strinova`, **versionName 0.1.1.11, versionCode 41**,
  minSdk 21 / targetSdk 35.
  - `lib/arm64-v8a/libUE4.so` md5 `6ce73e46181d9a772b02bdecc2417998`
    (sha256 `12e0afe9ec5cbfa8ad820eda9e3ceed8bacfa031cbbeb5a0486b9917bedadc22`);
    its only UTF-16 version string is **0.1.1.11**
    (`DefaultGame.ini: ProjectVersion=0.1.1.11, ClientVersion=181131`).
  - `lib/arm64-v8a/libgcloud.so` md5 `55c1fe0d973e06b4ef8120bb66f69c8f`
    (unpatched).
  - `assets/main.obb.png` holds the base paks (pakchunk0,1,2,3,5,10,11,300)
    -- pakchunk0's `PM/Config/DefaultGame.ini` is readable with
    `repak -a <AES key> get`.
- `com.idreamsky.strinova/files/` = the 0.1.1.17 content state:
  `DolphinResUpdate/base_version.txt = 0.1.1.11`,
  `DolphinResUpdate/filelist.json` ver **0.1.1.17** (+ `Game_Patch_0.1.1.13..17`,
  `pakchunk35`, `..._cures.ifs.res`), `PufferResUpdate/` = 77 paks / 5.0 GB +
  `puffer_res.eifs`, `DolphinAppUpdate/` (placeholder from the APK),
  `msld/` (config + product list).
  This is the matching original pairing for the 0.1.1.11 APK: the
  base version in `base_version.txt` equals the APK's engine version, so no
  version-string spoof is needed for it.

## What the old "0.1.2.50 spoof" actually changed (for reference)

- `backup/.../client/libUE4.so` md5 `1344b3af...` = the same 0.1.1.11 binary
  with the UTF-16 version string rewritten to **0.1.2.50**.
- `backup/.../client/libgcloud.so` md5 `9c6fcda0...` differs from the original
  at exactly two instructions:
  - file 0x416db4: `uxtb w24,w0` -> `mov w24,#1` (force eifs md5 check ok)
  - file 0x66f4f8: `cbnz x19,...` -> NOP (skip app-update branch)
- `Game.ini` `[DolphinAndroidSection] ResVersion=0.1.2.51` + the 0.1.2.51
  PufferResUpdate (77 paks from Oct 2026).
So the spoof existed only to satisfy the online Dolphin/Puffer version check
which reports the newest release (0.1.2.50/51) to a 0.1.1.11 client.

## Network endpoints the 0.1.1.11 client knows (from DefaultGame.ini / configs)

- Dir server: `[/Script/PMGame.PMOnlineServiceHandle_Dir] DirServerIP=klbqom-prod-dir.strinovam.com DirServerPort=11001`
  (audit: `klbqom-tishen-dir.strinovam.com`).
- Dolphin (version/app update): `[DolphinAndroidSection] ChannelId=1001735,
  ResVersion=0.0.0.0, UpdateUrl=download.26894530-1-1.dmpplat.com`.
- Puffer (resource update): `[PufferAndroidSection] ChannelId=1002376,
  UpdateUrl=puffer.26894530-11-1.dmpplat.com`.
- MSDK online gateway: `https://sv-pub-gw.ldoverseas.com/public-gateway`
  (also in `assets/msld/config/msCompanyConfig`).  libUE4 has a static
  online-gateway config initialised at `0x883ad58` (called from the guard
  initializer at `0x8839c80`, object at `0xacd70d0`) holding that URL + RSA
  public key + two keys (`9RdN8YlmVs8bmvhbG5FV`, `VT217QH7THP40jmhcCzf`).
- Logging: `rainbow-prod-jdlog.ldoverseas.com`, `common.klbq.qq.com:8000`.
- CDN: `klbq-cdn-1300343128.cos.ap-shanghai.myqcloud.com/Client/GameRes`.

## libUE4 / libgcloud landmarks (ARM64, VA == file offset in .text)

- libUE4 imports `CreateDolphin`/`ReleaseDolphin`/`CreatePuffer`/
  `GCloud_UpdateUIThread` from libgcloud; PLT stubs at 0x98bf5e0 / 0x98bf5b0 /
  0x98bf670 / 0x98bf5a0. Call sites (BL): CreateDolphin 0x556461c,
  ReleaseDolphin 0x5562b50/0x5562dbc/0x5567ecc, CreatePuffer 0x5574018,
  GCloud_UpdateUIThread 0x5562508 -> the native Dolphin/Puffer subsystem lives
  around 0x556f000..0x5572500.  Strings there are UFUNCTION/property names:
  `StartupPuffer`, `EPufferResState`, `OnPufferInitResult`,
  `OnPufferInitProgress`, `OnPufferDownResult`, `OnPufferDownProgress`,
  `OnPufferRestoreResult`, `OnPufferDownRestoreProgress`, `UpdateFileList`,
  `LoadLocalFilelist`, `CheckFilelistMd5`, `RestoreEnd`, `DownloadBrokenFile`,
  `GetResURL`, `GETFILELIST`, `DownloadQTCVFSDB`, `UpdateQTCVFSDB`,
  `DolphinUpdateComplete`, `DolphinErrorGroup`, `GetResVersion`, `AppVersion`,
  `SetPCAppVersion`, `ShowDolphinPage`, `WidgetClassDolphinUpdateMB`.
  (The Puffer/dolphin update state machine is the piece that keeps retrying /
  errors 154140713 when offline.)
- libgcloud: exported `CreateDolphin`, `CreatePuffer`, `CreateVersionManager`,
  `GZEUS*Version*`; class `dolphin2::qts_gcloud_version_action_imp`
  `CheckConfig` at 0x4f44b0 (xref to the "...CheckConfig..." log strings at
  0x8476cd..0x84795d).  It validates app/src version, game id/key, server url,
  update type before starting the version request.
- Lua dev-login path (potential offline login without MSDK):
  `LoginPageMobile:Construct` sets `DEV_ENVIRONMENT=true` when
  `BasicFunctionProxy:CanUseNativeLogin()` (native
  `PMLoginSubSystem::CanUseNativeLogin`, string at 0x298ddb1) is true;
  then `LoginPageMobile:InitPage` fills `Txt_OpenId`/`Txt_Token` and
  `LoginMediator:LoginProcess` -> `LoginSubsystem:OnClickLogin(openId, token)`.
  That is the "develop" channel path (`LoginDefine.LoginChannelType.LCT_Develop`).
  With it the login does not need the MSDK guest gateway.

## Server-side state (dirsrv.py)

33 explicit handlers (2001, 2051, 2063, 2090, 2304, 2401, 2404, 2406, 2408,
2410, 2417, 3001, 4001, 4003, 4043, 4046, 4201, 6103, 6117, 6120, 6800, 6820,
6900, 7403, 7421, 7997, 7999, 11132, 11518, 13100, 13600, 1001, 1053) and the
schema-aware generic fallback for the rest of the ~480 catalog requests.

# ---- 2026-12-29: REA 7.2.0 update + re-analysis of the fresh libs ----

## REA update
- Updated from `rea-agents@7.1.0` to **7.2.0** via
  `npx -y rea-agents@7.2.0 setup --yes`; npx cache path
  `/home/quang/.npm/_npx/b97774f43ca470c9/node_modules/.bin/rea`.
  `~/.config/opencode/opencode.json` now points the `rea` MCP server at 7.2.0
  (running pid 4372; started 23:32 with `GHIDRA_HEADLESS_MAXMEM=4G` from the
  then-current config; config was later raised to 8G, so the MCP server needs
  an OpenCode restart to pick 8G up).
- `rea config` cannot persist `GHIDRA_HEADLESS_MAXMEM` or
  `REA_GHIDRA_ANALYZER_OPTIONS` (env-only; only provider paths persist).

## REA analysis results (`work/rea_libs/`)
- `libgcloud.so` (11 MB): `rea inspect --snapshot libgcloud.snapshot --json`
  succeeded in 2m55s (Ghidra 12.2, heap 4G, disabled analyzers
  `Decompiler Parameter ID,Non-Returning Functions - Discovered`):
  **21,867 procedures, 22,871 strings**. Snapshot + `libgcloud.inspect.json`
  kept. A `rea search ... "CheckConfig" --snapshot` re-ran the full 2m39s
  analysis (snapshots only cache query results, not the analyzed DB) and
  cached `search_strings` hits for `CheckConfig` / the
  `[dolphin::gcloud_version_action_imp::CheckConfig] ...` log strings
  (0x93779d..0x93795b).
- `libgcloudcore.so`: inspect succeeded in 51s: **3,069 procedures,
  2,574 strings**; snapshot + inspect JSON kept.
- `libUE4.so` (176 MB): first `rea inspect` at `GHIDRA_HEADLESS_MAXMEM=4G`
  **ran out of Java heap after ~22m25s** in
  `ConstantPropagationAnalyzer.flowConstants` ->
  `SymbolicPropogator.SavedFlowState` -> `OutOfMemoryError: Java heap space`
  (reported evidence in `libUE4.oom-4g.inspect.json`).  A full run at 8G was
  previously cancelled by tool-server restarts after ~40 min, not by OOM.
- Memory-safe **libUE4.so analysis SUCCEEDED** (00:12:04 -> 01:30:15,
  rc=0, Ghidra total time 4650 s = 77.5 min, no OOM; 8 GB heap was enough,
  no 10G fallback needed): `work/rea_libs/run_analyze_ue4_project.sh` with
  `GHIDRA_HEADLESS_MAXMEM=8G`, `-max-cpu 6`, preScript
  `ghidra_scripts/TuneAnalysis.java` (disables `Decompiler Parameter ID` +
  `Non-Returning Functions - Discovered`; sets
  `Basic Constant Reference Analyzer.Max Threads=1` — the analyzer registered
  for AArch64 is **Basic** Constant Reference Analyzer, not ARM's; option path
  verified in the log), postScript REA's `ReaGhidraNoReturnFix.java`, timeout
  14400s. Project saved at
  `work/rea_libs/ghidra_projects/libUE4proj.{gpr,rep}` (~3.0 GB). First
  attempt was restarted after 1.5 min because the wrong analyzer name was
  used; the 4G full-Ghidra attempts OOM'd at ~22 min.
- `work/rea_libs/rea_ue4.sh` wraps REA with
  `REA_GHIDRA_PROJECT_PATH=.../libUE4proj.gpr` (existing-project mode, read-only
  private copy, program `libUE4.so`); each CLI query takes ~18-25 s instead of
  a full re-analysis. `rea inspect ... --snapshot libUE4.snapshot` succeeded
  (24.8 s): **139,090 procedures, 156,163 strings**; snapshot is
  `work/rea_libs/libUE4.snapshot`, inspect evidence
  `work/rea_libs/libUE4.inspect.json`.
- **Address shift:** REA/Ghidra loads this ELF with image base `0x100000`, so
  REA addresses = ELF VA + 0x100000 (e.g. CreateDolphin call site 0x556461c ->
  `0x566461c`, inside `FUN_056645d8`; CreatePuffer call site 0x5574018 ->
  `0x5674018`, inside `FUN_05673fd4`). Decompilations saved as
  `work/rea_libs/dec_566461c.json` and `dec_5674018.json`.
- Note: `rea search --kind strings` returns Ghidra addresses too (StartupPuffer
  strings at 0x28ac03e UTF-16 and 0x2b4642a ASCII).

## No OOM lessons
- The option is registered only under the processor-specific analyzer name;
  list registered options in a preScript to confirm (`ListAnalyzers.java`).
- Ghidra's own `analyzeHeadless` honors `GHIDRA_HEADLESS_MAXMEM` directly and
  does not need REA's wrapper.
- `REA_GHIDRA_CHECKPOINT_DIR` cannot be combined with analyzer overrides
  (REA config rejects it); building the project with analyzeHeadless is the
  workaround.

# ---- 2026-12-29: pristine 0.1.1.11 + 0.1.1.17 on-device run ----

## Device setup (fresh, pristine)
- OnePlus PKG110 `3B659R00RHQ00000` (Android 17, KernelSU root), app UID 10385,
  Termux UID 10386. Pristine APK `com.idreamsky.strinova` 0.1.1.11 installed
  (libUE4 md5 `6ce73e46181d9a772b02bdecc2417998`, libgcloud md5
  `55c1fe0d973e06b4ef8120bb66f69c8f`), pristine 0.1.1.17 content
  (`PufferResUpdate/`, 77 paks) at
  `/sdcard/Android/data/com.idreamsky.strinova/files`.
- Internal override `Game.ini` at
  `/data/data/com.idreamsky.strinova/files/UE4Game/PM/PM/Saved/Config/Android/Game.ini`:
  `[DolphinAndroidSection] ResVersion=0.1.1.17`; title shows
  **App v0.1.1.11 Res v0.1.1.17**. No version spoof.
- Server scripts run in Termux (`/data/data/com.termux/files/home/strinova`)
  from `/data/local/tmp` copies; logs in Termux home `strinova/{d1,d2,t,upd,http}.log`.
  State files in `/data/data/com.termux/files/home/work/tmp/`
  (`player_state.json`, `tutorial_state.json`), owned by 10386.
- Local update gate: TCP 8085 (`test_update_srv.py` on device, magic `22 55`,
  VersionUpdate no-update for APK 0.1.1.11 / RES 0.1.1.17, PufferUpdateRsp
  md5 `10482d4cf38739f9c59e823237340c4a`); local HTTP 8086; dirsrv
  11001/11002; UDP 8700 `tconnd_fwd.py` STILL forwards the handshake to
  real `101.32.162.200:8700`.
- Still online-dependent: MSDK login `sv-pub-gw.ldoverseas.com` (TLS) and
  Tconnd UDP handshake. Assigned `klbqom-prod-dir.strinovam.com -> 127.0.0.1`
  in hosts; iptables `STRINOVA` chain redirects 11001/11002/8700/8085/80
  (owner-0 RETURN).

## Server features verified on real client
- **Immediate nickname**: on this build the naming page calls
  `NID_PLAYER_RENAME_REQ` **2406** (not 2063/player_create). `dirsrv.py`
  handles both 2063 and 2406; after 2406 it persists nick, replies 2407 and
  pushes `2060 player_sync_ntf` + `6200 attribute_sync_ntf` immediately
  (`push_player_identity`). Typed `NovaPilot` on the naming page → server
  saved it, HUD top-left showed `NovaPilot` right away; next login's
  `login_res` + 6200 carry it too.
- **Tutorial completion persists**: `tutorial_state.py` writes with
  fsync+replace. Defaults now `TUTORIAL_GATE=0` / `TUTORIAL_AUTOCOMPLETE=1`;
  4046/2410/2406/2063 mark complete and push `2403` + `2416 train=2`. Rename
  marked completion (`completed_source: player_rename nick='NovaPilot'`);
  state survived app force-stop. Manual gate still works with
  `TUTORIAL_GATE=1`.
- **Default dorm role Celestia**: `SHOW_ROLE_ID=146` (Celestia/HuiXing),
  `OATH_TASK_ID=40008`. After naming the client sent
  `8003 NID_SALON_SETTING_ROLE_REQ` with role value 146 (`0x92 0x01`); the
  apartment rendered Celestia. Role 146 varint check is in
  `test_unlocks_flow.py`.
- Tests: `test_unlocks_flow`, `test_naming_flow`, `test_tutorial_flow`,
  `test_room_flow`, `test_skin_apply` all pass after these changes.

## Skip tutorial → naming page (still being tuned)
- Flow observed: log in → consent Agree → Log In → PC question ("Never
  tried", CONFIRM ~(1383,1058)) → opening 2D cutscene with SKIP top-right
  (2335,76) → confirm dialog (~1660,805).
- With fresh state and `GUIDE_NAMING_STEP=1` (`deploy_restart_step.sh 1`),
  skipping the opening cutscene sent `2404 type=1 value=1` and opened
  `NamingPageMobile` (`PlayerNamePage`); after rename 2404 value=2 closed it
  and entered the apartment lobby. With `GUIDE_NAMING_STEP=2` (default) or
  completed state, skipping the opening cutscene still landed in the 3D
  "Lawine: I've entered the defense system..." beginner sequence instead of
  the naming page/lobby.
- Root cause found with Frida: `NewPlayerGuideProxy:CheckSubSystem()` caches
  `CurStep = GetNextStep(native GetPlayerGuideCurStep(1))` once. Server
  pushes `2403` in `push_syncs` 0.1 s after `2052 login_res`; the Lua check
  runs before the push, so it caches step 1 while native later reports 8
  (Frida at PC prompt: `CurStep=1 native=8 hasSub=true`). The 5 s
  `guide_ticker` cannot fix an already-cached Lua CurStep.
- Experiment: `EARLY_GUIDE_PUSH` (`TUTORIAL_EARLY_GUIDE_PUSH=1`, default on)
  sends `2403/2416` **before** `2052 login_res`. After this, at PC prompt
  with completed state: `CurStep=-2 native=8 hasSub=true`; still saw opening
  cutscene + 3D Lawine sequence after skipping. Later query calling
  `GetPlayerGuideCurStep(2)` over Frida hung the RPC reply (avoid; only
  index 1 safe).
- The game's own skip path is in Lua:
  `LoginPageBase:OnClickedLoginSkipSequence()` →
  `GameInstance:SetLoginIsSkipSequence(true)` +
  `NewPlayerGuideProxy:SkipLoggingStep()` (disables all DT_Guide rows except
  step 2=PlayerNamePage) + `NtfDoLogin`; `DebugMapFunc.SkipNewPlayerGuide`
  does `ReqUpdateGuideStep(1,8)` + `SetTrainFlag(2)` +
  `SetLoginIsSkipSequence(true)`. Reaching naming with fresh state already
  works via skip-cutscene + step 1; for completed/step-2 state need either a
  server-timing fix, a client-side Lua/pak patch to refresh `CheckSubSystem`
  / call the skip-sequence path, or accept the cutscene skip.
- Frida helper: frida-server 17.27.2 pushed to `/data/local/tmp/frida-server`
  (host has frida 17.27.2 in `/home/quang/Python_venv/Modnova`).
  `/tmp/opencode/frida_lua_agent.py` spawns the app paused, hooks
  `luaL_loadbufferx` to capture the main lua_State, exposes `exec` via
  `luaL_loadstring/lua_pcallk`. Useful for invoking
  `NamingPageMobile:OnClickCreatePlayer()` / inspecting `CurStep`.
  On-device `input tap` on the naming CONFIRM button did not fire the Lua
  click (button was enabled, text `NovaPilot`); direct Lua
  `page:OnClickCreatePlayer()` produced 2406 and completed rename.

## Open at that moment (all resolved later — see final section below)
- Skip-to-naming/relogin guide-cache race not fully resolved.
- Offline: local Tconnd handshake reply (replace forwarding), local
  MSDK/dev-login bypass, local GCloud update server folded into normal
  tooling (currently `test_update_srv.py` experiment).
- APK patch: bake `DefaultGame.ini` (`DirServerIP=127.0.0.1`,
  `UpdateUrl` local valid host/config, `ResVersion=0.1.1.17`) into
  `pakchunk0` inside `main.obb.png`, repack + zipalign + re-sign, test
  without root/iptables. `Game.ini UpdateUrl=127.0.0.1` alone gave
  `[154140707]` and no connection (needs hostname/port or native patch).

# ---- 2026-12-29 (final): FULL OFFLINE PATCHED APK WORKS ----

Artifact: `strinova-emu/out/strinova-0.1.1.11-offline-patched.apk`
(size 1,118,804,035, md5 `969839ad01b7f1da2b03dea9a601c72a`, signed debug
key v1+v2+v3, package unchanged `com.idreamsky.strinova` 0.1.1.11/versionCode
41).  `Game/` stays pristine.

## Test result (fresh install, airplane mode, no root tricks)
Environment for the final test: app uninstalled/reinstalled with the patched
APK (fresh UID/data, pristine 4.9 GB content restored to
`/sdcard/Android/data/com.idreamsky.strinova/files`), device in airplane mode
(only `lo` up), `/system/etc/hosts` reduced to localhost only, ALL
`iptables`/`ip6tables` `STRINOVA` NAT rules flushed, no `dns_proxy`, no Frida.
Local servers only on 127.0.0.1: dirsrv 11001+11002, update_srv 8085,
local_http_srv 8086 (and tconnd_srv 8700, which was never contacted).

1. Launch -> title `App v0.1.1.11 Res v0.1.1.17` offline.
2. Fresh server state (Player / tutorial incomplete): tap title `Log In`
   (no consent dialogs) -> PC question -> tap CONFIRM `(1390,1060)` ->
   **directly NamingPage** (opening cutscene/tutorial match skipped).
3. Tap nickname field `(1380,485)`, type `NovaPilot`, tick IME ✓ `(2613,1220)`,
   tap CONFIRM `(1390,1060)` (earlier apparent miss was just tapping the
   visual center at 1035; 1060 hits): client sends `2406`, dirsrv saves nick,
   replies 2407, pushes `2060` + `6200` immediately, marks tutorial complete,
   pushes `2403/2416`; apartment opens with HUD `NovaPilot`, Lv67, 69,420,
   default role Celestia (client sends `8003` with role 146).
4. Force-stop -> relaunch offline -> Log In -> PC CONFIRM -> **directly the
   apartment lobby** with NovaPilot + Celestia, no tutorial/naming screen
   (`2403 CREATE=8`, new `8003` role 146). State persisted in Termux files.
5. All five host regression tests pass (`unlocks`, `naming`, `tutorial`,
   `room`, `skin_apply`).

## Patches baked into the offline APK
1. `lib/arm64-v8a/libUE4.so` (file offset 0x53eeb60, `c0 03 5f d6` = `ret`):
   neuters the fatal callback that prints "The game resource file is
   corrupted, please repair game and try again." / "Pak chunk signature check
   failed!" and calls abort.  Symptom without this patch: repacked OBB paks
   load far enough to invoke the check, then native SIGABRT in
   `FChunkCacheWorker` (tombstone stack 0x53eebd4 -> ...; message string at
   0x288b96c).  With the callback turned into a `ret`, the repacked paks mount
   and the game runs normally.
2. `lib/arm64-v8a/libgcloud.so`:
   - 0xfbc70 `CNetwork::GetNetworkState`: `mov w0,#2; ret` (bytes
     `40 00 80 52 c0 03 5f d6`).
     Online this function returned 2; in airplane mode it returns 0/no network
     and GCloud refuses the version connection.  Forcing 2 makes the local
     update exchange work with no network interface.
   - 0x20e9b4 (2 instructions replacing `mov x0,x23; bl AString::c_str` in
     `gcloud_dns_localdns` before `getaddrinfo`): `adrp x0,0x7b0000` +
     `add x0,x0,#0xe05` -> x0 points at static `"127.0.0.1"` string in
     libgcloud, so the version/puffer server hostname always resolves to
     loopback while `UpdateUrl` stays the original pattern
     (`download.26894530-1-1.dmpplat.com` / `puffer.26894530-11-1.dmpplat.com`)
     so GCloud config validation still passes.  `localhost`/`127.0.0.1` as
     UpdateUrl are rejected with [154140707]; hosts/iptables not needed now.
3. `assets/msld/config/msCompanyConfig`: `ms_host_online` =
   `http://127.0.0.1:8086/public-gateway`, `ms_host_online_pure` =
   `http://127.0.0.1:8086`.  Boot announcement
   `POST /public-gateway/ms-pcsys/sdk_/announcement/showContext` (and MSDK
   privacy GETs) hit local_http_srv 8086; generic `code:0` JSON suffices.
4. `assets/main.obb.png` rebuilt (all entries STORED) replacing two paks
   (repacked V9/Zlib via `tools/repak/repak -a <key>`, unencrypted index,
   original `.sig` files left unchanged):
   - `PM/Content/Paks/pakchunk0-Android_ASTC.pak` -> DefaultGame.ini:
     `[/Script/PMGame.PMOnlineServiceHandle_Dir] DirServerIP=127.0.0.1`
     (verified: internal Saved/Game.ini with same section also works; host
     entry for `klbqom-prod-dir.strinovam.com` no longer needed) and
     `[DolphinAndroidSection] ResVersion=0.1.1.17` (fresh install title shows
     Res v0.1.1.17; without Saved/Game.ini it otherwise shows 0.0.0.0).
   - `PM/Content/Paks/pakchunk1-Android_ASTC.pak` -> patched Lua overrides
     compiled with Lua 5.4.7 `luac -s`, XOR-obfuscated with the usual 256-byte
     key:
     * `Business/Login/ViewComponents/LoginPageBase.lua` OnClickedLogin:
       no policy check; sets `GameInstance:SetLoginIsSkipSequence(true)`,
       `NewPlayerGuideProxy:SkipLoggingStep()`, writes fake dev credentials
       `Txt_OpenId = 95be8ae9fa454920d5e5f58bab7700abef0e6464fd03b40b649e00ac6d47a831`,
       `Txt_Token = "012345678"`, then sends `NtfDoLogin LCT_Develop`.
       Bypasses MSDK guest login entirely (no network, no consent UI).
     * `Business/Login/ViewComponents/Mobile/LoginPageMobile.lua`:
       `ShowLoginPage`, `OnClickEnter`, `OnClickedLoginSkipSequence` all call
       `self:OnClickedLogin()`.
     * Server guide default is now `GUIDE_NAMING_STEP=1` (= step 1 completed)
       with `EARLY_GUIDE_PUSH=1`; early 2403 arrives before Lua's cached
       `CheckSubSystem` read, so fresh account reads native=1 ->
       GetNextStep()->2 = PlayerNamePage; completed account sends 8/-2 =
       DONE -> direct lobby.  `2403` early push is sent before 2052 login_res.
5. Re-signed with `strinova-emu/tools/debug.keystore` (alias
   androiddebugkey, store/key pass `android`, v1+v2+v3, minSdk 21) after
   `zipalign -f -p 4`.

## Local server files for offline APK
All under `strinova-emu/tools/`:
- `dirsrv.py` (loaded on device; dependencies `player_state.py`,
  `tutorial_state.py`, `unlocks_data.py`; state JSON in `work/tmp/`).
- `test_update_srv.py` (updated: IPv6 dual-stack bind `::` with `IPV6_V6ONLY=0`
  and safe address formatting; captures template `upd_s1.bin` 41 B + `upd_s3.bin`
  359 B; run with templates dir arg, e.g.
  `python update_srv.py /data/local/tmp upd.log` or copy to device's Termux
  home).
- `local_http_srv.py` (8086, dual-stack): 200 empty-success JSON for
  `announcement/showContext`, generic `code:0` JSON for other MSDK paths,
  serves `puffer_res.eifs` if requested; files `upd_s1.bin`, `upd_s3.bin`,
  `puffer_res.eifs` copied here (note actual puffer_res.eifs md5 is
  `6d0f7b7e6667d4d482e28e913d64e9c8`; update_srv still advertises
  10482d4c... and the client accepted it without downloading).
- `tconnd_srv.py` + `tconnd_reply.bin` (optional; local UDP 8700 handshake
  replay with nonce patch + keepalive echo).  Not contacted in the final
  bypass flow (no packets logged) but keep as fallback.
- On device the working stack is Termux home `/data/.../home/strinova`:
  dirsrv 11001 (lobby forward 11002) + dirsrv 11002, update_srv 8085,
  local_http_srv 8086, tconnd_srv 8700, roots spawned via `su`; no root is
  needed for app functionality beyond running Termux/server, no hosts/DNS/
  iptables changes.

## Known notes / follow-ups
- The APK is debug-signed, so it installs fresh (uninstall old app first).
- Patched libUE4 neuters the corrupted-resource fatal handler globally; fine
  for this private server build but don't reuse that lib for online.
- `tconnd_srv.py` hasn't been exercised by the final bypass flow; if future
  actions trigger UDP 8700, it should answer the handshake.
- APK rebuild ingredients kept in `strinova-emu/build/` (`new_obb/`,
  `msCompanyConfig`, `main.obb.new`, `work2/strinova-test-retpatch.apk`);
  original APK/content remain in `Game/`.


## Profile / career UI fix (0.1.1.11 mobile profile)
The profile page previously stopped on the `No Data Yet` splash because
`6801 career_info_res` only carried `player`, `top_seg`, `cur_seg` and
`role_module`.  lua-protobuf leaves absent repeated fields as nil (not empty
tables), so `PlayerMainProxy:OnCareerInfoRes` threw on the first
`ipairs(career_info.role_employs)` before `UpdateMainPanel` was sent; even
past that, `PlayerDataProxy:OnResCareerInfo`/`ChangeDataShown` failed on
`pairs(battle_infos)` and `seasonData[nil]` because no `rankinfo_sync_ntf`
was sent.  `dirsrv.py` now returns a complete career profile:
- `6051 rankinfo_sync_ntf` pushed after login with season 2, rank 11
  (Atom/DivisionB Id 11), stars/scores/ranks; this populates
  `CareerRankDataProxy:GetRankInfo().season`.
- `6801`: complete `career_image` — full `career_player` (sex/exp/level/
  flogin_time/birthday/city 110100/medals id0/inner_player_id), 14
  `battle_infos`, `rank`, `collect` (skin/weapon/role counts + 5 `skin_list`
  base skins), 20 `role_employs`, `freq_roles` + `freq_role_info_list`,
  `battle_fields` (7 ProfileShootingData defaults), `module_list` (5
  ProfileModuleData defaults), `setting_key_value`, rank/leisure/like
  scalars, `role_module` (Celestia 146).  Profile now shows NovaPilot,
  Lv.67 UID 4007305471, 23 likes, Atom V current/highest rank, Superstring 1,
  Favorite Agents Celestia/Michele/Audrey, Skin Collection 5 skins and
  102/102 Agents, 115/115 Weapons.
- `6802 -> 6803 career_get_head_icons_res` (unlocked avatar heads);
  `6808 -> 6809 his_career_info_res`: same battle/role data for historical
  season selection.
- `6842 -> 6843 career_get_battle_data_res`: season echoed from request,
  full battle_infos with `battle_infos` on field 4, cur_season_seg 11,
  last_play_game_mode 0.  Battle Stats page shows matches 157, win rate
  59%, MVP 11, kills 1059, K/D 1.82, radar score 28.50 (Marksmanship S /
  Stringify Gambit B / Combo Glory S).
- `7100 -> 7101 standings_list_res`: 4 fixture matches (ranked/challenge
  Demolition + Team Arena) with scores, K/D/A, role/map/time/rank deltas,
  plus mode_infos for filter menus.  MATCH HISTORY lists all 4.
- `7102 -> 7103 standings_info_res`: 4-player `standings_info` (self +
  Astra/Borealis/Cinder, both teams, roles 146/101/105/107, K/D/A, damage,
  plant/defuse, MVP/win, combat scores) plus one FINAL `round_settle_info`
  whose `players` are encoded on field 2 (not field 1).  Clicking a match
  opens the populated detail panel (VICTORY 7-5, Demolition-Area 88
  00:22:00, avatars and player rows).

Verified on device `3B659R00RHQ00000` offline: fresh process login ->
lobby -> profile full data -> Battle Stats populated -> Match History 4
rows -> match detail populated.  Host regression suite (`unlocks`, `naming`,
`tutorial`, `room`, `skin_apply`) all still pass.

## CUSTOM PERSONALIZATION (Avatar + Player Chip) working/persisted
`player_state.py` now stores a `profile` object in `player_state.json` so
customization survives relogin/restart: `icon`/`icon_frame` (HeadSculpture
Avatar), `avatar_id`/`border_id`/`medals` (Player Chip card), `skin_list`
(profile showcase), `module_list`, `battle_fields`, `role_module`,
`sex`, `privacy_type`.

`dirsrv.py`:
- `career_header_icon_ntf` (6840) correctly splits the 11 head icons
  (`3010001..3010011`) and 2 head frames (`3020001`, `3020005`) as owned;
  `6802 -> 6803` returns unlocked head icons.
- `6804 -> 6805 career_set_head_icon_res` parses `icon_id`/`icon_frame`,
  persists them and echoes `code=0, icon_id, icon_frame`.
- `6200` (emIcon/emIconFrame/emSex), `2052` player icon and `6801`
  career_player icon/icon_frame all read the persisted values.
- `6401 -> 6402 self_vcard_update_res` parses packed `resource_ids`
  `[avatar, frame]` and raw `medal_card_data` messages, persists
  `avatar_id`/`border_id`/`medals`; `6801` returns them so the profile card
  and lobby/relogin restore the selected skin, case frame and badge layout
  (axis/zoom/rotate/flip raw bytes preserved).
- `6828 -> 6829 career_change_skin_collect_res` persists the showcased
  `skin_list`; `6824/6825` module layout and `6826/6827` battle fields
  persist too; `6820/6821` role showcase, `6812/6813` privacy and
  `6818/6819` sex persist and echo the proper response fields.
- `6852 -> 6853 get_player_card_res` returns the saved `player_card_info`
  (avatar/frame/badges); `6806/6807` laud, `6814/6815` visitor like and
  `6816/6817` visitor list have proper payloads.

Verified on device `3B659R00RHQ00000` offline:
- CUSTOM PERSONALIZATION -> AVATAR: selected `Interaction - Reiichi` head
  (`3010006`) and ornate frame (`3020005`), saved via 6804/6805; grid
  re-sorted with green check on the selected items.
- PLAYER CHIP: selected `Harmonic Wanderer` card skin (`31001062`), frame
  (`32000003`) via SKINS/CASES, equipped `Singularity` badge (`33004035`)
  via MEDALS + APPLY and saved via 6401/6402; state persisted raw medal
  layout (`axis`/`zoom`/`scale`).
- Force-stop + relaunch + login: lobby HUD shows the custom Reiichi avatar
  and ornate frame; profile main page shows the Harmonic Wanderer card with
  its frame and Singularity badge. All 6 host tests pass, including new
  `test_customization_flow.py`.

## Rename card, skin Glide Effect, and Agents white box fixes

### Change Nickname (`5067 bag_mod_name_req` -> `5068`)
The warehouse "Use" card flow sends `bag_mod_name_req {item_uuid=10001,
new_nick="..."}`; previously it fell through to the generic `code=0` reply,
so the server never saved the name or refreshed the UI.  `dirsrv.py` now:
- parses `item_uuid`/`new_nick`, saves it with `player_state.set_nick()` and
  replies `5068 {code=0, rest_cd=0, ban_time=0, ban_reason=""}`;
- pushes `2060 player_sync_ntf`, repeated `6200 attribute_sync_ntf` (already
  via `push_player_identity`) and a fresh `6801 career_info_res`, so the HUD
  and profile update immediately instead of only after relogin.
Verified on device via Inventory -> Rename Card -> Use -> Change Name:
`NovaPilot` -> `NovaTest` -> `NovaPilot`; the lobby HUD updated both times
and the server saved each name.

### Skin Glide Effect (`2122 role_select_flutter_req` -> `2123`)
The skin upgrade panel's fly-effect button sends `2122 {skin_id, flutter_id}`
(0 unequips).  `RoleSkinUpgradeProxy:OnRoleSelectFlutterRes` only updates
`RoleProxy`'s server data when the response echoes `skin_id`/`flutter_id`;
the old generic reply had neither, so the effect never displayed as equipped
or applied in game.  `role_skin_info` also previously omitted explicit
`advanced_skin_id` (5) and `flutter_id` (6), so every sync had nil/incorrect
upgrade state.  `dirsrv.py` now:
- handles `2122 -> 2123 {code=0, skin_id, flutter_id}`, persisting
  `flutter_id` (including 0) in `player_state.role_skin_extra`;
- makes `2090 role_skin_select_req` persist the equipped role skin and
  `advanced_skin_id` (request field 3) in `equipped_skins`/`role_skin_extra`;
- emits explicit `advanced_skin_id` and `flutter_id` on every
  `role_skin_info` in `2084 role_skin_sync_ntf` (including 0), so globes
  restore on relogin/server restart;
- persists `6103`/`6117`/`6120` weapon advanced skin (`advanced_skin_id`,
  included as weapon field 7 in `5051` when nonzero).
Verified on device (Celestia skin 20146206 / variant 20146208 / Glide Effect
40146206): Glide Effect tab showed the effect equipped; Apply/Remove toggled
`2122` with 40146206/0, server echoed `2123`, state persisted, and after
force-stop + relaunch + dirsrv restart the effect still showed its orange
checkmark and REMOVE button.

### Agents "Switch Weapons" white box
Root cause was the dense Lua array layout of
`role_prepare_data.weapons`.  The client's
`EquipRoomUpdateWeaponEquipSoltCmd` iterates with `pairs(weapons)` and
compares the **array index** to `EWeaponSlotTypes` (`Primary=1`,
`Secondary=2`, `Fist=3`, `Grenade_1=4`, `Grenade_2=5`).  `dirsrv.py` sent
only four slots (`DefaultWeapon1/2/4/5`, numbered 1..4), which shifted the
grenades to indices 3/4, ignored index 3, and left the `Grenade_2` widget
untouched (its unset `Img_Grenade` rendered as a huge white rectangle).
`gen_unlocks.py` now includes `DefaultWeapon3` (`15101001`, fist) and
`dirsrv.py` sends all five `weapon_slot`s in order 1..5 for
`role_prepare_sync_ntf`/`equip_weapon_res`/`role_prepare_ntf`.  Verified on
device: both grenades render (treatment `1`, standard `2`) with no white
box, including after force-stop/relogin and dirsrv restart.  Also fixes
`GetEquipWeaponIDByWeaponSlotType` for secondary/grenade IDs.

### Persistence / tests
`player_state.json` gains top-level `equipped_skins`, `equipped_weapons`,
`weapon_advanced_skin` and `role_skin_extra` alongside the existing `nick`
and `profile` (device values preserved during migration from the running
server instance).  New `tools/test_rename_glide_flow.py` covers rename,
2090/2122 persistence, explicit 2084 fields, dense 5-slot 6101/6104, and
advanced weapon field 7; `test_skin_apply.py` now expects five slots
(1..5).  All 7 host tests pass: `unlocks`, `naming`, `tutorial`, `room`,
`skin_apply`, `customization`, `rename_glide`.

## First-enter / oath settings, quick chat / spray / emote, PC prompt one-time

### First-enter apartment / oath suppression (`8003` / `8002`)
`salon_setting_role_req` (8003) now parses the repeated
`salon_role_setting {key, value}` entries and merges them into persisted
`salon_settings[role_id]` in `player_state.json` (`player.merge_salon_settings`).
`salon_roles_ntf` (8002) emits the persisted settings as repeated field 8
inside the role entry; the old code sent a hard-coded wrong first-enter key
(`20146001`) and omitted the real `20146201` (`ApartmentRoleSkin`), so the
client replayed its first-enter sequence on every join.

- Fresh accounts have **no** `salon_settings`, so the first join still plays
  the first-time/oath sequences once; the client then POSTs the updated keys
  via 8003 (e.g. `20146201=999` `FirstGoApartmentFlag`, `1=10` `RoleLikeLv`,
  `5=10` `RoleLikeLvAnim`, `2` `RoleTime` refreshed each lobby init).
- Later logins replay those keys in 8002, making
  `FirstEnterCharacterRoomCond` return 0 and `KaNavigationProxy:GetIsFirstEnterRoom`
  false, so no 8003 FirstGo update or oath cutscene replays.
- Device state migrated with `salon_settings: {"146": {"1":10,"5":10,"20146201":999}}`;
  subsequent 8003 updates also added `"2"` (`RoleTime`).  Verified on device:
  no oath/bed cutscene replay; full lobby loads after relogin and dirsrv restart.

### Quick chat / spray / emote persistence (6101/6102 + handlers)
`role_prepare_data_body(rid)` is now one complete builder used by both
`6101 role_prepare_sync_ntf` and `6102 role_prepare_ntf`, with weapons (5
slots), decals (3 slots), communications (6 slots), personalities/roulette
(8 slots), mb_communications (4 quick-chat modes) and bighead_id all read
from persisted/derived state, so later 6102 pushes cannot wipe selections.
`gen_unlocks.py`/`unlocks_data.py` supply `ROLE_APARTMENT_SKINS`,
`QUICK_VOICE_MODES` (modes 1..4), `DEFAULT_DECALS` and `DEFAULT_EMOTES`.

- `2107 -> 2108`: persists `role_mb_communications[mode]`, echoes role/mode/list;
  `2150 -> 2151`: copies a mode list to all roles.
- `2103 -> 2104`: persists roulette slot (`id`, derived `personality_type`:
  1 emote 60000001..60999999, 2 action 21101001..21999999, 3 decal
  30000001..30999999), echoes the full 8-slot list/index/id;
  `2105 -> 2106`: swaps two slots; `2152 -> 2153`: bulk sets/clears all
  8 slots.
- `6105 -> 6106`: persists decal slot; `6140 -> 6141` copies personalities
  to all roles; `6142 -> 6143` copies decals; `2101 -> 2102` persists the
  voice/communication slot.
- New host test `tools/test_prepare_state_flow.py` covers 6101 sections,
  fresh 8002 has no settings (plays once), 8003 save/replay, and all of the
  above handlers; device UI verification:
  - Quick Chat mode 1 edited (removed `80000019` Attack Bravo) -> 2107/2108,
    persisted, and after force-stop/relogin the edited 11-item list was
    restored from 6101/6102.
  - Spray `30002039` and emote `60000097` assigned through roulette
    (`2103/2104`, then bulk `2152/2153`) and both slots persisted and
    rendered on the roulette after force-stop/relogin.

### "Have you played Strinova on PC?" prompt shows once
New offline Lua override
`tools/offline_lua/WhetherPlayPageMobile.lua` (Lua 5.4.7 bytecode, XOR with
`decrypt_lua.KEY`) replaces the page that native login opens on every launch.
It checks marker files
`/data/data/com.idreamsky.strinova/files/.has_played_pc` and
`/sdcard/Android/data/com.idreamsky.strinova/files/.has_played_pc`:

- If absent, the page is unchanged; the user answers once and
  `OnClickConfirm` writes both marker files (`1\n`), logs the analytics event
  and calls `LoginSubSystem:StartGuideStep()`.
- If present, `OnOpen` collapses the page, polls `guideDataReady()` (requires
  the 6101 prepare map, current role, and the 8002 `roles_settings[role]`)
  and then calls the same `OnClickConfirm()`. Calling it before 6101/8002
  arrived left the apartment without role data; waiting for those pushes and
  then confirming reaches the normal lobby and sends `2463`
  `guide_force_add_req` as expected.

The override is baked into `pakchunk1-Android_ASTC.pak` inside the updated
offline APK (rebuilt with repak V9/Zlib, original `.sig` kept). On device the
temporary `PufferResUpdate/pakchunk1020` merged pak was restored to the
original official file (465221 bytes, md5
`fda3e75cbd2eb2dea632c33dda9d3ad0`); the shim now comes from the APK.

Verified on device `3B659R00RHQ00000` with the new APK and restored official
pakchunk1020:
1. Delete both markers -> launch -> PC question appears (screenshot);
   CONFIRM at `(1388,1113)` writes both markers with `1\n`.
2. Force-stop -> relaunch -> prompt is skipped automatically, 2463 is sent,
   and the normal lobby with full HUD loads (and remains usable for
   CUSTOMIZE quick chat/spray/emote tests).
3. Earlier stuck variants (collapsed HUD over empty room, or immediate
   `OnClickConfirm` before role data / during login sync) are avoided.

### Tests & artifact
All 8 host tests pass: `unlocks`, `naming`, `tutorial`, `room`,
`skin_apply`, `customization`, `rename_glide`, `prepare_state`.
`tools/test_prepare_state_flow.py` is the new regression test for the
prepare-state, salon-settings and quick-chat/spray/emote persistence flow.

Updated offline APK artifact (replaces the earlier `2026-12-29` build):
- `strinova-emu/out/strinova-0.1.1.11-offline-patched.apk`
  (size `1,122,875,363`, md5 `b7b7b0e85c19335e51e563c990a12b05`,
  updated `.idsig`; debug-key signed v1+v2+v3; package unchanged
  `com.idreamsky.strinova`, version `0.1.1.11`, versionCode 41).
- Build tree aligned: `build/new_obb/PM/Content/Paks/pakchunk1-Android_ASTC.pak`
  md5 `53664ff06eddc52bbaedcfbc28d48d72`, `build/main.obb.new` md5
  `d1c1f4f825dbe72672b309cdf63453b6` (same OBB as in the out APK).
- Device currently runs the equivalent APK (installed from the same signed
  `strinova-v2.apk`) with live `player_state.json` md5
  `1e6f660709abd4574ca2e074e24b2482` (also copied to
  `/data/local/tmp/player_state.json`); `Game/` remains pristine.

# ---- lobby clock (device time) + Reconstruction lottery ----

## Lobby clock synced to device time
`ApartmentScreen.lua` / `ApartmentScreenTime.lua` render
`os.date("%H:%M", UE4.UPMLuaBridgeBlueprintLibrary.GetServerTime())`.  Native
`GetServerTime()` is updated from `heartbeat_res` (1002), which the server
previously returned empty, leaving the clock stuck at `08:00`.

`dirsrv.py` now replies to every `heartbeat_req` (1001) with
`heartbeat_res {code=0, serial=<echo>, time=int(time.time())}`.  Since the
server runs on the device, `time.time()` is device epoch time; the client
converts it with `os.date` in the device local timezone.  Heartbeats occur
every 5 s, so clock and all time-gated features follow device time changes.
Device verification: lobby clock showed `17:32` while device time was
`17:32:58` (+07), and `17:35` in the next session.  This also makes
`LotteryProxy:IsLotteryValid`/`GetEnableList` use the real current time.

## Consciousness Reconstruction (lottery) working offline
The lobby RECONSTRUCTION button opens `LotteryMainPage` (`Button_HermesActivity`
-> `OnClickHermesActivity`), which previously showed `Drawing is not currently
available!` because no lottery config/info was sent and the baked `Lottery.json`
dates had expired.

Server/client data:
- `gen_unlocks.py` now emits `LOTTERY_CLIENT_CFG` (4 rows from `Lottery.json`),
  `LOTTERY_ACTIVE_IDS` (latest row per type: `1002` Newbie/type 4 and `2002`
  RedMix/type 3), and `LOTTERY_DROPS` (quality -> [(item_id, amount)] for
  drop groups `20001` and `21001` from `LotteryDrop.json`).
- `player_state.json` gains top-level `lottery`:
  `{tickets, selected_up, pools: {id: {count, bonuses, choose, history,
  since_rare, since_legendary}}}`. `tickets` starts at 10000; `40001`
  (`ItemType_LOTTERY=401`, the Reconstruction ticket) uses this persisted
  balance in `5051 bag_all_items_sync_ntf` instead of the generic 10000.

New `dirsrv.py` pushes/handlers:
- Login pushes `11910 lottery_config_ntf` (active windows: start = now-30d,
  finish = now+30d, normal_drop 20001/21001, item 40001) and then
  `11907 lottery_info_ntf` after 5051, so the warehouse ticket count is loaded
  first.  Config is re-sent each login, so stale baked dates never expire.
- `11901 -> 11902` get_lottery_info_res; `11903 -> 11904` do_lottery_req/res
  with `obtain_list`, cumulative `bonuses`, echo `req {id,count}`, and new
  pool `count`; then pushes `5052 bag_part_items_sync_ntf` with the updated
  item-40001 balance (client `LotteryProxy:UpdateTicketCount` refreshes UI).
- `11905 -> 11906` probabilities (weights 2:6900, 3:2500, 4:500, 5:100 =
  69%/25%/5%/1%); `11908 -> 11909` history (newest first, up to 500 per pool,
  rows use `id=lottery_id`, `item_id`, `his_time`; pagination echoes
  start/end); `11911 -> 11912` select-up; `11913 -> 11914` up-pool list;
  `11915 -> 11916` choose-direction (`choose` persisted per pool).
- Banner guarantees implemented in `lottery_do_draw`: every 10 consecutive
  pulls without quality >= 3 (Rare+) forces a Rare+; by the 80th pull without
  a quality-5 Legendary, the draw is forced to Legendary (per-pool persisted
  counters).  Draws deduct 1 ticket each (10 per 10-pull) and results/history/
  counters survive relogin and dirsrv restart.
- Device UI verified: Reconstruction opens with two tabs — `Superstring Jump`
  (RedMix 2002) and `Beginner New Frontier` (Newbie 1002, 10-pull only),
  ticket balance 10,000, 29d 23h countdown. 10-pull returned 10 items
  (including two orange/Epic skins), ticket 10000->9990, reveal/transition,
  high-quality display, OBTAINED result grid, and item preview; single pull
  works (9989), tab switching works, and after relaunch ticket 9979 + pool
  2002 count 21/bonuses `{2:14,3:5,4:2}` were restored.

## Tests & deployment
New `tools/test_lottery_clock_flow.py` covers heartbeat time, login config/info
pushes, proto queries, choose/select persistence, 10-pull + ticket decrease,
history, Newbie pool, invalid pool rejection, bag balance, relogin restore,
and 80-pull Legendary pity.  All 9 host tests pass: `unlocks`, `naming`,
`tutorial`, `room`, `skin_apply`, `customization`, `rename_glide`,
`prepare_state`, `lottery_clock`.

Device `/data/data/com.termux/files/home/strinova/` synced to host:
`dirsrv.py` md5 `a62a5da6710485daa63a6e8589e242d5`,
`player_state.py` md5 `ae36146a20e573d9eb13fbfec34ea3c7`,
`unlocks_data.py` md5 `420420c0ca852d6eebd3286c1a7e0805`; live
`work/tmp/player_state.json` md5 `87d8fcede95fdb195b4beefd1306193f`
(copied to `/data/local/tmp/player_state.json`).  APK unchanged
(`b7b7b0e85c19335e51e563c990a12b05`); both fixes are server-side only.

# ---- persistence, inbox/store/events/season/inventory/rankings/badge, chat repair ----

## New server-side features (all persisted in `work/tmp/player_state.json`)
- Birthday/settings: client setting `495` (`EnterRecordBirthDay`), `2062`
  pushes `InitFlag=1` plus saved settings, player birthday stored as
  `birthday` (month*100+day) via `12883/12884`; `2302/2304` keys persist in
  `player_settings` (`2305` returns the 15-element array, `player_msg` carries
  field 24). Confirmed on device: birthday `01/01` persisted (`birthday=101`,
  keys `495/999999`) and prompt did not reappear after relaunch.
- KaPhone inbox: 14 seeded `Oath Letter from <Agent>` mails (`900001..900014`)
  with `3 x100` attachments; read/take/delete (`11205..11210`) persist.
  Confirmed on device: all 14 letters with attachment icons, read + CLAIM
  (`mail_state=1`, `attach_state=1`), Delete button shown.
- Hermes store: goods `20001..20004`, page 1 hot-list `20004` rename pack
  (`120/200`, -40%), pages 2-4 bundles `20001..20003`, purchases tracked in
  `store.bought` with limit checks. Verified on device: goods detail, BUY,
  Purchased state, `store.bought['20004']=1`.
- Events / Season / battle pass: unified `tasks` state (`main`, `seven`,
  `day`, `week`, `loop`, `proficiency`, `seven_stages`), task claim (`7801 ->
  7802`, `7406` updates, proficiency exp `+50`, `3102` sync) and activity
  preview push (`12005`). Verified on device: 7-DAY TRAINING page, 10 daily +
  6 weekly season quests, claim progressing tasks (`7807 -> 7808`, `7801 ->
  7802 + 7406`), season Lv.110.
- Rankings: deterministic 100-row honor ranks (`RANK_TOTAL=100`, self at 35),
  types 1-8 + friend/search/city endpoints. Verified on device: 20 visible
  rows, pinned self row `35 NovaPilot 184 185`.
- Badge / role proficiency: 14 role cards, Celestia starts exp 300 / Lv.5;
  task claim grants +50 exp and pushes updated `7406`/`3102`. Verified on
  device (`300 -> 350`, task greyed CLAIMED, Total Levels 18).
- Inventory / item use / claims: persistent inventory + currency state.
  `player_state` stores sparse bag overrides under `bag.counts` (items keep
  default count `10000`; ticket `40001` mirrors `lottery.tickets`) and currency
  balances under `currency` keyed by attr id (defaults 5/9/12/13/164 =
  `PLAYER_CURRENCY`, 10 = `SEASON_EXPLORE[SEASON_LEVEL]`, item 7/9 extras).
  Claim sources (mail `11209`, store buy `11503`, task `7801`, seven-day
  stage `7809`, battle-pass `7403`/`7421`/`7423`) grant real items/currency
  via `grant_items()`, push `5052 bag_part_items_sync_ntf` (obtain_list field
  5 for reward popups when applicable) and `6200 attribute_sync_ntf`.
  `5053` item use consumes count persistly and applies effects: EXP cards
  (10203 = +5000 EXP each), Dimension Gift Box 22001 = random loot, optional
  gift boxes 5071 consume and grant selection, return gifts 5076 consume,
  generic items consume. `5055` sell decrements count and credits Bablo
  Crystals (503/5066 `currency_type=3`, attr 5 / `emCrystal`) instead of
  Dream Tokens; rename card 10001 is consumed on `5067`. Warehouse shows all
  owned items. Store goods (`11518` cfg / `11503` buy) are also priced in
  Bablo (currency type 3, attr 5) rather than Dream Tokens (type 2/attr 9).
  Verified on device: opened Dimension Gift Box (`5053` -> 5054 code 0,
  5052 count 9999 + obtain `(3,25)`, 6200 currency attr 5 `69420 -> 69445`,
  persisted after force-stop/relaunch); mail 11209 claim granted +100 attr 5
  and pushed 5052/6200 plus reward popup; task 7801 claim granted +100 attr 9
  and pushed 7406/5052/6200; state restored to live profile after tests.

## Level display / store currency / Play menu fixed
- Level display: `career_player_body` (`6801 career_info_res`) previously sent
  fixed `PLAYER_EXP=440000` / `PLAYER_LEVEL=67`, while the lobby avatar reads
  `6200 attribute_sync_ntf` (`emEXP`/`emLevel` derived from persisted
  `player_stats.exp`). Profile now uses the same dynamic
  `player_exp_value()`/`player_level_value()`; login `player_msg`,
  `2060 player_sync_ntf`, `player_card_info`, chat player/self messages,
  team member level and self rank row were switched to dynamic level too.
  Verified on device with live exp 550000: lobby showed level 78 and profile
  page showed `Lv.78`/card `78` (no longer 67) after an explicit `6800` fetch.
- Store / selling currency: `STORE_GOODS` now uses currency type 3 (Bablo
  Crystals -> `emCrystal` attr 5) for `11518` price display and `11503`
  deduction; `5055 bag_item_sell_res` credits attr 5 and returns
  `currency_type=3` (Bablo) so reward popup shows Bablo, not Dream Tokens
  (type 2 / attr 9). Host tests assert the store price currency, attr 5
  deduction, and sell credit.
- Play menu: login now pushes `4051 map_sync_ntf` with complete tables
  generated from `MapCfg.json`, `PlayModeControl.json`, `RoomModeControl.json`
  and `Mobile/RoomModeSet.json` (`MAP_IDS`/`MAP_CFG`/`PLAY_MODES`/`ROOM_MODES`/
  `ROOM_MODE_SETS` in unlocks_data), plus `2315 player_match_mode_ntf` with
  default selected modes (102 [1,2,9,16], 103 [5,31,32], 101 [3]). Added
  handlers: `2313 -> 2314 set_player_match_mode_res`, `2450 -> 2451
  guide_picture_list_res`, `2452 -> 2453`, `2454 -> 2455`; `4001
  team_create_req` now decodes `comb_mode` (room type in bits 56+, selected
  room modes in low bits) choosing a real primary mode/map instead of falling
  back to mode 3, so combined match rooms open the correct room page.
  Verified on device: Play page Ranked showed `Selected Modes: 3` and enabled
  orange START (previously 0/grey); Challenge tab showed Escort/Demolition/
  Team Arena/Free-for-All cards (Selected:4, GO enabled); Custom tab showed
  maps + Create Room; GO on Challenge sent `4001`/decoded `comb_mode=...`,
  server replied `4002 mode=1 map=112`, `4051`, `4017` and the room page
  opened with `Selected Mode: 4` / `Ready Up`. Tabs and guide-picture request
  (`2450`) no longer break.

## Offline fake queue + local playable matches
- Fake queue protocol in `dirsrv.py`:
  * `4001` combined match rooms keep the decoded primary mode/map; `4092
    team_call_ready_req` now replies `4093 team_call_ready_ntf` plus self
    `4021` ready ntf so the room's "Ready Up" button becomes "Start Matching".
  * `3001 match_join_req` enters an offline queue: replies `3002
    match_join_res` + `3007 match_join_ntf` (ticket, expect=`3` s), then a
    worker thread waits `DIRSRV_FAKE_QUEUE_SECONDS` (default 3) and pushes
    `3005 match_complete_ntf` with the current mode/map, 10 fake players (self
    + 4 ally bots + 5 enemy bots) and `ready_left_time=15`. `3003
    match_quit_req` cancels the worker and replies `3004` + `3008`.
  * `3010 ready_confirm_req` replies `3011` + `3012` self ntf, then after
    `DIRSRV_FAKE_QUEUE_ENTER_DELAY` (0.8 s) pushes `3006 enter_battle_ntf`
    with `ip="offline"` and the selected map id.
  * `2482 guide_battle_list_ntf` and `2480 -> 2481` now include
    `[1,2,3,4,6]` (6=PushCardGuidance finished), so
    `RankRoomMobileMediator:OnClickButtonStart` opens matchmaking instead of
    forcing the PushCar guidance tutorial.
- Client Lua override `tools/offline_lua/RoomCommonMobileProxy.lua` (compiled
  Lua 5.4.7 `luac -s`, XOR with `decrypt_lua.KEY`, baked into pakchunk1): in
  `OnNtfStartGame`, when `ip=="offline"` it closes the room/prepare pages,
  sets `dsRoomInfo`/room status InGame, resolves `MapCfg.Scene` for
  `data.map_id`, and calls `UGameplayStatics.OpenLevel(LuaGetWorld(), scene,
  true, "")` locally instead of `TransferGlobalPlayingState_Pvp`/DS. Other
  code paths (real `BATTLE_HOST`, non-sentinel) are unchanged.
- Verified on device `3B659R00RHQ00000` end-to-end:
  Play -> Challenge -> GO -> Ready Up ("START MATCHING") -> fake search
  (00:00 / Estimated 00:01) -> match found "ENTERING" screen with 5 player
  cards -> 3010 auto confirm -> 3006 offline -> local map loaded (map 112
  "No.2 Depot / Team Arena") -> role select -> SELECT -> playable match HUD
  (0 ms, 59 FPS, match timer running; tapping fire reduced ammo 30 -> 28).
  Direct local `OpenLevel` of map 201 (`Envi_Umeda` Demolition) was also
  verified playable (role select -> SELECT -> round timer/objective gameplay).
- Host `tools/test_room_flow.py` now covers 4001 comb_mode decode (mode 5 /
  map 201), 4092 ready, 3001 -> 3007 -> 3005 fake match (10 players) and
  3010 -> 3006 offline; all 10 host tests pass. `test_features_flow.py` was
  also updated to check 2481/2482 and its subprocess stdout is redirected to
  DEVNULL (the 8 KB pipe previously blocked server logs on long runs).

## World / Area chat fixed
Root causes found with Frida + Lua bytecode inspection:
1. The active command is `Business/Chat/Commands/GetGroupChatListCmd` (not the
   ChatNew copy); on Mobile it merges `WorldChatProxy.worldChatInfo` (world,
   region, language) into the group list. `ChatChannelPageMobileMediator:
   HandleNotification` iterated it and crashed at `ActivateChatChannel`'s
   `GetRegionNameByID(subtype) .. "-"` because `ConfigMgr:GetRegionChannelName`
   (`CyRegionChannelNameTableRow`) is missing in this content set and
   `PM_I18N=true`, leaving `RegionIdCfg` empty; the crash aborted before
   `CreateChatHistory()`, so `historyMsgMap` stayed `{}` and every message was
   dropped in `CacheNewMsgToHistoryMsg`.
2. World/Area/Language were pre-activated without polling or with stale
   history, and self echoes could be repeated by the next poll.

Fixes:
- Server `dirsrv.py`: default `11350` channels (world `10000101`, region
  `70000601`, language `91000201`, plus 5 world / 6 region / 9 language
  channels); seed history for world/region/English language (migration adds
  `91000201` seed to older saves); only seed the World group in early `11304`;
  removed the `11350` re-push on `11353`; advance the per-connection poll
  cursor on `11355` send so the self echo from `11357` is not delivered again
  by the next `11359` poll.
- Lua overrides in `tools/offline_lua/` compiled (Lua 5.4.7) and baked into
  `pakchunk1`:
  * `WorldChatProxy.lua`: fallback region names (`6 = North America`, 1-5
    East Asia/Southeast Asia/Europe/South America/Oceania) and safe
    language-name/GetBattleArea lookups; own messages from history polls are
    kept so persisted sends survive relogin (preview still ignores own).
  * `ChatChannelPageMobileMediator.lua`: `EnsureChatHistory()` lazy-inits the
    per-channel/message-tab history maps in `CacheNewMsgToHistoryMsg`,
    `OnSelectionMsgTab`, `LoadPublicChannelHistoryMsg`, `CreateChatGroup` and a
    timer after registration; GetGroupChatList handler calls
    `CreateChatHistory()` + `SetChannelMsgUpdateSpeed()` so Region/Language
    poll immediately; region/language name fallbacks; language mapping fixed
    (`en=2`, `zh-Hans=1`, `ja=3`, `ko=4`, ...).
- Verified on device `3B659R00RHQ00000`: after login all three channels poll
  (`11359` world/region/language) and load seeded history; World tab shows
  Astra/Borealis messages, Area tab shows `North America-1` with Vesper
  message; switching tabs works; typing in the input box (`input tap` at
  `(1000,1150)`, keyboard IME, Enter) sent `HiUI` in Area (`11355` channel
  `70000601`, `11356/11357` echo, message rendered right-aligned) and
  `HiWorld` in World (`10000101`); after force-stop/relaunch own persisted
  messages still render; no duplicates on subsequent polls. Test messages were
  cleaned from the live state, leaving seeded history only.

## Build artifacts & tests
- Updated offline APK adds fake-queue local match entry:
  `strinova-emu/out/strinova-0.1.1.11-offline-patched.apk`
  md5 `1a0b2e1c6f521831f79d4735f3159460` (size 1,122,863,075, debug-signed
  v1+v2+v3, same package/version), `.idsig` md5
  `e19ab39d23cb5caa2fcec35c53015c03`; installed on device (base.apk md5 same).
- Build tree aligned: `build/new_obb/PM/Content/Paks/pakchunk1-Android_ASTC.pak`
  md5 `b7c4a425a700c8c75377b87f102053ac`, `build/main.obb.new` md5
  `e5c062de8ed9a8f08e4b4a17b5e384b6` (1,023,464,582 B).
- Server device files match host: `dirsrv.py` md5
  `fa43743765df908027b8d8fecddea3d3`, `player_state.py` md5
  `0c9ee384f68a52a4d6f70713deeb0393`, `unlocks_data.py` md5
  `de3a966e10ea241281d5ad6ba0f29fc9`; live `player_state.json` md5
  `c90c4bdb4925bf830edec2d2e8a7fbd5` synced to
  `/data/local/tmp/player_state.json` after fake-queue verification
  (preserves live `player_stats.exp=550000` / level 78, `bag.counts`
  `10203: 9979`, `10204: 9999`, `22001: 9978`, currencies `5: 69585`,
  `9: 70020`, store/tasks/rank/badge/lottery/birthday state).
- All 10 host tests pass: `unlocks`, `naming`, `tutorial`, `room`, `skin_apply`,
  `customization`, `rename_glide`, `prepare_state`, `lottery_clock`, `features`.
  `Game/` remains pristine.
