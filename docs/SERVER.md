# Server reference

The server stack is four Python scripts in `strinova-emu/tools/`, using only
the Python standard library. No pip packages are required at runtime.

| Script | Default port | Purpose |
| --- | ---: | --- |
| `dirsrv.py` | 11001 → forwards/points to 11002 | Dir + lobby emulator (the main program). |
| `update_srv.py` | 8085 | Local GCloud version-update TCP server. |
| `local_http_srv.py` | 8086 | Local MSDK/Puffer HTTP server. |
| `tconnd_srv.py` | 8700 UDP | Optional captured handshake responder. |

The verified offline test did **not** need `tconnd_srv.py`; keep it as a
fallback if some client path starts sending UDP 8700 packets.

## `dirsrv.py`

### Invocation

```sh
python3 dirsrv.py [port=11001] [logfile] [lobby_port=11002]
```

Typical two-process setup:

```sh
python3 dirsrv.py 11001 d1.log 11002 &
python3 dirsrv.py 11002 d2.log &
```

The first instance binds `0.0.0.0:11001` and tells clients the lobby is at
`127.0.0.1:<third arg>` (default 11002). The second binds `0.0.0.0:11002` and
serves the lobby protocol. If no log file is passed, the default is
`../work/tmp/dirsrv.log` relative to the script.

### Dependencies

- `player_state.py` — persistent profile/economy state.
- `tutorial_state.py` — tutorial completion and optional gate.
- `unlocks_data.py` — generated game data tables (checked into git).
- `re/proto/catalog.json` and `re/proto/usage.json` — used by the
  schema-aware generic fallback (relative to repo root; optional `../work/`
  copies are also tried). If missing, the server still works with bare
  `code=0` fallback.
- `responses.json` — hot-reloaded per-message body overrides (empty `{}` in
  the repo).

### Core structure

- Wire framing and manual protobuf helpers (`varint`, `f_varint`, `f_str`,
  `f_msg`, `f_float`, `pb_parse`, `pb_str`).
- `LockedConn` serialises writes across the connection's main loop, queue
  worker thread, enter-battle thread, guide ticker, and attribute ticker.
- Binary game-data accessors: level/exp from `PLAYER_LEVELS` (max level 78,
  `player_exp_value()`/`player_level_value()`), currency state keyed by
  attribute IDs, inventory bag counts with sparse overrides, item grants and
  reward pushes, `PROFILE` state, equipped skins/weapons/extras, prepare/quick
  chat/roulette state, salon settings, chat history/cursors, mail, store,
  tasks, lottery pools/pity, rankings, proficiency, battle pass.
- Message builders for the various sync notifications (career, rooms,
  lobbies, fake queue, etc.).
- Connection handler: reads frames, dispatches explicit `if/elif msg_id ==`
  handlers, falls back to schema-aware generic replies, logs every request and
  response.

### Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `DIRSRV_SCHEMA` | `1` | Schema-aware generic replies using catalog/usage. `0` → bare `code=0`. |
| `DIRSRV_BATTLE_HOST` | empty | If set, `2408` and `3001` hand off to a real UE4 dedicated server instead of fake queue/offline. |
| `DIRSRV_BATTLE_PORT` | `7777` | Port advertised in real handoff. |
| `DIRSRV_BATTLE_TOKEN` | `1` | Token for real handoff. |
| `DIRSRV_BATTLE_ROOM` | `1` | Room id for real handoff. |
| `DIRSRV_FAKE_QUEUE` | `1` | Enable offline fake matchmaking (`0` disables unless no battle host). |
| `DIRSRV_FAKE_QUEUE_SECONDS` | `3` | Seconds before `3005 match_complete_ntf`; also advertised (rounded, min 1) as `expect` in `3007`. |
| `DIRSRV_FAKE_QUEUE_READY_SECONDS` | `15` | Prepare-screen timeout advertised in `3005` field 8. |
| `DIRSRV_FAKE_QUEUE_ENTER_DELAY` | `0.8` | Seconds between `3012` and `3006` push. |
| `TUTORIAL_GATE` | `0` | Park tutorial-finished state until a one-shot confirmation file says `done`. |
| `TUTORIAL_GATE_ENTRY` | `0` | Also park `4043 team_enter_practice_req`. |
| `TUTORIAL_GATE_LEAVE` | `1` | Park the tutorial-finished reply (`4046`). |
| `TUTORIAL_GATE_TIMEOUT` | `0` | Auto-release timeout for gate; `0` = never. |
| `TUTORIAL_TRAIN_TYPES` | `3` | Comma-separated guide battle IDs treated as NOOB tutorial. |
| `TUTORIAL_STATE` | `../work/tmp/tutorial_state.json` | Tutorial state path. |
| `TUTORIAL_CONFIRM` | `../work/tmp/tutorial_confirm` | Gate mailbox file path. |
| `TUTORIAL_AUTOCOMPLETE` | `1` | Automatically persist tutorial complete on `4046`/`2410`/rename/create. |
| `TUTORIAL_SKIP_TO_NAMING` | `1` | Fresh profile starts at naming step instead of intro/tutorial. |
| `TUTORIAL_EARLY_GUIDE_PUSH` | `1` | Send `2403/2416` before `2052 login_res`. |
| `GUIDE_NAMING_STEP` | `1` | Guide step considered complete; 1 → naming page (step 2), 2 → skip naming. |
| `PLAYER_STATE` | `../work/tmp/player_state.json` | Persistent player state path. |
| `PLAYER_LEVEL` | `67` | Default level before profile exp is set. |
| `PLAYER_CURRENCY` | `69420` | Default currency balance for attrs 5/9/12/13/164. |
| `PLAYER_EXP` | `440000` | Fallback cumulative exp when state has none. |
| `UNLOCK_ALL` | `1` | Push all roles/skins/voices/weapons/items/collectibles at login. |
| `UNLOCK_ITEM_COUNT` | `10000` | Count for each item in `bag_all_items_sync_ntf`. |
| `SEASON_ID` | `2` | Battle pass season id. |
| `SEASON_LEVEL` | `110` | Season/battle-pass level (also derives explore attr 10). |
| `SHOW_ROLE_ID` | `146` | Default apartment/lobby role (146 = Celestia/HuiXing). |
| `OATH_LEVEL` | `10` | OATH intimacy level override. |
| `OATH_INTIMACY` | `11000` | OATH intimacy points override. |
| `OATH_TASK_ID` | `40008` | Legacy single-task override. |
| `OATH_TASK_TARGET` | `10000` | Legacy single-task target override. |
| `ROOM_TEAM_ID` | `9000000001` | Local room/team id. |
| `ROOM_CODE` | `123456` | Local room code. |

### State files

Both state modules write atomically with `mkstemp` + `fsync` + `os.replace`
and use a module-level `RLock`. Both expose a CLI.

#### `player_state.json`

Top-level keys observed in the preserved final profile:

| Key | Contents |
| --- | --- |
| `nick` | Player nickname (default `Player`, max 24 printable chars). |
| `updated` | Last-modified epoch seconds. |
| `player_stats` | `{exp: 550000}` → level 78; derives lobby level, profile level, team/rank/chat levels. |
| `profile` | `icon`, `icon_frame`, `avatar_id`, `border_id`, `medals`, `skin_list`, `module_list`, `battle_fields`, `role_module`, `sex`, `privacy_type`. |
| `equipped_skins`, `role_skin_extra`, `equipped_weapons`, `weapon_advanced_skin` | Agents screen skin/advanced/flutter (glide) and weapon skin selections. |
| `role_mb_communications`, `role_personalities`, `role_decals` | Quick chat lists per mode, roulette slots, decal slots. |
| `salon_settings` | Per-role first-enter/oath keys merged from `8003` and replayed in `8002` (e.g. role 146: `1:10`, `5:10`, `20146201:999`, refreshed `2`). |
| `currency` | Sparse overrides keyed by attr id (`5`, `9`, `10`, `12`, `13`, `164`) plus item extras (`item_7`, `item_9`). Attr 5 = Bablo Crystals; attr 9 = Dream Tokens; attr 10 = season explore; item_7/item_9 extras. |
| `bag` | `{counts: {item_id: count}}` sparse overrides over default count. Ticket `40001` mirrors `lottery.tickets`. |
| `settings` | Client/player settings (`495` birthday prompt flag, etc.). |
| `birthday` | `month*100 + day` (e.g. `101` = Jan 1). |
| `mail` | `seeded`, `mails` state for 14 oath letters (`mail_state`, `attach_state`, etc.). |
| `store` | `bought` purchase counts per good id. |
| `tasks` | `main`, `seven`, `day`, `week`, `loop`, `proficiency`, `seven_stages` state. |
| `proficiency` | Per-role badge exp/level. |
| `lottery` | `tickets` (starts 10000), `selected_up`, `pools` (`count`, `bonuses`, `choose`, `history`, `since_rare`, `since_legendary`). |
| `chat` | `history` and `seeded` channels/messages. |

