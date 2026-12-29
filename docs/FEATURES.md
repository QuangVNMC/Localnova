# Feature catalogue

Everything listed here was implemented during the project and verified either
by the host test suite, on the real device (`3B659R00RHQ00000`, OnePlus
PKG110, Android 17, arm64, rooted), or both. Verification method is noted per
section. Some features were introduced before the final offline APK and were
retested through the offline build; the raw chronological detail is in
`strinova-emu/NOTES.md`.

## Login, boot, and profile

- **Offline boot** (device): title shows `App v0.1.1.11 Res v0.1.1.17` in
  airplane mode. Local `update_srv.py` (8085) answers GCloud; local HTTP
  server (8086) answers MSDK; `libgcloud`/config patches point at loopback.
- **Dev login bypass** (device): `LoginPageBase`/`LoginPageMobile` overrides
  skip privacy/consent UI, write fixed dev OpenID/token, and send
  `LCT_Develop` login; no MSDK guest network call.
- **Token + lobby handshake** (test + device): `2001 → 2002` returns lobby
  address `127.0.0.1:11002`; `2051 → 2052` returns account `4007305471` and
  player data.
- **Persistent nickname** (test + device): fresh account naming (`2063` or
  `2406`) and rename card (`5067 → 5068`) persist to state, reply with
  profile, and immediately push `2060 player_sync_ntf`, `6200
  attribute_sync_ntf`, and `6801 career_info_res` so HUD/profile update
  without relogin.
- **Level/exp display** (test + device): cumulative exp → level using
  `PLAYER_LEVELS`; live state exp `550000` shows `Lv.78` in lobby and profile
  (`6801`), matching `6200` (previously profile stayed at 67). Default fresh
  test profile can be set with `PLAYER_LEVEL`/`PLAYER_EXP`.
- **PC prompt once** (device): `WhetherPlayPageMobile` override checks marker
  files under app data / external files; first answer writes `1\n`; later
  launches auto-collapse and continue after guide data arrives (`2463
  guide_force_add_req` still sent).
- **Tutorial persistence** (test + device): completion saved atomically;
  `2403/2416` pushes with early-push ordering and a 5 s guide ticker avoid the
  Lua one-time cache race (`GUIDE_NAMING_STEP=1`, `EARLY_GUIDE_PUSH=1`).
  Fresh account goes naming → lobby; completed account goes straight to
  lobby. Manual gate (`TUTORIAL_GATE=1`) parks `4046` until confirmation.
- **Default dorm/lobby agent** (test + device): `SHOW_ROLE_ID=146`
  (Celestia); `7996 salon_playerinfo_ntf` makes the main-menu character spawn
  and drives the apartment role.
- **Career/profile page** (test + device): `6801` full career payload (player,
  14 battle_infos, rank, collect, 20 role_employs, freq roles, battle fields,
  modules, settings, role_module); `6051 rankinfo_sync_ntf`; `6802/6803`
  head icons; `6808/6809` historical season; `6842/6843` battle stats;
  `7100/7101` match history (4 matches); `7102/7103` match detail
  (4 players + round settle). Profile shows nickname, level, UID, rank,
  favorite agents, collection counts, battle stats and match detail.
- **Custom personalization persistence** (test + device):
  - `6804/6805` avatar head + frame;
  - `6401/6402` player chip (`resource_ids` + raw medal card data preserving
    axis/zoom/rotate/flip bytes);
  - `6828/6829` showcase skins;
  - `6824/6825` modules, `6826/6827` battle fields, `6820/6821` role module,
    `6812/6813` privacy, `6818/6819` sex;
  - `6852/6853` player card fetch; `6806/6807` laud, `6814/6815` visitor
    like, `6816/6817` visitor list;
  - `6840` head icon ownership push (11 icons, 2 frames);
  - `6403 vcard_resource_sync_ntf` includes 26 IdCard + 14 Badge resources so
    all chip skins/frames/medals are owned.

## Everything unlocked / inventory

