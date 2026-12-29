# Protocol reference

This document describes the parts of the Strinova 0.1.1.11 protocol that the
emulator implements. For the full reconstructed schema (1,186 command-bound
messages, 360 unbound structs, 0 schema mismatches), see
`re/proto/catalog.json`, `re/proto/usage.json`, `re/proto/src/*.proto`, and
`re/REPORT.md`.

## Lobby / dir wire format

Every message on TCP 11001/11002 is a length-prefixed frame carrying a
Protobuf body:

```
offset size endian  field
0      2    LE      total_len   (12 + body length, max 65535)
2      2    BE      seq         (client sequence number echoed by server)
4      4    LE      msg_id      (NID_* command id)
8      4    LE      result      (0 on success)
12     N    -       protobuf body
```

Confirmed by `dirsrv.py:build()/parse()` and test frames. Note: the top-of-file
docstring in `dirsrv.py` still says `[u8 total_len][u24be seq]` from an early
guess; the implementation and tests use the correct `u16le + u16be` layout
above.

Protobuf bodies are encoded/decoded by small custom helpers in `dirsrv.py`
(`f_varint`, `f_str`, `f_msg`, `f_float`, `pb_parse`, `pb_str`) rather than the
protobuf library. `re/proto/catalog.json` supplies field names/types, and
`usage.json` tells the generic fallback which response fields the client's Lua
handlers read.

### Direction and responses

- `*_req` is sent by the client; `*_res` is the direct reply.
- `*_ntf` is a server push, either during login sync, on a handler action, or
  on a timer/ticker.
- `build(msg_id, seq, body, result=0)` echoes the request's `seq`.

## Endpoints

| Endpoint | Process | Notes |
| --- | --- | --- |
| TCP 11001 | `dirsrv.py` | `2001 get_token_req` → `2002 get_token_res` with `lobby_addr` = `127.0.0.1:11002` and fixed token. Also forwards to 11002 if used as dir proxy. |
| TCP 11002 | `dirsrv.py` | Lobby connection. Login, all gameplay/social/economy pushes, room and matchmaking. |
| TCP 8085 | `update_srv.py` | GCloud handshake/version request (binary framed, not protobuf-lobby framing). Replays `upd_s1.bin`; answers with edited `upd_s3.bin` template. |
| TCP 8086 | `local_http_srv.py` | HTTP/1.1. MSDK boot and gateway calls; optional `/puffer_res.eifs`. Returns generic success JSON (or empty 204 for connectivity paths). |
| UDP 8700 | `tconnd_srv.py` | Optional handshake replay (`uu` magic, nonce copy at reply offset 539..543). Not contacted by the final offline flow. |

## Boot / update sequence

1. GCloud (`libgcloud.so`) opens TCP 8085. Handshake packet is matched by
   command byte `b4 == 0x10` and answered with the captured 41-byte
   `upd_s1.bin`.
2. Version request (`b4 == 0x40`) is parsed; the server edits the captured
   `upd_s3.bin` template:
   - removes `update_type` (defaults to no update),
   - rewrites version strings/integers to `0.1.1.11` for product type 1 (app)
     or `0.1.1.17` for product type 2 (resource),
   - sets `src_attr` normal=1,
   - updates header lengths and mirrored correlation bytes.
3. Ping (`b4 == 0x90`) gets a pong (same packet with byte 3 set to 1).
4. MSDK HTTP traffic goes to 8086:
   - `/announcement/showContext` → `{"code":0,"desc":"......","result":{"encrypt":"NONE","data":[]},...}`
   - `/generate_204` / `/gen_204` → HTTP 204
   - anything else → generic `{"code":0,...}`
   - `/puffer_res.eifs` → local file if the optional path was passed.

## Login and sync sequence