#### `tutorial_state.json`

`{completed, completed_at, completed_source, gate, history}`. The
confirmation mailbox file (`tutorial_confirm`) accepts `done`/`confirm`/… or
`play`/`continue`/… words. CLI:

```sh
python3 player_state.py status | name <nickname> | reset
python3 tutorial_state.py status | done | play | reset
```

Other sections of `player_state.py` expose helpers for profile fields,
equipped skins/weapons, communication/roulette/decal state, and sections such
as `bag`, `currency`, `store`, `tasks`, `lottery`, `chat`.

### Login syncs and explicit handlers

On `2051 login_req` the server sends (order matters to some Lua handlers):

1. optional early tutorial push (`2403/2416`) before `2052`;
2. `2052 login_res` with `player_msg` (dynamic level/exp/nick/icon/frame/sex);
3. `2062 setting_sync_ntf`, tutorial state pushes;
4. all unlock syncs: `2076 role_sync_ntf`, `2084 role_skin_sync_ntf`,
   `2097 role_voice_sync_ntf` (chunked), `5051 bag_all_items_sync_ntf` (items,
   weapons, sprays, emotes, FX, big heads), `6840 career_header_icon_ntf`,
   `13601/13602` chat bubbles, `6403 vcard_resource_sync_ntf`;
5. `7996 salon_playerinfo_ntf`, `8002 salon_roles_ntf`, `7406` OATH tasks,
   `7410 battlepass_season_ntf`, `7400/7405` battle pass info, `6051
   rankinfo_sync_ntf`, `4051 map_sync_ntf`, `2315 player_match_mode_ntf`;
6. `11350` chat groups (history seeded), `11211` mail, `11528` store
   hotlist, `11518` store config, `12005` activity preview, task pushes;
7. `11910 lottery_config_ntf` and then `11907 lottery_info_ntf` (after 5051
   so the ticket count is loaded);
8. `2057 init_state_sync_finish_ntf`.

Explicit request handlers include (non-exhaustive; see the dispatch chain in
`dirsrv.py` and the feature table in [`FEATURES.md`](FEATURES.md)):

- `2001→2002`, `2051→2052`, `1001→1002` heartbeat (server epoch time),
  `1053`, `13100`, `13600`, `2063→2064`, `2406→2407`, `5067→5068` rename.
- Identity/profile/customization: `6800/6802/6804/6808/6812/6814/6816/6818/
  6820/6824/6826/6828/6842/6852`, `6401/6402`.
- Loadout/prepare: `2090/2122/6103/6117/6120/2085/6105/6140/6142/2101/2103/
  2105/2107/2150/2152`, `7997/7999/8003`.
- Play/room/queue: `4001`, `2313`, `2450/2452/2454`, `2480`, `4201`, `4003`,
  `2417`, `4043`, `4046`, `4092`, `3001`, `3003`, `3010`, `2408`.
- Settings/mail/store/tasks/economy/lottery/chat handlers as listed in
  [`PROTOCOL.md`](PROTOCOL.md).
- `11132 social list`, `6900 achievements`, `11518 shop cfg`, etc.

Everything else known falls back to:
- `response_id(msg_id)`: explicit request→response map (`REQ2RES`), then the
  catalog; `*_ntf`/unknown cases handled sensibly.
- `schema_body(res_id)`: uses `usage.json` to determine which fields the Lua
  response handler reads and fills typed defaults (`code=0`, `is_end=1`,
  nested defaults, etc.).

### Feature implementation notes

- **Level/exp**: `PLAYER_LEVELS` table (500 entries) converts cumulative exp
  to level; default state exp 550000 = Lv.78. `player_msg`, `2060`, `6200`,
  `6801`, chat/team/rank messages all use the dynamic value.
- **Everything owned**: `gen_unlocks.py` extracts IDs from game CSVs and
  `unlocks_data.py` stores them (`ROLES` 14, `ROLE_SKINS` 102, `WEAPONS` 115,
  `ROLE_VOICES` 7683, `DECALS` 27, `FLUTTERINGS` 116, `EMOTIONS` 28,
  `WEAPON_FX` 20, `BIGHEADS` 9, `HEAD_ICONS` 13, `HEAD_FRAMES` 2,
  `CHAT_BUBBLES` 11, `INVENTORY_ITEMS` 39, plus tasks/maps/modes/levels).