- **Unlock login syncs** (test + device; `UNLOCK_ALL=1`):
  - 14 characters (`2076 role_sync_ntf`);
  - 102 role skins + advanced variants (`2084`);
  - 115 weapon skins + variants (`5051` weapon list);
  - 7,683 voice lines (`2097`, chunked);
  - 27 sprays, 116 flutterings/effects, 28 emotes, 20 weapon FX, 9 big heads
    (`5051`);
  - 13 avatars + 2 frames (`6840`);
  - 11 chat bubbles (`13601/13602`).
- **Inventory items** (device): all 39 items from `Item.json` in `5051`
  `item_list` with count 10,000 (`UNLOCK_ITEM_COUNT` override); item types
  resolved via `ItemIdInterval.json`. Warehouse displays them.
- **Item use / sell / gifts** (test + device): `5053/5054` consumes count;
  EXP card `10203` +5000 exp; Dimension Gift Box `22001` random loot; optional
  gift box `5071`; return gift `5076`; generic consume. `5055/5056` sells and
  credits **Bablo** (currency type 3 / attr 5), not Dream Tokens. `5052`
  `bag_part_items_sync_ntf` pushes updated counts/rewards; `6200` pushes
  currencies.
- **Store** (test + device): goods `20001..20004`, hot list `11528`, detail/limit
  queries (`11520/11545/11549/11601`), purchase `11503/11504` with limit
  tracking and Bablo pricing (currency type 3 / attr 5), persists
  `store.bought`, grants items/currency, pushes limit/update notifs.
- **Character audio** (device): six default communication voices per role in
  `6101`/`6102` from `RoleVoice.json` (`VoiceType=1`, `DefaultGet`,
  available); all voice lines unlocked in Agents → Voice page.

## Agents, skins, loadout, preparation

- **Agents screen / 3D models** (device): `6101 role_prepare_sync_ntf` carries
  skin_id + all five weapon slots; `7996` sets displayed role;
  `6800 → 6801` returns player/role module so profile/HUD models render.
- **Five-slot loadout fix** (test + device): `6101/6102/6104` send dense
  slots 1..5: Primary, Secondary, **Fist**, Grenade 1, Grenade 2. The client
  uses the Lua array index as slot type; missing Fist caused grenade widgets
  to shift and show a huge white box. `DefaultWeapon3` is now included in
  `gen_unlocks.py` loadouts.
- **Skin/weapon apply** (test + device): `2090 → 2091` echoes role/skin/advanced
  id; `6103 → 6104` echoes weapon, slot, advanced id and the full 5-slot
  `weapons` list; `6117` pushes `6102`; `6120`; `2085` big-head equip.
  Selected skin/weapon persists and is restored in later `6101`.
- **Glide Effect** (test + device): `2122 → 2123` persists and echoes
  `skin_id`/`flutter_id` (0 unequips); `2084 role_skin_info` explicitly emits
  `advanced_skin_id` and `flutter_id` including 0 so effects survive relogin/
  server restart. Weapon advanced skin persists via `6103/6117/6120` and
  appears as weapon field 7 in `5051`.
- **Quick chat** (test + device): `2107 → 2108` persists per-role/mode list,
  `2150 → 2151` copies a mode list to all roles; `6101` pushes 4 quick-chat
  modes (`QUICK_VOICE_MODES`).
- **Spray / emote roulette** (test + device): `2103 → 2104` persists slot
  (derives personality type from id ranges: emote 1, action 2, decal/spray 3),
  echoes full 8-slot list; `2105 → 2106` swaps slots; `2152 → 2153` bulk
  sets/clears; `6105/6106` decal slot; `6140/6141` copy personalities;
  `6142/6143` copy decals; `2101/2102` voice slot. Persists across relogin.
- **Salon first-enter / OATH suppression** (test + device): `8003` merges
  repeated `salon_role_setting{key,value}` into `salon_settings[role]`
  (includes real keys like `20146201 ApartmentRoleSkin=999`, `1=10`, `5=10`,
  refreshed `2 RoleTime`); `8002` replays them so first-time/oath cutscenes
  play once for fresh accounts and not again. No replay after relogin/restart.