```
Client                          dirsrv (11001)             dirsrv (11002)
  │  2001 get_token_req ──────────────►│
  │◄──────────── 2002 get_token_res ───│  (lobby_addr=127.0.0.1:11002, fixed token)
  │                                                          │
  │  2051 login_req ─────────────────────────────────────────►
  │◄────────── 2403 player_guide_info_ntf (early, if enabled) │
  │◄────────── 2052 login_res (account/player/nick/level/icon)│
  │◄────────── settings 2062, guide 2403/2416, unlocks ...    │
  │◄────────── 5051/2084/2076/2082/2097/... unlocks            │
  │◄────────── 11350 chat groups, 11211 mail, 11528 store ...  │
  │◄────────── 4051 map_sync_ntf + 2315 player_match_mode_ntf  │
  │◄────────── 11910/11907 lottery config/info                 │
  │◄────────── 6051 rank, 6403 vcard, 7410/7400 battlepass ... │
  │◄────────── 2057 init_state_sync_finish_ntf                │
```

`2052 login_res` carries `ACCOUNT_ID = 4007305471` and the current persisted
player/identity fields. The server also starts two bounded ticker threads per
connection:

- `guide_ticker`: re-pushes `2403` + `2416` every 5 s for 240 s (the client's
  guide state machine caches native step early on; continuous pushes make
  fresh/restarted clients settle on the correct guide state).
- `attr_ticker`: re-pushes `6200 attribute_sync_ntf` every 5 s for 120 s so
  HUD widgets constructed late still receive level/currency/nick/sex/icon
  attributes.

These tickers are harmless if the client ignores duplicate pushes.

### Server-side sync rules

- **Schema-aware fallback**: for any known `NID_*_REQ` without an explicit
  handler, `dirsrv.py` finds the response ID (`REQ2RES`/catalog) and builds a
  body whose scalar fields match what Lua reads, via `usage.json` and
  `catalog.json` (`DIRSRV_SCHEMA=1`, default). Set `DIRSRV_SCHEMA=0` for the
  old bare `code=0` fallback.
- **Hot overrides**: `responses.json` (currently `{}` in the repo) is
  re-read by `overrides(msg_id)` to inject canned hex bodies for debugging
  without restarting.
- **Persistent identity**: nickname changes (`2063`, `2406`, `5067`) push
  `2060 player_sync_ntf` + `6200 attribute_sync_ntf` and a fresh `6801 career
  info res` so the UI updates immediately.
- **Profile/career**: `6800` → `6801` returns a complete `career_info` (player,
  battle_infos, rank, collect, role_employs, freq roles, battle fields,
  modules, settings, role_module). `6051 rankinfo_sync_ntf` is pushed at login;
  `6802/6808/6842/7100/7102/6852` etc. have dedicated handlers (see
  [`FEATURES.md`](FEATURES.md)).

## Tutorial / guide

- `2403 player_guide_info_ntf` carries guide step state; `2416` carries train
  flags. `GUIDE_NAMING_STEP=1` makes a fresh account advance to
  `NamingPageMobile` (step 2). Completed accounts read step 8 → DONE → lobby.
- `EARLY_GUIDE_PUSH=1` sends `2403/2416` before `2052`.
- `4046` tutorial-finished request is auto-completed by default
  (`TUTORIAL_AUTOCOMPLETE=1` → marks tutorial state, pushes `2403` + `2416`
  train=2, replies `4047`). With `TUTORIAL_GATE=1`, the reply is parked until
  `done` is written to the confirmation file (`TUTORIAL_CONFIRM`).
- `2406 player_rename_req` and `2063 player_create_req` persist nickname and
  mark tutorial complete.
- `2480`/`2481` guide battle list and login `2482` report `[1,2,3,4,6]`
  finished, preventing the room Start button from launching PushCar guidance.

## Rooms, Play menu, matchmaking

### Play menu / map config

- `4051 map_sync_ntf` is pushed at login (and after room creation) with
  generated entries from `unlocks_data`: `MAP_CFG` (28 maps),
  `PLAY_MODES` (7), `ROOM_MODES` (8), `ROOM_MODE_SETS` (4). It fills the Play
  page mode/map selectors.
