# Testing and verification

## Host regression tests

The core suite is ten Python scripts in `strinova-emu/tools/`. They start
private `dirsrv.py` processes on free localhost ports with temporary
`PLAYER_STATE`/`TUTORIAL_STATE` files, speak the real binary wire protocol
over TCP sockets, and assert on replies/pushes and persisted state. All ten
passed repeatedly at the end of the session.

Run from the repository root:

```bash
for t in test_unlocks_flow test_naming_flow test_tutorial_flow \
         test_room_flow test_skin_apply test_customization_flow \
         test_rename_glide_flow test_prepare_state_flow \
         test_lottery_clock_flow test_features_flow; do
  echo "=== $t"
  python3 "strinova-emu/tools/$t.py" || break
done
```

Requirements: Python 3 (tested with 3.14) and the files in
`strinova-emu/tools/` plus `re/proto/catalog.json` and `usage.json` (tracked).
No device, no pip packages.

### Coverage summary

| Test | What it checks |
| --- | --- |
| `test_unlocks_flow.py` | All roles (≥14), role skins (>100), voices (>7000), weapons, equips/items collectibles are emitted in the right sync notifications; default role 146; OATH/Apartment sync fields. |
| `test_naming_flow.py` | Fresh `2063` create and `2406` rename flows, immediate `2060`/`6200` pushes, saved nick in later `2052 login_res`, `6200` carries level 67 + 69420 on a fresh profile. |
| `test_tutorial_flow.py` | `4046` gate behavior, confirmation file releases `4047`, tutorial completion persists, `2401` later reports steps `CREATE=8/BOMB=1/END=1`, login pushes `2403` when complete. |
| `test_room_flow.py` | `4001` custom/training room creation (`4002/4051/4017`), `4043` training entry, combined `comb_mode` decode (mode 5 / map 201), `4092` ready (`4093/4021`), fake queue `3001 → 3002/3007 → 3005` with 10 players (self + 9 bots, camps 1/2), `3010 → 3011/3012 → 3006` with `ip="offline"` and map 201. |
| `test_skin_apply.py` | `2090/2091` echoes role/skin; `6104` echoes weapon + full 5-slot dense loadout; `6101` rebuilds the applied loadout. |
| `test_customization_flow.py` | `6804` icon/frame persistence; `6401` avatar/frame/medals; `6801` returns saved values; showcase/layout/privacy/sex/role settings persist; header icons/skins notifications include all customization items. |
| `test_rename_glide_flow.py` | `5067→5068` rename and immediate identity pushes; `2090` skin/advanced persistence; `2122→2123` decay/unequip persistence; dense 5-slot `6104`/`6101`; explicit `advanced_skin_id`/`flutter_id` fields in `2084`; weapon advanced skin in `5051`. |
| `test_prepare_state_flow.py` | `6101` weapons/decals/communications/personalities/quick-chat sections; fresh `8002` has no first-enter settings; `8003` save + `8002` replay; quick chat `2107/2108`; roulette `2103/2104`, swap `2105/2106`, bulk `2152/2153`; decal/copy handlers; voice slot `2101`; relogin restore via `6101/6102/8002`. |
| `test_lottery_clock_flow.py` | Heartbeat returns device epoch time; login pushes active lottery config + info; up-list/probabilities; choose/select persistence; 10-pull (items, bonuses, count, −10 tickets); history pagination/content; newbie pool single pull + invalid pool rejection; bag sync reflects tickets; relogin restore; 80-pull Legendary pity + ticket persistence. |
| `test_features_flow.py` | Combined flow: login pushes (2062/11350/11211/11528/12005/7406/11910/11907/4051/2315/2482), Play menu maps/modes + 2480/2481 guide battle `[1,2,3,4,6]`, settings/birthday, world+area chat send/poll/no duplicate, inbox read/take/delete with grants, store config/limits/buy with Bablo, events/tasks/season claims, rankings, badge/proficiency, inventory use/sell/gift boxes, and persistence across reconnect/restart. |

Additional non-core scripts:

- `test_update_srv.py` — experimental standalone GCloud update server
  (superseded by `update_srv.py`).
- `test_http_srv.py` — tiny static HTTP test helper; not part of the suite.

## Device verification

Device: OnePlus PKG110, Android 17, arm64-v8a (adb serial
`3B659R00RHQ00000`), rooted (KernelSU `su`). Screen `2780x1264` landscape.

### Final offline APK verification (2026-12-29)

The final verification of the full offline path was done with:

- patched APK `strinova-0.1.1.11-offline-patched.apk` (MD5
  `1a0b2e1c6f521831f79d4735f3159460`) installed (base.apk MD5 matched);
- original 0.1.1.17 resource content (77 Puffer paks) on the device;
- **airplane mode** (only `lo` up), `/system/etc/hosts` reduced to localhost
  entries, all `STRINOVA` iptables chains flushed, no `dns_proxy`, no Frida;
- local servers on loopback: `dirsrv` 11001+11002, `update_srv` 8085,
  `local_http_srv` 8086 (`tconnd_srv` 8700 never contacted).

Observed:

1. Launch offline → title `App v0.1.1.11 Res v0.1.1.17`.
2. Fresh server state → tap **Log In** → PC question → **naming page** →
   nickname saved (`NovaPilot`) → apartment lobby with default role Celestia
   and correct HUD.
3. Force-stop + relaunch → Log In → straight to lobby (no tutorial/naming
   replay; PC prompt auto-skipped via markers); state persisted in Termux JSON.
4. All 10 host tests pass.

### Final fake queue / local match verification (2026-12-29)

Device flow with the queuefix build (server log timestamps on-device):

```
21:19:17  msg id=4001(NID_TEAM_CREATE_REQ)  -> tx 4002 mode=1 map=112 ...
21:19:21  msg id=4092(NID_TEAM_CALL_READY_REQ) -> tx 4093/4021 team_call_ready -> self ready
21:19:35  msg id=3001(NID_MATCH_JOIN_REQ)
          -> tx 3002 match_join_res (fake queue)
          -> tx 3007 match_join_ntf ticket=1110162449 expect=3
21:19:38  -> tx 3005 match_complete_ntf (fake queue) mode=1 map=112 players=10
21:19:43  msg id=3010(NID_READY_CONFIRM_REQ)
          -> tx 3011/3012 ready_confirm
21:19:44  -> tx 3006 enter_battle_ntf (offline local) map=112 room=9000000001
```

Visual checks:

- Room page after Ready Up showed **START MATCHING**.
- Search screen showed timer/estimated countdown; after ~3 s the match-found
  / ENTERING screen appeared with 5 player cards (10-player lobby).
- Auto-confirm entered the match: role-select screen → **SELECT** → local map
  loaded (`No.2 Depot / Team Arena`, map 112) → playable match HUD at 0 ms /
  59 FPS with running match timer; tapping fire reduced ammo `30 → 28`.
- Direct `OpenLevel` of Bomb map 201 (`Envi_Umeda` Demolition) was also
  verified playable (role select → round HUD/objective gameplay).

### Earlier device verification (same session, before final queuefix)

Every feature in [`FEATURES.md`](FEATURES.md) was verified on the same device
in the offline build across the session, including:

- fresh install → offline boot → naming → lobby → relogin;
- profile/career/battle stats/match history/match detail;
- avatar/frame/player chip/medal customization persistence;
- rename card, skin apply, Glide Effect, weapon slots (no white box);
- quick chat editing, spray/emote roulette assignment and persistence;
- OATH 10/MAX page with claimed rewards; no oath/bed cutscene replay;
- PC prompt once via marker files;
- lobby clock matching device local time; Reconstruction lottery UI,
  10-pull/single pull, ticket/bonus/history persistence;
- mail inbox read/take/delete; store purchase/limits/Bablo; task/season
  claims and updates; rankings rows/self; badge/proficiency; inventory use/
  sell/Box/gift; birthday prompt once and persistence;
- Play tabs/mode selection/room creation; custom room and training range;
- World/Area/Language chat loads/sends/polls/persists without duplicates;
- final fake queue → local playable match flow.

All checks were done by observing screenshots and device logs during the
session. Those screenshots/logs are local outputs and are not part of the git
repository.

## Reproducing checks without a device

- Host tests can run on any Linux/macOS with Python 3.
- To test the server manually:

```bash
cd strinova-emu/tools
PLAYER_STATE=/tmp/player_state.json TUTORIAL_STATE=/tmp/tutorial_state.json \
  python3 dirsrv.py 11001 /tmp/d1.log 11002 &
python3 dirsrv.py 11002 /tmp/d2.log &
tail -f /tmp/d2.log
```

- Device logs used in the session: `/data/data/com.termux/files/home/strinova/d2.log`
  (lobby), `d1.log` (dir), `upd.log`, `http.log`. Inspect with
  `adb shell "su 0 tail -100 .../d2.log"` and Android `logcat`.