- **OATH / favorability** (test + device): `8002` for role 101 has
  intimacy 11000 / `intimacy_lv=10`, upgrade rewards 1..10 claimed, missions
  40001/40002, four pledge items step 2; all six apartment missions from
  `RoleFavorabilityMission.json` are sent in `7406` with `task_type=4`,
  `state=5` (claimed). OATH page shows 10/MAX and all rewards checked.

## Progression, economy, social

- **Battle pass / season** (test + device): `7410 battlepass_season_ntf`
  (season 2), `7400 battlepass_info_ntf` (vip=1, super=1, buy time),
  `7405 battlepass_vip_ntf`, `attribute_sync_ntf.emExplore` cumulative
  explore for `SEASON_LEVEL=110` (10,900). Lobby shows `SEASON Lv.110`;
  battle-pass page shows Lv.110, reward cards checked; `7403`/`7421`/`7423`
  claim paths return success/updates.
- **Tasks / events** (test + device): `12005` activity preview, `12001/12002`,
  unified task state groups `main`, `seven`, `day`, `week`, `loop`,
  `proficiency`, `seven_stages`; `7801/7802`, `7803/7804`, `7807/7808`,
  `7809/7810`; reward claims grant items/currency/proficiency exp and push
  `7406`, `5052`, `6200`, `3102`.
- **Medals / proficiency / badge** (test + device): 14 role cards; role
  proficiency starts exp 300/Lv.5 and gains +50 on task claim; `6900/6901`,
  `3100/3102`, `7406`; badge list (`6900`) populated; all vcard badge
  resources owned via `6403`.
- **Rankings** (test + device): deterministic 100-row honor list (self row 35
  `NovaPilot 184 185`), honor types 1..8, friend/search/city endpoints;
  `7100/7101` include mode infos; all rows rendered.
- **Mail inbox** (test + device): 14 seeded "Oath Letter from <Agent>" mails
  (`900001..900014`) with `3 x100` attachments; `11211` sync; read/take/
  delete (`11205..11210`) persist via `mail_state`/`attach_state`; taking
  grants items/currency (e.g. +100 attr 5) and pushes `5052`/reward popup;
  claim/delete updates inbox.
- **Birthday / settings** (test + device): `2062` pushes `InitFlag=1` plus
  saved settings; setting key 495 (`EnterRecordBirthDay`) and `2067/2068`,
  `2069/2070`, `2302/2303`, `2304/2305` persist; birthday saved via
  `12883/12884` as `month*100+day` (`101` = 01/01) and prompt does not
  reappear after relaunch.

## Play menu, rooms, training, fake queue, local match

- **Play menu** (test + device): login pushes full `4051 map_sync_ntf`
  (`MAP_CFG`, `PLAY_MODES`, `ROOM_MODES`, `ROOM_MODE_SETS`) and `2315
  player_match_mode_ntf` defaults; handlers `2313/2314`, `2450/2451`,
  `2452/2453`, `2454/2455`. Ranked shows mode count 3 + enabled START;
  Challenge shows Escort/Demolition/Team Arena/Free-for-All cards; Custom
  shows maps + Create Room.
- **Combined room decoding** (test + device): `4001 team_create_req` decodes
  `comb_mode` (room type bits 56+, room modes low bits) to a real mode/map;
  `4002` returns `code=0, mode, map`; pushes `4051` + `4017` (`team_info_ntf`
  with positive team_id, self leader, member list, non-empty room_rule).
  Room page opens with selected mode and Ready Up.
- **Custom room / training** (test + device): `4201/4202` room list; `4003 →
  4004 + 4021`; `4043 → 4044 + 4045 team_enter_practice_ntf`; `2417/2418`
  training score. Training → Range → Confirm enters shooting range with gun/
  tactical HUD.
- **Guide battle list** (test + device): `2481` response and login `2482`
  carry finished IDs `[1,2,3,4,6]`; prevents PushCar guidance hijack when
  starting matchmaking (when empty, Start forced `4043/2408` guidance). `2451`
  guide picture list includes 6.