- `2315 player_match_mode_ntf` carries default selected modes per room type
  (102 → `[1,2,9,16]`, 103 → `[5,31,32]`, 101 → `[3]`).
- Handlers: `2313 → 2314`, `2450 → 2451` (guide pictures),
  `2452 → 2453`, `2454 → 2455`.
- `4001 team_create_req` parses `comb_mode` (room type in bits 56+, selected
  room modes in low bits) to pick the primary mode/map. Replies `4002
  team_create_res` with `code=0, mode, map`, then pushes `4051 map_sync_ntf`
  and `4017 team_info_ntf` (positive `team_id`, self as leader, mode, member
  list, room_rule with at least one rule, settings). This is what actually
  opens the room screen.
- Custom room: `4201 → 4202` room list; `4003 → 4004 + 4021` ready state.
- Training: `4043 team_enter_practice_req → 4044 + 4045
  team_enter_practice_ntf`; `2417 → 2418` training score.
- Ready up in a room: `4092 team_call_ready_req → 4093
  team_call_ready_ntf` + `4021` self ready=1 (button changes from Ready Up to
  START MATCHING).

### Fake queue state machine

Server-side (`dirsrv.py`): `FAKE_QUEUE` default on, timeout
`FAKE_QUEUE_SECONDS` (3 s), prepare countdown `FAKE_QUEUE_READY_SECONDS`
(15 s), enter delay `FAKE_QUEUE_ENTER_DELAY` (0.8 s).

```
C → 3001 match_join_req
S → 3002 match_join_res                      (code=0)
S → 3007 match_join_ntf                      (code=0, ticket>0, expect=3)
   [worker thread waits FAKE_QUEUE_SECONDS; 3003 cancels]
S → 3005 match_complete_ntf
      field 1 code=0
      field 2 mode
      field 3 map_id
      field 4 total=10
      field 5 room_id
      field 6 timeout=30
      field 7 players[10]   (submessage per player)
      field 8 ready_left_time=15

C → 3010 ready_confirm_req
S → 3011 ready_confirm_res
S → 3012 ready_confirm_ntf (self)
   [waits FAKE_QUEUE_ENTER_DELAY]
S → 3006 enter_battle_ntf
      field 1 code=0
      field 2 ip="offline"           <- sentinel for Lua override
      field 3 port=0
      field 4 room_id
      field 5 token
      field 6 reconnect=0
      field 7 "offline-session"
      field 8 map_id
      field 9 gromelink=""
      field 10 is_use_gr=0
      field 11 is_watcher=0
```

Cancel path: `3003 match_quit_req` cancels the pending worker and replies
`3004 match_quit_res` + `3008 match_quit_ntf`.

Fake player fields (`_fake_match_player_body`):

```
1 camp (1 ally / 2 enemy)
2 pid (self = ACCOUNT_ID, bots = 520000100+pos)
3 robot (0 self, 1 bots)
4 nick
5 icon
6 sex=1, 7 rank=11, 8 status=1, 9 pos (1..10), 10 level
11 avatar_id, 12 vc_frame_id=0, 13 border_id, 14 vc_achie_id=0
15 ready_confirm, 16 stars=3, 17 rank_pos=35, 18 division_score=1125
20 repeated role ids (self: SHOW_ROLE_ID, 101, 105, 107, 109)
26 "offline-local" (self only)
```

Player 1 is self on camp 1; positions 2..5 are ally bots and 6..10 enemy
bots. Bot names: Astra, Borealis, Vesper, Rime, Kestrel, Taro, Lumen, Nyx,
Sable.

### Real dedicated-server handoff (optional, unused offline)

When `DIRSRV_BATTLE_HOST` is set:

- `2408 player_guide_battle_req → 2409 player_guide_battle_res` with
  `ai_host`, `ai_port`, `room_id`, `token`.
- `3001 match_join_req → 3002/3007` and `3005/3006` with the configured
  `BATTLE_HOST:PORT`, token and room instead of the offline fake queue.