- **Prepare/agents**: 5 weapon slots in dense order 1..5 (primary, secondary,
  fist, grenade 1, grenade 2) — the client uses Lua array index as slot type;
  `6101/6102` built from persisted state. Six default voices per role from
  `RoleVoice.json` rows (`VoiceType=1`, `DefaultGet`, available).
- **Customization**: `career_set_head_icon` (`6804`) persists icon/frame;
  `self_vcard_update` (`6401`) persists packed `resource_ids` and raw medal
  card data (axis/zoom/rotate/flip bytes preserved); `career_info` (`6801`)
  returns the full saved card; showcase/layout/privacy/sex/theme persist.
- **OATH/salon**: `8002` replays persisted `salon_settings` per role; first
  entry for fresh accounts has no settings so first-time/oath sequence plays
  once. `7406` sends all six apartment favorability tasks with `task_type=4`,
  `state=5`; `8002` includes role 101 intimacy level 10, upgrade rewards 1..10
  claimed, missions, and four pledge items step 2.
- **Lottery**: `11910` regenerates active windows relative to server time
  (so baked dates never expire); pools 1002 (Newbie, 10-pull only) and 2002
  (RedMix/Superstring Jump); quality weights 2:6900, 3:2500, 4:500, 5:100
  (69%/25%/5%/1%); draw deducts tickets, appends history up to 500/pool,
  updates bonuses, pushes `5052` for ticket count; pity: 10 pulls without
  quality ≥ 3 forces Rare+, 80th pull without quality 5 forces Legendary
  (per-pool persisted counters). Ticket item type 401 (item id 40001).
- **Chat**: default channels and seeded messages; server-side poll cursor per
  connection aligned with send echo to avoid duplicate self messages.
- **Tasks/economy**: claim sources (`11209` mail, `11503` store, `7801` task,
  `7809` seven-day stage, `7403/7421/7423` battle pass) call `grant_items()`
  which updates bag/currency, pushes `5052 bag_part_items_sync_ntf` and `6200`.
  `5053` item use consumes counts and applies effects (EXP card 10203 +5000,
  gift box 22001 random loot, optional gift boxes 5071, return gifts 5076,
  generic consume); `5055` sell credits attr 5 (Bablo, currency type 3);
  store goods priced in Bablo too.
- **Fake queue**: see [`PROTOCOL.md`](PROTOCOL.md) and
  [`ARCHITECTURE.md`](ARCHITECTURE.md).

## `update_srv.py`

- Reads `upd_s1.bin` (41 B handshake reply) and `upd_s3.bin` (359 B version
  response template) from `argv[1]` (default `/data/local/tmp`).
- Binds dual-stack `::`:8085 (`IPV6_V6ONLY=0`), logs to `argv[2]` (default
  `/data/data/com.termux/files/home/strinova/upd.log`).
- On `b4 == 0x10` sends `upd_s1.bin`; on `0x40` builds a no-update version
  response with correct app/resource version strings (0.1.1.11 / 0.1.1.17),
  product type from request field 3, optional Puffer response with local URL
  `http://127.0.0.1:8086/puffer_res.eifs`; on `0x90` replies pong.
- `test_update_srv.py` is an earlier duplicate/experiment with the same
  functionality; `update_srv.py` is the deployed one.

## `local_http_srv.py`

- Args: `[port=8086] [logfile] [eifs_path]`; dual-stack HTTP/1.1 server.
- Paths: `announcement/showContext` → success JSON; `generate_204`/`gen_204`
  → 204; `puffer_res.eifs` (if `eifs_path` given) → file bytes; everything
  else → generic `{"code":0,...}` JSON.
- Logs method/path/headers/body prefix to logfile.

## `tconnd_srv.py` (optional fallback)

- Args: `[port=8700] [reply_template] [logfile]`.
- Reads 602-byte captured handshake reply (`tconnd_reply.bin`,
  `tconnd_reply.bin` is tracked); for `uu` packets longer than 120 bytes copies
  request bytes 110..114 into reply bytes 539..543 and sends reply; echoes
  other `uu` keepalive packets; ignores unknown packets.
- Not contacted in the final offline flow.

## Known implementation gaps / caveats

- Nested messages in schema-aware fallback are emitted as empty messages
  unless a handler explicitly fills them; panels that need sub-fields may
  still look empty.
- Local matches opened by `OpenLevel` do not report results/progress back to
  the server (no dedicated server); post-match rewards are not implemented.
- A few legacy scripts refer to files from the private backup
  (`tconnd2.py`, `work/sessions/r12/reply.bin`) and are not self-contained.