- **Room ready** (test + device): `4092 team_call_ready_req → 4093
  team_call_ready_ntf + 4021` self ready=1; button changes Ready Up → START
  MATCHING.
- **Fake queue** (test + device): `3001 → 3002 + 3007` (ticket, expect 3 s)
  → delayed `3005` 10-player fake lobby (self + 9 bots; ready_left_time 15) →
  `3010 → 3011 + 3012` → delayed `3006` with `ip="offline"`; `3003` cancels
  and replies `3004 + 3008`. Options `DIRSRV_FAKE_QUEUE*` in `SERVER.md`.
- **Local playable match** (device): `RoomCommonMobileProxy.lua` intercepts
  `"offline"`/`"local"`, resolves `MapCfg.Scene` and calls
  `UGameplayStatics.OpenLevel` after 0.4 s. Verified end-to-end:
  Play → Challenge → GO → Ready Up → START MATCHING → queue screen
  (`00:00` / estimated `00:01`) → ENTERING screen with 5 player cards →
  auto-confirm → `3006 offline map=112` → local map `No.2 Depot / Team Arena`
  → role select → SELECT → playable match HUD (`0 ms`, 59 FPS, timer running;
  tapping fire reduced ammo 30 → 28). Direct local load of map 201
  (`Envi_Umeda` Demolition) also verified playable (role select → round
  timer/objective gameplay).

## Chat

- **World / Area / Language channels** (test + device): login pushes `11350`
  with world `10000101`, region `70000601`, language `91000201` plus 5 world,
  6 region, 9 language channels; seeded histories; `11353/11354` groups,
  `11355/11356` send, `11357` echo, `11359/11360` poll with per-connection
  cursor; sender echo not duplicated by next poll; self messages persisted
  and shown after relogin. Device verified sending `HiUI` in Area and
  `HiWorld` in World, tab switching, region label `North America-1`, no Lua
  errors after overrides.
- **Chat UI fixes** (device): `WorldChatProxy.lua` and
  `ChatChannelPageMobileMediator.lua` add lazy history maps, region/language
  fallbacks, safe language mapping; fixes the empty-history crash caused by
  missing `CyRegionChannelNameTableRow` config.

## Lobby clock and Reconstruction lottery

- **Lobby clock** (test + device): `1001 → 1002 heartbeat_res` returns
  `{code=0, serial, time=int(time.time())}`; client `GetServerTime()` drives
  the apartment clock via `os.date`, matching device local time; also enables
  time-gated lottery checks. Heartbeats every 5 s.
- **Reconstruction lottery** (test + device): `11910` active config windows
  generated relative to now (latest row per type: `1002` Newbie type 4,
  `2002` RedMix type 3), `11907` info, `11901/11902`, `11903/11904` draw,
  `11905/11906` probabilities, `11908/11909` history (newest first, up to 500
  per pool, pagination), `11911/11912` select-up, `11913/11914` up-pool list,
  `11915/11916` choose direction; tickets item `40001` type 401 starts 10000
  and is persisted in `lottery.tickets`, shown in bag via `5051`/`5052`.
  Draws deduct tickets, append history, update bonuses/counters; guarantees:
  10 pulls without quality ≥ 3 forces Rare+, 80 pulls without quality 5
  forces Legendary. Device verified: two tabs (`Superstring Jump`,
  `Beginner New Frontier`), 10-pull results, ticket 10000 → 9990 → 9989,
  persisted count/history after relogin; host test also covers 80-pull pity
  and invalid pool rejection.

## Server infrastructure / general

- **Schema-aware fallback** (tests): generic responses for unknown commands
  use `re/proto/catalog.json` + `usage.json` to fill fields Lua reads
  (`DIRSRV_SCHEMA=1`).
- **State persistence** (tests + device): atomic JSON writes, fsync, locks;
  survives app force-stop, relogin and server restart.
- **Fake queue/real handoff switch** (test): `DIRSRV_BATTLE_HOST` path kept
  for a real DS; fake queue default.
- **Logging**: every request/response and notable state transition logged to
  the configured log file; device logs examined during verification
  (`d2.log` etc.).