- The Lua override only intercepts `data.ip == "offline"`/`"local"`; a real
  host uses the stock dedicated-server transfer path.

## Chat

- `11350 chat_group_ntf` pushes default channels at login:
  - world `10000101`
  - region `70000601`
  - language `91000201`
  - plus additional world/region/language channels (5 world, 6 region,
    9 language total).
- History seeded for World/Region/English (`91000201`); migration seeds
  `91000201` for older saves.
- `11353 chat_group_req` returns groups; `11355 send_chat_req` returns
  `11356 send_chat_res` and its own echo `11357 chat_msg_ntf` (also delivered
  via polling). The per-connection poll cursor advances on send so the next
  `11359 chat_msgs_req` does not duplicate the sender's own message.
- `11351` early group request returns only the World group.
- Lua overrides (`WorldChatProxy.lua`, `ChatChannelPageMobileMediator.lua`)
  add region/language fallbacks and lazy history maps; details in
  [`CLIENT_PATCHES.md`](CLIENT_PATCHES.md).

## Economy / progression / collections (message IDs)

| Area | Requests / pushes handled |
| --- | --- |
| Player & identity | `2063/2064`, `2406/2407`, `5067/5068` rename card; pushes `2060`, `6200`, `6801` |
| Settings & birthday | `2062`, `2067/2068`, `2069/2070`, `2302/2303`, `2304/2305`, `12883/12884`, `12886/12887` |
| Unlocks | `2076` roles, `2084` role skins, `2097` voices (chunked), `5051` bag/items/weapons, `6840` head icons, `13601/13602` chat bubbles, `6403` vcard badges |
| Customization | `6800/6801`, `6802/6803`, `6804/6805`, `6806/6807`, `6808/6809`, `6812/6813`, `6814/6815`, `6816/6817`, `6818/6819`, `6820/6821`, `6824/6825`, `6826/6827`, `6828/6829`, `6842/6843`, `6852/6853`, `6401/6402` |
| Loadout / prepare | `6101` sync, `6102` ntf, `2090/2091`, `2122/2123`, `6103/6104`, `6117`, `6120`, `2085`, `6105/6106`, `6140/6141`, `6142/6143`, `2101/2102`, `2103/2104`, `2105/2106`, `2107/2108`, `2150/2151`, `2152/2153` |
| Salon / OATH | `7996` player info, `7997/7999`, `8002 salon_roles_ntf`, `8003` settings merge, `7406` favorability tasks |
| Mail | `11211` inbox sync, `11201/11203/11205/11207/11209` read/take/delete; seeded 14 "Oath Letter" mails `900001..900014` |
| Store | `11518/11519` goods config, `11528` hot list, `11520/11545/11549/11601` limits/search/cfg, `11503/11504` buy; Bablo (currency type 3, attr 5) |
| Tasks / events / battle pass | `12001/12002/12005`, `7801/7802`, `7803/7804`, `7807/7808`, `7809/7810`, `7400/7403/7405/7406/7410/7421/7423`, `3100/3102` |
| Inventory / bag | `5051/5052`, `5053/5054` use, `5055/5056` sell, `5071/5072`, `5076/5077` gift boxes |
| Rankings | `7100/7101`, `7102/7103`, `6852/6853`; 100 deterministic honor rows, self at 35 |
| Badge / proficiency | `6900/6901`, `3100/3102`, `7406` |
| Lottery (Reconstruction) | `11910` config ntf, `11907` info ntf, `11901/11902`, `11903/11904`, `11905/11906`, `11908/11909`, `11911/11912`, `11913/11914`, `11915/11916` |
| Heartbeat | `1001/1002` returns device epoch time so lobby clock and time-gated features follow device time |
| Career / rank | `6051` rankinfo sync, `6800` career info, `7100` standings list, `7102` standings detail |

Broadly, `dirsrv.py` has explicit handlers for these plus the schema-aware
fallback. See [`SERVER.md`](SERVER.md) for implementation details and
[`FEATURES.md`](FEATURES.md) for what was actually verified in-game.
