# Project history

This is a condensed timeline. The raw chronological engineering log is
[`strinova-emu/NOTES.md`](../strinova-emu/NOTES.md) (2,157 lines; includes
superseded hypotheses and failed experiments) and the early reverse
engineering summary is [`re/REPORT.md`](../re/REPORT.md). Both are historical
snapshots and are **not** rewritten to reflect later fixes; where they
conflict with this README/docs, the newer docs describe the working final
state.

## Phase 1 — Reverse engineering and online-assist server (October–November 2026)

- Built/extracted the Android/UE4 toolkit workflow: APK decompilation, Lua
  decompilation, UE4 pak unpacking, DataTable extraction, protobuf schema
  reconstruction (`re/proto`, 1,186 bound commands, 0 mismatches).
- Discovered the dir/lobby protocol and implemented `dirsrv.py` for the
  0.1.1.11 client (`2001/2002` token, `2051/2052` login, syncs).
- Early work used the real online infrastructure for some services (MSDK,
  Tconnd, updates) and temporary version-spoof experiments (0.1.2.50/51)
  documented in NOTES. Those approaches are **not** part of the final build.
- Added server features verified on device: everything owned (roles, skins,
  weapons, voices, collectibles), inventory/items, store, battle pass/season
  Lv.110, medals/season badges, OATH/apartment level 10, custom rooms,
  training range, 3D models/HUD loadouts, naming/tutorial persistence, PC
  prompt handling, backup/cleanup.

## Phase 2 — Pristine 0.1.1.11 + 0.1.1.17 and the full offline APK (December 28–29, 2026)

- Re-analysed the pristine `Game/` APK (`0.1.1.11`) and matching `0.1.1.17`
  resource content, rejecting version spoofing.
- Built the fully offline patched APK:
  - `libUE4.so` resource-signature fatal callback neutered;
  - `libgcloud.so` network state forced online + DNS results forced to
    `127.0.0.1`;
  - MSDK HTTP config and `DefaultGame.ini` pointed at loopback;
  - `pakchunk1` Lua overrides for dev login, one-time PC prompt, chat fixes,
    and later offline match entry;
  - OBB rebuilt and APK debug-signed.
- Verified with a fresh install in airplane mode, no hosts/iptables tricks:
  title offline → naming → lobby → relogin with persistence, all host tests
  passing.

## Phase 3 — Persistence, UI and feature completion (December 29, 2026)

- Career/profile full data (`6801`, battle stats, match history/detail),
  level derived from exp (Lv.78 in profile), customization persistence
  (avatar/frame/player chip/medals), rename card, Glide Effect, weapon slot
  5-slot fix (no white box), quick chat/spray/emote/decals, salon first-enter/
  OATH persistence, PC prompt once, lobby clock via heartbeat time,
  Reconstruction lottery (config/info/draw/history/pity), birthday/settings,
  inbox oath letters with claims, Hermes store in Bablo, events/tasks/season
  claims, rankings, badge/proficiency, inventory use/sell/gifts.
- Play menu restored (`4051` map tables, `2315` modes, guide list fix so
  Start enters matchmaking), combined room decode, room Ready Up state.

## Phase 4 — Offline fake queue and playable local match (December 29, 2026)

- Implemented fake matchmaking in `dirsrv.py`:
  `3001 → 3002/3007 → 3005` 10-player bot lobby → `3010 → 3011/3012` →
  `3006 enter_battle_ntf` with `ip="offline"`; `3003` cancel.
- Added `RoomCommonMobileProxy.lua` override to resolve `MapCfg.Scene` and
  call `UGameplayStatics.OpenLevel` locally.
- Fixed guide battle list (`2481`/`2482` = `[1,2,3,4,6]`) and guide/chat Lua
  issues; verified fake queue and playable match end-to-end on device
  (`No.2 Depot / Team Arena` and direct `Envi_Umeda` map 201).
- Final artifacts and live state preserved; all 10 host tests pass.

## Phase 5 — Documentation and repository preparation (December 29, 2026)

- Added this `docs/` documentation set, root README with AI disclosure,
  `.gitignore` separating source/docs from game files and build outputs,
  and publishing/legal/reference docs.

See [`TESTING.md`](TESTING.md) for the verification record and
[`FEATURES.md`](FEATURES.md) for the complete feature list.
