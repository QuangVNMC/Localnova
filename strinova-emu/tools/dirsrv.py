#!/usr/bin/env python3
"""Minimal Strinova dir-server emulator.

Wire format (observed):
  [u8 total_len][u24be seq][u32le msg_id][u32le result][protobuf body]

Message IDs (from LuaProto/ProtoEnumDefine.lua):
  1001 NID_HEARTBEAT_REQ    1002 NID_HEARTBEAT_RES
  2001 NID_GET_TOKEN_REQ    2002 NID_GET_TOKEN_RES
  2003 NID_GET_LOBBY_INFO_REQ 2004 NID_GET_LOBBY_INFO_RES

get_token_req  { open_id:1 string, device_id:2 enum }
get_token_res  { code:1 uint32, lobby_access_token:2 string,
                 lobby_addr:3 server_addr, ping_list:4 repeated server_addr,
                 api_addr:5 string, gr_addr:6 grome_link_server_addr }
server_addr    { host:1 string, ip:2 string, port:3 uint32,
                 cluster_id:4 uint32, cluster_name:5 string }

Environment:
  DIRSRV_SCHEMA=0        disable schema-aware generic replies (default on)
  DIRSRV_BATTLE_HOST=..  enable 2408/2409 + 3001/3002/3005/3006 handoff
  DIRSRV_BATTLE_PORT=..  battle server port (default 7777)
  DIRSRV_BATTLE_TOKEN=.. uint64 token handed to the client (default 1)
  DIRSRV_BATTLE_ROOM=..  room id (default 1)

Tutorial completion (see tools/tutorial_state.py):
  TUTORIAL_GATE=0        disable the tutorial confirmation gate
  TUTORIAL_GATE_ENTRY=1  also park team_enter_practice_req (4043)
  TUTORIAL_GATE_LEAVE=1  park the tutorial-finished reply (default on)
  TUTORIAL_GATE_TIMEOUT=..  seconds before auto-releasing a gate (0 = never)
  TUTORIAL_TRAIN_TYPES=3 comma-separated GuideBattle ids (default NOOB)
  TUTORIAL_STATE=..      JSON state file (default work/tmp/tutorial_state.json)
  TUTORIAL_CONFIRM=..    one-shot answer file (done / play)

Player profile (see tools/player_state.py):
  PLAYER_STATE=..        JSON state file (default work/tmp/player_state.json)

The client's post-intro PlayerNamePage sends player_rename_req (2406) when a
profile already exists (player_create_req 2063 on a fresh account).  Both are
answered and the chosen nickname is persisted, otherwise the naming page never
closes and the new-player guide never advances.
"""
import socket
import struct
import threading
import time
import binascii
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tutorial_state as tut
import player_state as player
import unlocks_data as unlocks

HOST = "0.0.0.0"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 11001
_DEFAULT_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "work", "tmp", "dirsrv.log")
LOG = sys.argv[2] if len(sys.argv) > 2 else _DEFAULT_LOG
OVERRIDE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "responses.json")
LOBBY_HOST = "127.0.0.1"
LOBBY_PORT = int(sys.argv[3]) if len(sys.argv) > 3 else 11002
TOKEN = "local-lobby-token-0000000000000000"

# Optional battle handoff. When DIRSRV_BATTLE_HOST is set, the emulator
# answers the tutorial (2408) and matchmaking (3001) requests with a
# reachable UE4 server address. No battle server is shipped here; without
# this env var the requests fall through to the generic `code=0` reply.
BATTLE_HOST = os.environ.get("DIRSRV_BATTLE_HOST", "")
BATTLE_PORT = int(os.environ.get("DIRSRV_BATTLE_PORT", "7777"))
BATTLE_TOKEN = int(os.environ.get("DIRSRV_BATTLE_TOKEN", "1"))
BATTLE_ROOM = int(os.environ.get("DIRSRV_BATTLE_ROOM", "1"))

# Offline fake matchmaking: after match_join_req, wait FAKE_QUEUE_SECONDS,
# emit match_complete_ntf with a 10-player bot lobby, then after the client's
# ready_confirm_req send enter_battle_ntf with ip="offline"; the offline Lua
# override in pakchunk1 opens the selected map locally instead of connecting
# to a dedicated server.
FAKE_QUEUE = os.environ.get("DIRSRV_FAKE_QUEUE", "1") != "0"
FAKE_QUEUE_SECONDS = float(os.environ.get("DIRSRV_FAKE_QUEUE_SECONDS", "3"))
FAKE_QUEUE_READY_SECONDS = int(os.environ.get("DIRSRV_FAKE_QUEUE_READY_SECONDS", "15"))
FAKE_QUEUE_ENTER_DELAY = float(os.environ.get("DIRSRV_FAKE_QUEUE_ENTER_DELAY", "0.8"))

# Tutorial completion gate / persistent save.
GATE_ENABLED = os.environ.get("TUTORIAL_GATE", "0") != "0"
GATE_ENTRY = os.environ.get("TUTORIAL_GATE_ENTRY", "0") != "0"
GATE_LEAVE = os.environ.get("TUTORIAL_GATE_LEAVE", "1") != "0"
# Normally the tutorial-finished signal (4046 / 2410) persists completion
# automatically. Set TUTORIAL_AUTOCOMPLETE=0 to only use the manual gate.
AUTO_TUTORIAL_COMPLETE = os.environ.get("TUTORIAL_AUTOCOMPLETE", "1") != "0"
# For a fresh profile, skip the intro/tutorial match and open PlayerNamePage
# directly (new-player guide step 2).  Set TUTORIAL_SKIP_TO_NAMING=0 to start
# the guide from step 1 instead.
SKIP_TO_NAMING = os.environ.get("TUTORIAL_SKIP_TO_NAMING", "1") != "0"
# Step 1 means "step 1 already done": NewPlayerGuideProxy:GetNextStep()
# advances to step 2 (PlayerNamePage) when it reads this value from the
# native guide subsystem.  Step 2 here makes GetNextStep() return DONE (-2)
# and skips the naming page entirely.
GUIDE_NAMING_STEP = int(os.environ.get("GUIDE_NAMING_STEP", "1"))
# The client's Lua NewPlayerGuideProxy caches GetPlayerGuideCurStep() once,
# very early during login processing -- before sync pushes sent *after*
# login_res are handled.  Send the guide notification ahead of login_res so
# the native data center already holds the server state when Lua reads it.
EARLY_GUIDE_PUSH = os.environ.get("TUTORIAL_EARLY_GUIDE_PUSH", "1") != "0"
GATE_TIMEOUT = float(os.environ.get("TUTORIAL_GATE_TIMEOUT", "0") or 0)
try:
    TUTORIAL_TRAIN_TYPES = {
        int(x) for x in os.environ.get("TUTORIAL_TRAIN_TYPES", "3").split(",")
        if x.strip()
    }
except ValueError:
    TUTORIAL_TRAIN_TYPES = {3}
NOOB_GUIDE_BATTLE = 3

_lock = threading.Lock()


class LockedConn:
    """Wrap a socket so main-loop and gate threads never interleave frames."""

    def __init__(self, conn):
        self._conn = conn
        self._send_lock = threading.Lock()

    def sendall(self, data):
        with self._send_lock:
            return self._conn.sendall(data)

    def __getattr__(self, name):
        return getattr(self._conn, name)


def _parse_varints(body):
    out = {}
    try:
        for num, wt, value in pb_parse(body):
            if wt == 0:
                out[num] = value
    except Exception:
        pass
    return out


def guide_steps_completed():
    """`player_guide_info` body with the current new-player guide state.

    ``guide_steps`` is indexed by ``EGUIDE_TYPE`` (CREATE=1, BOMB=2, END=3).
    CREATE carries the *step number* of the new-player guide, not a boolean:
    the native ``UPMNewPlayerGuideSubsystem`` maps value 8 to
    ``ENewPlayerGuideSpecialStep.DONE_STEP``.  Sending 1 here makes the
    client replay guide step 1 (the intro sequencer) on every login; step 2
    is ``OpenUIPage PlayerNamePage`` in DT_Guide_NewPlayerGuide.
    """
    steps = b""
    if tut.is_completed():
        steps = f_varint(1, 8)   # CREATE -> DONE_STEP
        steps += f_varint(1, 1)  # BOMB -> finished
        steps += f_varint(1, 1)  # END -> finished
    elif SKIP_TO_NAMING:
        # Go straight to the naming page (step 2), skipping the intro.
        # Keep the full three-slot list (CREATE, BOMB, END) as the native
        # subsystem expects the array indexed by EGUIDE_TYPE.
        steps = f_varint(1, GUIDE_NAMING_STEP)
        steps += f_varint(1, 1)  # BOMB -> finished
        steps += f_varint(1, 1)  # END -> finished
    return steps


def guide_info_body():
    return f_msg(2, guide_steps_completed())


def push_tutorial_state(conn, seq):
    """Tell the client (and the Lua shim) that the tutorial is done."""
    if not tut.is_completed():
        return
    try:
        conn.sendall(build(2403, seq, guide_info_body()))
        log("  tx PUSH 2403 player_guide_info_ntf (tutorial complete)")
        conn.sendall(build(2416, seq, f_varint(1, 2)))
        log("  tx PUSH 2416 player_train_flag_ntf train=2")
    except Exception as exc:
        log("  tutorial state push error %r" % (exc,))


def guide_ticker(conn, seq, ctx=None, seconds=240.0, interval=5.0):
    """Repeat the completed guide state after login.

    The post-intro PlayerNamePage (guide step 2) can open *after* the initial
    login pushes, and it has no client-side timeout.  The apartment state
    machine re-reads the native guide step when it starts, and on a fresh
    process that read can happen well after login.  Keep re-sending 2403/2416
    for the whole window: a single early ack is NOT proof that the state
    machine has already consumed DONE_STEP (stopping early made the tutorial
    replay after a restart).
    """
    deadline = time.time() + seconds
    while time.time() < deadline and (tut.is_completed() or SKIP_TO_NAMING):
        try:
            conn.sendall(build(2403, seq, guide_info_body()))
            if tut.is_completed():
                log("  tx TICK 2403 player_guide_info_ntf (CREATE=8)")
            else:
                log("  tx TICK 2403 player_guide_info_ntf (CREATE=%d naming)"
                    % GUIDE_NAMING_STEP)
            conn.sendall(build(2416, seq, f_varint(1, 2)))
        except Exception:
            return
        time.sleep(interval)


def attr_ticker(conn, seq, seconds=120.0, interval=5.0):
    """Re-send level/currency while the lobby UI is being constructed.

    The navigation bar opens well after login, and ``UpdatePlayerInfo`` bails
    out while ``BattlePassProxy`` is still missing, so the single sync sent
    right after 2052 can leave the avatar level at the widget default (0).
    Repeating the packet re-runs ``OnResPlayerAttrSync`` -> ``UpdatePlayerInfo``
    until the UI exists, and keeps the currencies correct too.
    """
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            conn.sendall(build(6200, seq, attribute_sync_body()))
        except Exception:
            return
        time.sleep(interval)


def _gate_pending(conn, seq, resp_id, resp_body, label):
    """Park a reply until the operator confirms/continues.

    The main connection loop keeps running (heartbeats are still answered);
    a worker thread watches the one-shot answer file and then sends the held
    reply.  `done` persists completion; `play` only releases the gate.
    """
    tut.set_gate(label, resp_id=resp_id, seq=seq)
    log("=" * 66)
    log("TUTORIAL GATE: %s" % label)
    log("  the client is parked and will not continue on its own.")
    log("  save completion + skip next time:  python3 tools/tutorial_state.py done")
    log("  continue WITHOUT saving         :  python3 tools/tutorial_state.py play")
    log("  or write:  done  > %s" % tut.confirm_path())
    log("=" * 66)

    def worker():
        started = time.time()
        while True:
            token = tut.take_confirm()
            if token:
                if token in tut.DONE_WORDS:
                    tut.mark_completed("gate:%s" % label)
                    log("TUTORIAL GATE: %r -> marked COMPLETE" % token)
                    push_tutorial_state(conn, seq)
                elif token in tut.PLAY_WORDS:
                    log("TUTORIAL GATE: %r -> continue (not saved)" % token)
                else:
                    log("TUTORIAL GATE: unknown answer %r (use done/play)"
                        % token)
                    continue
                tut.clear_gate()
                try:
                    conn.sendall(build(resp_id, seq, resp_body))
                    log("  gate released -> tx %d" % resp_id)
                except Exception as exc:
                    log("  gate reply error %r" % (exc,))
                return
            if GATE_TIMEOUT and time.time() - started > GATE_TIMEOUT:
                log("TUTORIAL GATE: timeout -> releasing")
                tut.clear_gate()
                try:
                    conn.sendall(build(resp_id, seq, resp_body))
                except Exception as exc:
                    log("  gate reply error %r" % (exc,))
                return
            time.sleep(0.5)

    threading.Thread(target=worker, daemon=True).start()



def log(msg):
    line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
    with _lock:
        print(line, flush=True)
        with open(LOG, "a") as f:
            f.write(line + "\n")


_override_cache = {"mtime": None, "data": {}}


def overrides(msg_id):
    """Hot-reloadable canned response for msg_id (responses.json).

    Value can be a bare hex body string, or a dict:
      {"res": 12002, "body": "0800", "result": 0}
    The file is re-read whenever its mtime changes, so responses can be
    tuned without restarting the server (which would drop the client).
    """
    try:
        st = os.stat(OVERRIDE_PATH)
    except OSError:
        return None
    if st.st_mtime != _override_cache["mtime"]:
        try:
            with open(OVERRIDE_PATH) as f:
                data = json.load(f)
            norm = {}
            for k, v in data.items():
                try:
                    mid = int(k)
                except (TypeError, ValueError):
                    continue
                if isinstance(v, str):
                    norm[mid] = {"body": v}
                elif isinstance(v, dict):
                    norm[mid] = v
            _override_cache["data"] = norm
            _override_cache["mtime"] = st.st_mtime
            log("overrides loaded: %d entries" % len(norm))
        except Exception as e:
            log("override load error %r" % (e,))
    return _override_cache["data"].get(msg_id)


# ---------------- protobuf helpers ----------------
def varint(v):
    out = bytearray()
    v &= (1 << 64) - 1
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def f_varint(num, v):
    return varint(num << 3) + varint(v)


def f_str(num, s):
    if isinstance(s, str):
        s = s.encode()
    return varint((num << 3) | 2) + varint(len(s)) + s


def f_msg(num, body):
    return varint((num << 3) | 2) + varint(len(body)) + body


def f_float(num, value):
    """Encode a protobuf float field (wire type 5, little-endian IEEE754)."""
    return varint((num << 3) | 5) + struct.pack("<f", float(value))


def read_varint(buf, i):
    shift = 0
    val = 0
    while i < len(buf):
        b = buf[i]
        i += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, i
        shift += 7
    raise ValueError("truncated varint")


def pb_parse(buf):
    """Return list of (field_number, wire_type, value)."""
    out = []
    i = 0
    while i < len(buf):
        key, i = read_varint(buf, i)
        num, wt = key >> 3, key & 7
        if wt == 0:
            v, i = read_varint(buf, i)
        elif wt == 2:
            ln, i = read_varint(buf, i)
            v = buf[i:i + ln]
            i += ln
        elif wt == 5:
            v = buf[i:i + 4]
            i += 4
        elif wt == 1:
            v = buf[i:i + 8]
            i += 8
        else:
            raise ValueError("wire type %d" % wt)
        out.append((num, wt, v))
    return out


def pb_str(body, num):
    for n, wt, v in pb_parse(body):
        if n == num and wt == 2:
            return v.decode("utf-8", "replace")
    return None


# ---------------- schema-aware defaults ----------------
# Optional integration with the reverse-engineering catalog. When the
# generated protocol tree is available we can answer every known command
# with a correctly typed body instead of a bare `code=0`. Set
# DIRSRV_SCHEMA=0 to fall back to the old behaviour.
_HERE = os.path.dirname(os.path.abspath(__file__))
_CATALOG_PATHS = [
    os.path.join(_HERE, "..", "..", "re", "proto", "catalog.json"),
    os.path.join(_HERE, "..", "work", "catalog.json"),
]
_USAGE_PATHS = [
    os.path.join(_HERE, "..", "..", "re", "proto", "usage.json"),
    os.path.join(_HERE, "..", "work", "usage.json"),
]
SCHEMA_ENABLED = os.environ.get("DIRSRV_SCHEMA", "1") != "0"
_schema = {"entries": None, "types": None, "handlers": None}


def _load_json(paths):
    for path in paths:
        try:
            with open(path) as fh:
                return json.load(fh)
        except OSError:
            continue
    return None


def catalog():
    """command id -> catalog entry (empty dict if none available)."""
    if _schema["entries"] is None:
        data = _load_json(_CATALOG_PATHS)
        entries = {}
        names = {}
        types = {}
        if data:
            for entry in data.get("entries", []):
                entries[entry["id"]] = entry
                names[entry["id"]] = entry.get("nid") or entry.get("message")
                types.setdefault(entry["message"], entry.get("fields", []))
            for msg in data.get("unbound_messages", []):
                types.setdefault(msg.get("lua_name"), msg.get("fields", []))
            for msg in data.get("uncovered_ids", []):
                names[msg["id"]] = msg.get("nid")
        _schema["entries"] = entries
        _schema["names"] = names
        _schema["types"] = types
    return _schema["entries"]


def type_fields(name):
    catalog()
    return (_schema["types"] or {}).get(name, [])


def handler_fields():
    """response id -> set of field names the Lua handler actually reads."""
    if _schema["handlers"] is None:
        data = _load_json(_USAGE_PATHS)
        handlers = {}
        if data:
            for value in data.values():
                names = set()
                for fields in (value.get("handler_fields") or {}).values():
                    names.update(fields)
                if names:
                    handlers[value["id"]] = names
        _schema["handlers"] = handlers
    return _schema["handlers"]


def _scalar_default(field_type):
    if field_type in ("string", "bytes"):
        return b""
    return 0


def _encode_scalar(number, field_type, value):
    if field_type in ("string", "bytes"):
        return f_str(number, value)
    return f_varint(number, value)


def _message_default(type_name, depth=1, wanted=frozenset()):
    """Serialise a minimal valid message for `type_name`.

    Only `code`/`is_end` and the explicitly requested fields are emitted;
    nested messages are present but empty unless the caller asks for a
    deeper fill.
    """
    body = b""
    for field in type_fields(type_name):
        name = field.get("name", "")
        label = field.get("label", "")
        number = field["number"]
        if label == "LABEL_REPEATED":
            continue
        if name == "code":
            body += f_varint(number, 0)
        elif name == "is_end":
            body += f_varint(number, 1)
        elif name not in wanted:
            continue
        elif field.get("kind") == "message":
            nested = _message_default(field["type"], depth - 1) if depth > 0 else b""
            body += f_msg(number, nested)
        else:
            body += _encode_scalar(number, field["type"],
                                   _scalar_default(field["type"]))
    return body


def schema_body(res_id):
    """Type-correct default response body for a command id.

    Only fields the Lua handler reads are filled (plus `code` and
    `is_end`), so unknown fields keep their proto3 defaults and we do not
    accidentally assert data we do not have.
    """
    entry = catalog().get(res_id)
    if entry is None:
        return f_varint(1, 0)
    wanted = handler_fields().get(res_id) or frozenset()
    body = b""
    for field in entry.get("fields", []):
        name = field.get("name", "")
        label = field.get("label", "")
        number = field["number"]
        if label == "LABEL_REPEATED":
            continue
        if name == "code":
            body += f_varint(number, 0)
        elif name == "is_end":
            body += f_varint(number, 1)
        elif name in wanted:
            if field.get("kind") == "message":
                body += f_msg(number, _message_default(field["type"], 1))
            else:
                body += _encode_scalar(number, field["type"],
                                       _scalar_default(field["type"]))
    return body


def response_id(msg_id):
    """Resolve the response id for a request from the catalog."""
    if msg_id in REQ2RES:
        return REQ2RES[msg_id]
    entry = catalog().get(msg_id)
    if entry and entry.get("response_id"):
        return entry["response_id"]
    return None


def msg_name(msg_id):
    if msg_id in MSG_NAMES:
        return MSG_NAMES[msg_id]
    catalog()
    name = (_schema["names"] or {}).get(msg_id)
    if name:
        return name
    return "?"


# ---------------- framing ----------------
def build(msg_id, seq, body, result=0):
    # [u16le total][u16be seq][u32le msg_id][u32le result][body]
    total = 12 + len(body)
    if total > 0xFFFF:
        raise ValueError("message too long")
    return ((total & 0xFFFF).to_bytes(2, "little")
            + (seq & 0xFFFF).to_bytes(2, "big")
            + msg_id.to_bytes(4, "little")
            + result.to_bytes(4, "little")
            + body)


def parse(data):
    if len(data) < 12:
        return None
    total = int.from_bytes(data[0:2], "little")
    if total < 12 or total > len(data):
        return None
    seq = int.from_bytes(data[2:4], "big")
    msg_id = int.from_bytes(data[4:8], "little")
    result = int.from_bytes(data[8:12], "little")
    body = data[12:total]
    return total, seq, msg_id, result, body


# ---------------- responses ----------------
def server_addr(host, ip, port, cluster_id=1, cluster_name="local"):
    return (f_str(1, host)
            + f_str(2, ip)
            + f_varint(3, port)
            + f_varint(4, cluster_id)
            + f_str(5, cluster_name))


def get_token_res(open_id):
    body = f_varint(1, 0)  # code = success
    body += f_str(2, TOKEN)
    body += f_msg(3, server_addr(LOBBY_HOST, LOBBY_HOST, LOBBY_PORT))
    # api_addr / gr_addr intentionally omitted
    return body


ACCOUNT_ID = 4007305471  # MSDK playerId of the test account

# Test profile.  The lobby reads the player's level and currencies from
# attribute_sync_ntf (6200), NOT from login_res.player, so both are set here
# and the sync is pushed after every login.  Attribute ids come from
# GlobalEnumDefine.PlayerAttributeType:
#   3 = emEXP, 4 = emLevel, 5 = emCrystal, 9 = emIdeal,
#   12 = emWeaponScrap, 13 = emRoleScrap
PLAYER_LEVEL = int(os.environ.get("PLAYER_LEVEL", "67"))
PLAYER_CURRENCY = int(os.environ.get("PLAYER_CURRENCY", "69420"))
# Cumulative EXP through level 66 is 433800 and level 67 adds 10000
# (PaperMan/CSV/PlayerLevel.json), so 440000 shows 6200/10000 at level 67.
PLAYER_EXP = int(os.environ.get("PLAYER_EXP", "440000"))

CURRENCY_ATTR_IDS = (5, 9, 12, 13)
# Currency item ids (ItemIdInterval type 1 / Currency.json) awarded by tasks,
# mail and boxes -> PlayerAttributeType attrs used by attribute_sync_ntf.
#  2 Dream Tokens -> emIdeal(9)      3 Bablo Crystals -> emCrystal(5)
#  4 Exploration Point -> emExplore(10)  6 Basestrings -> emRoleScrap(13)
#  8 Strinovium Tokens -> emRankIdeal(164)
CURRENCY_ITEM_ATTR = {2: 9, 3: 5, 4: 10, 6: 13, 8: 164}
CURRENCY_EXTRA_ITEMS = (7, 9)  # affinity / badge value (stored, no attr)


def _currency_defaults():
    explore = int((getattr(unlocks, "SEASON_EXPLORE", {}) or {}).get(
        SEASON_LEVEL, 0))
    vals = {str(a): PLAYER_CURRENCY for a in (5, 9, 12, 13, 164)}
    vals["10"] = explore
    for iid in CURRENCY_EXTRA_ITEMS:
        vals["item_%d" % iid] = 0
    return vals


def _currency_adjust_key(key, delta):
    key = str(key)
    def mutate(data):
        if not isinstance(data, dict):
            data = {}
        defaults = _currency_defaults()
        for k, v in defaults.items():
            if k not in data or not isinstance(data.get(k), (int, float)):
                data[k] = v
        cur = int(data.get(key, defaults.get(key, 0)) or 0)
        data[key] = max(0, cur + int(delta))
        return data
    return player.update_section("currency", mutate, {})


def currency_state():
    raw = player.section("currency", {})
    if not isinstance(raw, dict):
        raw = {}
    defaults = _currency_defaults()
    need_init = False
    for k, v in defaults.items():
        if k not in raw or not isinstance(raw.get(k), (int, float)):
            need_init = True
            break
    if not need_init:
        return raw
    def mutate(data):
        if not isinstance(data, dict):
            data = {}
        for k, v in defaults.items():
            if k not in data or not isinstance(data.get(k), (int, float)):
                data[k] = v
        return data
    return player.update_section("currency", mutate, {})


def currency_balance(attr_id):
    st = currency_state()
    try:
        return max(0, int(st.get(str(int(attr_id)), 0) or 0))
    except (TypeError, ValueError):
        return 0


# ---- persistent inventory item counts --------------------------------------
_BAG_INITIAL_BY_ID = {int(iid): int(itype)
                      for itype, iid in getattr(unlocks, "INVENTORY_ITEMS", [])}

# Account EXP / level persistence (5000 EXP cards).
def player_stats_state():
    raw = player.section("player_stats", {})
    return raw if isinstance(raw, dict) else {}


def player_exp_value():
    raw = player_stats_state()
    try:
        return max(0, int(raw.get("exp", PLAYER_EXP)))
    except (TypeError, ValueError):
        return PLAYER_EXP


def player_level_value():
    exp = player_exp_value()
    levels = getattr(unlocks, "PLAYER_LEVELS", []) or []
    last = 1
    for lv, threshold in levels:
        try:
            lv_i, th_i = int(lv), int(threshold)
        except (TypeError, ValueError):
            continue
        if exp < th_i:
            return max(1, lv_i)
        last = lv_i
    return max(1, last)


def add_player_exp(delta):
    new_exp = max(0, player_exp_value() + int(delta))
    def mutate(data):
        if not isinstance(data, dict):
            data = {}
        data["exp"] = new_exp
        return data
    player.update_section("player_stats", mutate, {})
    return new_exp


def _bag_counts():
    raw = player.section("bag", {})
    counts = raw.get("counts") if isinstance(raw, dict) else None
    return counts if isinstance(counts, dict) else {}


def bag_item_type(item_id):
    iid = int(item_id)
    if iid in _BAG_INITIAL_BY_ID:
        return _BAG_INITIAL_BY_ID[iid]
    try:
        return int(getattr(unlocks, "ITEM_TYPES", {}).get(iid, 0))
    except (TypeError, ValueError):
        return 0


def bag_item_count(item_id):
    iid = int(item_id)
    if iid == int(globals().get("LOTTERY_TICKET_ITEM_ID", 40001)):
        return player.lottery_tickets()
    counts = _bag_counts()
    key = str(iid)
    if key in counts:
        try:
            return max(0, int(counts[key]))
        except (TypeError, ValueError):
            pass
    if iid in _BAG_INITIAL_BY_ID:
        return UNLOCK_ITEM_COUNT
    return 0


def bag_set_count(item_id, count):
    iid = int(item_id)
    count = max(0, int(count))
    if iid == int(globals().get("LOTTERY_TICKET_ITEM_ID", 40001)):
        player.lottery_set_tickets(count)
        return count
    def mutate(data):
        if not isinstance(data, dict):
            data = {}
        counts = data.get("counts")
        if not isinstance(counts, dict):
            counts = {}
        counts[str(iid)] = count
        data["counts"] = counts
        return data
    player.update_section("bag", mutate, {})
    return count


def _aggregate_item_pairs(items):
    totals = {}
    order = []
    for entry in items or []:
        try:
            iid, cnt = int(entry[0]), int(entry[1])
        except (TypeError, ValueError, IndexError):
            continue
        if iid <= 0 or cnt <= 0:
            continue
        if iid not in totals:
            totals[iid] = 0
            order.append(iid)
        totals[iid] += cnt
    return [(iid, totals[iid]) for iid in order]


def grant_items(items):
    """Grant reward items; returns (changed_bag_ids, changed_attrs, obtained).

    ``obtained`` is the aggregated [(item_id, count)] list for obtain_data.
    Bag items / lottery tickets update persisted counts; currencies update
    player attributes; collectibles are already owned by the test profile.
    """
    totals = _aggregate_item_pairs(items)
    changed_items = []
    changed_attrs = set()
    for iid, cnt in totals:
        if iid in CURRENCY_ITEM_ATTR:
            attr = CURRENCY_ITEM_ATTR[iid]
            _currency_adjust_key(attr, cnt)
            changed_attrs.add(attr)
        elif iid in CURRENCY_EXTRA_ITEMS:
            _currency_adjust_key("item_%d" % iid, cnt)
        elif bag_item_type(iid) > 0:
            bag_set_count(iid, bag_item_count(iid) + cnt)
            changed_items.append(iid)
    return sorted(set(changed_items)), sorted(changed_attrs), totals

# "Everything unlocked by default".  The ID tables are generated from the
# decompiled CSVs by tools/gen_unlocks.py.  Set UNLOCK_ALL=0 to restore the
# original behaviour (only the default character/skin owned).
UNLOCK_ALL = os.environ.get("UNLOCK_ALL", "1") != "0"
UNLOCK_OBTAIN_TIME = 1700000000
UNLOCK_ITEM_COUNT = int(os.environ.get("UNLOCK_ITEM_COUNT", "10000"))
# Battle-pass season level shown in the lobby ("SEASON Lv.x").
SEASON_ID = int(os.environ.get("SEASON_ID", "2"))
# BattlePassPrize.json (season 2) has 110 levels; 110 is the maximum.
SEASON_LEVEL = int(os.environ.get("SEASON_LEVEL", "110"))
# Character shown in the apartment / main menu and on the career page.
# 146 = Celestia (HuiXing); the default dorm / apartment resident.
SHOW_ROLE_ID = int(os.environ.get("SHOW_ROLE_ID", "146"))
# Oath / promise (Apartment) quest + level. Level 10 is the max in
# RoleFavorability.json; 11000 is its FExp. Task 40008 is Celestia's (146)
# level-10 promise mission (RoleFavorabilityMission.json).
OATH_LEVEL = int(os.environ.get("OATH_LEVEL", "10"))
OATH_INTIMACY = int(os.environ.get("OATH_INTIMACY", "11000"))
OATH_TASK_ID = int(os.environ.get("OATH_TASK_ID", "40008"))
OATH_TASK_TARGET = int(os.environ.get("OATH_TASK_TARGET", "10000"))

# Custom room / training ground state.  A positive team id and a self-led
# member list are required for the client to open the room page.
ROOM_TEAM_ID = int(os.environ.get("ROOM_TEAM_ID", "9000000001"))
ROOM_CODE = int(os.environ.get("ROOM_CODE", "123456"))
ROOM_STATE = {"team_id": ROOM_TEAM_ID, "room_code": ROOM_CODE,
              "mode": 3, "map_id": 1, "comb_mode": 0}

# Live equipped loadout.  Seeded with each role's defaults, then updated by
# the skin/weapon APPLY requests and persisted in player_state so a later
# re-login, 6101 push or dirsrv restart restores what the player selected in
# the Agents screen.
#
# EWeaponSlotTypes: Primary=1, Secondary=2, Fist=3, Grenade_1=4, Grenade_2=5.
# The client stores `role_prepare_data.weapons` as a dense Lua array and uses
# the ARRAY INDEX as the slot type (EquipRoomUpdateWeaponEquipSoltCmd compares
# `index == UE4.EWeaponSlotTypes.*`).  All five DefaultWeapon1..5 entries must
# therefore be sent in order, including the fist/melee slot 3; otherwise the
# grenades shift to indices 3/4 and the Grenade_2 widget stays unset (the
# huge white box in the Agents panel).
WEAPON_SLOT_TYPES = (1, 2, 3, 4, 5)


def default_equipped_skins():
    return {rid: sid for rid, sid in unlocks.ROLES}


def default_equipped_weapons():
    return {rid: {slot: wid for slot, wid in zip(WEAPON_SLOT_TYPES, wids)}
            for rid, wids in unlocks.ROLE_LOADOUTS}


def equipped_skins():
    out = default_equipped_skins()
    out.update(player.equipped_skins())
    return out


def equipped_weapons():
    out = default_equipped_weapons()
    for rid, slots in player.equipped_weapons().items():
        out.setdefault(rid, {}).update(slots)
    return out


def role_skin_extra(skin_id):
    """Return persisted (advanced_skin_id, flutter_id) for a base skin."""
    entry = player.role_skin_extra().get(int(skin_id), {})
    return (int(entry.get("advanced_skin_id", 0) or 0),
            int(entry.get("flutter_id", 0) or 0))


def weapon_advanced_skin_map():
    return player.weapon_advanced_skin()


# ---- Agents quick chat / spray / emote loadout helpers --------------------
PERSONALITY_SLOT_COUNT = 8
DECAL_SLOT_COUNT = 3
COMM_SLOT_COUNT = 6
QUICK_VOICE_MODES = dict(getattr(unlocks, "QUICK_VOICE_MODES", {}) or {})


def personality_type_for_id(item_id):
    """Map a collectible id to ncmd_cs.EPersonalityType (proto enum)."""
    try:
        item_id = int(item_id or 0)
    except (TypeError, ValueError):
        return 0
    if 60000001 <= item_id <= 60999999:
        return 1  # PersonalityType_EMOTION
    if 21101001 <= item_id <= 21999999:
        return 2  # PersonalityType_ACTION
    if 30000001 <= item_id <= 30999999:
        return 3  # PersonalityType_DECAL
    return 0


def default_role_communications(rid):
    return [{"id": int(vid), "type": 2}
            for vid in unlocks.COMM_VOICES.get(int(rid), [])[:COMM_SLOT_COUNT]]


def get_role_communications(rid):
    saved = player.role_communications().get(int(rid))
    if saved is not None:
        return [dict(entry) for entry in saved]
    return default_role_communications(rid)


def set_role_communications(rid, entries):
    entries = [{"id": int(e.get("id", 0) or 0),
                "type": int(e.get("type", 0) or 0)}
               for e in entries]
    player.set_role_communications(rid, entries)
    return entries


def default_role_decals(rid):
    default_id = int((getattr(unlocks, "DEFAULT_DECALS", []) or [0])[0])
    return {pos: {"uuid": default_id, "id": default_id}
            for pos in range(1, DECAL_SLOT_COUNT + 1)}


def get_role_decals(rid):
    out = default_role_decals(rid)
    saved = player.role_decals().get(int(rid), {})
    for pos, entry in saved.items():
        out[int(pos)] = {"uuid": int(entry.get("uuid", 0) or 0),
                         "id": int(entry.get("id", 0) or 0)}
    return out


def set_role_decals(rid, slots):
    player.set_role_decals(rid, slots)
    return slots


def default_role_personalities(rid):
    slots = [{"id": 0, "type": 0} for _ in range(PERSONALITY_SLOT_COUNT)]
    emotes = getattr(unlocks, "DEFAULT_EMOTES", []) or []
    decals = getattr(unlocks, "DEFAULT_DECALS", []) or []
    if emotes:
        slots[0] = {"id": int(emotes[0]), "type": 1}
    if decals:
        slots[1] = {"id": int(decals[0]), "type": 3}
    return slots


def get_role_personalities(rid):
    saved = player.role_personalities().get(int(rid))
    if saved is None:
        return default_role_personalities(rid)
    slots = [{"id": 0, "type": 0} for _ in range(PERSONALITY_SLOT_COUNT)]
    for i, entry in enumerate(saved[:PERSONALITY_SLOT_COUNT]):
        item_id = int(entry.get("id", 0) or 0)
        item_type = personality_type_for_id(item_id) or int(entry.get("type", 0) or 0)
        slots[i] = {"id": item_id, "type": item_type}
    return slots


def set_role_personalities(rid, slots):
    slots = [{"id": int(e.get("id", 0) or 0),
              "type": personality_type_for_id(int(e.get("id", 0) or 0))
                      or int(e.get("type", 0) or 0)}
             for e in slots[:PERSONALITY_SLOT_COUNT]]
    while len(slots) < PERSONALITY_SLOT_COUNT:
        slots.append({"id": 0, "type": 0})
    player.set_role_personalities(rid, slots)
    return slots


def update_role_personality(rid, index, item_id):
    slots = get_role_personalities(rid)
    if index < 1:
        return slots
    while len(slots) < index:
        slots.append({"id": 0, "type": 0})
    item_id = int(item_id or 0)
    slots[index - 1] = {"id": item_id, "type": personality_type_for_id(item_id)}
    return set_role_personalities(rid, slots)


def default_role_mb_communications(rid):
    return {int(mode): list(ids)
            for mode, ids in sorted(QUICK_VOICE_MODES.items())}


def get_role_mb_communications(rid):
    out = default_role_mb_communications(rid)
    saved = player.role_mb_communications().get(int(rid), {})
    for mode, ids in saved.items():
        out[int(mode)] = [int(v) for v in ids]
    if not out:
        out = {1: []}
    return out


def all_role_ids():
    return sorted({int(rid) for rid, _ in unlocks.ROLES})


def copy_role_personalities(src_rid):
    slots = get_role_personalities(src_rid)
    for rid in all_role_ids():
        set_role_personalities(rid, slots)


def copy_role_decals(src_rid):
    slots = get_role_decals(src_rid)
    for rid in all_role_ids():
        set_role_decals(rid, slots)


def copy_role_mb_communications(src_rid, mode):
    modes = get_role_mb_communications(src_rid)
    ids = list(modes.get(int(mode), []))
    for rid in all_role_ids():
        player.set_role_mb_communications(rid, int(mode), ids)


# ---- persisted profile customization (CUSTOM PERSONALIZATION / Player Chip)
DEFAULT_HEAD_ICON = 3010001       # HeadSculpture.csv default Head
DEFAULT_HEAD_FRAME = 3020001      # HeadSculpture.csv default Frame
DEFAULT_SHOWCASE_SKINS = (20146001, 20101001, 20105001, 20107001, 20108001)
DEFAULT_MODULES = ((4, 1), (5, 2), (2, 3), (1, 5), (3, 7))
DEFAULT_BATTLE_FIELDS = ((4, 1), (19, 2), (1, 3), (17, 4), (20, 5),
                         (21, 6), (22, 7))


def _positive_int(value, default):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def get_head_icon():
    return _positive_int(player.profile("icon", DEFAULT_HEAD_ICON),
                         DEFAULT_HEAD_ICON)


def get_head_frame():
    return _positive_int(player.profile("icon_frame", DEFAULT_HEAD_FRAME),
                         DEFAULT_HEAD_FRAME)


def get_avatar_id():
    try:
        value = int(player.profile("avatar_id", 0) or 0)
    except (TypeError, ValueError):
        value = 0
    return value if value >= 0 else 0


def get_border_id():
    try:
        value = int(player.profile("border_id", 0) or 0)
    except (TypeError, ValueError):
        value = 0
    return value if value >= 0 else 0


def get_sex():
    try:
        value = int(player.profile("sex", 1))
    except (TypeError, ValueError):
        value = 1
    return value if value in (0, 1, 2) else 1


def get_privacy_type():
    try:
        value = int(player.profile("privacy_type", 0) or 0)
    except (TypeError, ValueError):
        value = 0
    return value if value >= 0 else 0


def get_medals_hex():
    raw = player.profile("medals", [])
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if isinstance(item, str):
            try:
                bytes.fromhex(item)
            except ValueError:
                continue
            out.append(item.lower())
    return out


def medals_field_body(field_num=13):
    """Repeated medal_card_data field; placeholder id=0 when none equipped."""
    saved = get_medals_hex()
    if saved:
        return b"".join(f_msg(field_num, bytes.fromhex(h)) for h in saved)
    return f_msg(field_num, f_varint(1, 0))


def get_skin_list():
    raw = player.profile("skin_list", None)
    if isinstance(raw, list) and raw:
        out = []
        for value in raw:
            try:
                value = int(value)
            except (TypeError, ValueError):
                continue
            if value > 0:
                out.append(value)
        if out:
            return out
    return list(DEFAULT_SHOWCASE_SKINS)


def get_module_equips():
    raw = player.profile("module_list", None)
    if isinstance(raw, list) and raw:
        out = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            mid = _positive_int(item.get("module_id", item.get("moduleId")), 0)
            pos = _positive_int(item.get("pos"), 0)
            if mid and pos:
                out.append((mid, pos))
        if out:
            return out
    return list(DEFAULT_MODULES)


def get_battle_field_equips():
    raw = player.profile("battle_fields", None)
    if isinstance(raw, list) and raw:
        out = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            fid = _positive_int(item.get("show_field_type", item.get("field")), 0)
            pos = _positive_int(item.get("pos"), 0)
            if fid and pos:
                out.append((fid, pos))
        if out:
            return out
    return list(DEFAULT_BATTLE_FIELDS)


def get_role_module_tuple():
    raw = player.profile("role_module", None)
    if isinstance(raw, dict):
        rid = _positive_int(raw.get("role_id"), SHOW_ROLE_ID)
        skin = _positive_int(raw.get("role_skin_id"),
                             equipped_skins().get(rid, 20146001))
        weapon = _positive_int(raw.get("weapon_skin_id"),
                               equipped_weapons().get(rid, {}).get(1, 10101001))
        try:
            show = int(raw.get("profile_show_type", 0) or 0)
        except (TypeError, ValueError):
            show = 0
        return rid, skin, weapon, show
    return (SHOW_ROLE_ID,
            equipped_skins().get(SHOW_ROLE_ID, 20146001),
            equipped_weapons().get(SHOW_ROLE_ID, {}).get(1, 10101001),
            0)


def parse_repeated_ints(body, field_num):
    """Decode a repeated scalar field accepting packed and unpacked forms."""
    out = []
    for n, wt, v in pb_parse(body):
        if n != field_num:
            continue
        if wt == 2:
            i = 0
            while i < len(v):
                try:
                    value, i = read_varint(v, i)
                except Exception:
                    break
                out.append(value)
        elif wt == 0:
            out.append(v)
    return out


def parse_repeated_msgs(body, field_num):
    return [v for n, wt, v in pb_parse(body)
            if n == field_num and wt == 2]


def player_msg(nick=None):
    body = f_varint(1, ACCOUNT_ID)   # player_id
    body += f_str(2, nick or player.nick())  # nick
    body += f_varint(3, get_head_icon())  # icon
    body += f_varint(17, player_level_value())  # level
    # NOTE: the "Have you played Strinova on PC?" page (WhetherPlayPageMobile)
    # is opened by native login code before any server field is consulted;
    # changing is_today_first_login / player.time does not suppress it.
    # tap_login.sh dismisses it with the CONFIRM tap.
    body += f_varint(25, 1)          # is_today_first_login
    body += _repeated(24, player_settings_array())  # player settings
    body += f_varint(27, 7)          # platform_id (Android)
    return body


def player_sync_ntf_body():
    """player_sync_ntf (2060): self player entry with the current nickname."""
    return f_msg(1, f_varint(1, ACCOUNT_ID)
                 + f_str(2, player.nick())
                 + f_varint(3, get_head_icon())
                 + f_varint(17, player_level_value()))


def push_player_identity(conn, seq):
    """Refresh the client's displayed nickname right after create/rename.

    The name page can open minutes after login, when the 6200 attr ticker has
    already stopped; without a fresh push the in-game HUD/lobby keeps showing
    the old default "Player" until the next login.
    """
    try:
        conn.sendall(build(2060, seq, player_sync_ntf_body()))
        log("  tx PUSH 2060 player_sync_ntf nick=%r" % player.nick())
    except Exception as exc:
        log("  player identity 2060 push error %r" % (exc,))

    def worker():
        # Repeat 6200 a few times so the lobby/nav bar picks it up even if it
        # is still being constructed while the naming page closes.
        for delay in (0.0, 0.4, 1.0, 2.0):
            if delay:
                time.sleep(delay)
            try:
                conn.sendall(build(6200, seq, attribute_sync_body()))
                log("  tx PUSH 6200 attribute_sync_ntf nick=%r" % player.nick())
            except Exception:
                return

    threading.Thread(target=worker, daemon=True).start()


def mark_tutorial_complete(source):
    """Persist tutorial completion once; keep the original completion source."""
    if not tut.is_completed():
        tut.mark_completed(source)
        return True
    return False


def attribute_sync_body():
    """attribute_sync_ntf: nick/sex/level + all currency balances."""
    def item(attr_id, value, vtype="int"):
        return f_msg(1, f_varint(1, attr_id)
                     + f_str(2, str(value))
                     + f_str(3, vtype))

    # emNick/emSex are required as well: NavigationBarPageMobile:UpdatePlayerInfo
    # does string.len(data.nickName) and Switcher_Sex:SetActiveWidgetIndex(
    # data.sex) *before* WBP_Head:UpdatePlayerSelfHeadSculptureInfo(), so a nil
    # nick/sex raises a Lua error and leaves the avatar level at 0.
    body = item(1, player.nick(), "string")  # emNick
    body += item(2, get_sex())       # emSex
    body += item(3, player_exp_value())    # emEXP
    body += item(4, player_level_value())  # emLevel
    body += item(7, get_head_icon()) # emIcon (HeadSculpture item id)
    body += item(165, get_head_frame())  # emIconFrame (id 165, not 32)
    # emExplore keeps BattlePassProxy:GetBattlePassLevelData() from comparing
    # a number against nil.
    body += item(10, currency_balance(10))  # emExplore (battle pass progress)
    body += item(129, 110100)        # emLocation (Beijing)
    body += item(139, int(time.time()))  # emAccountCreationTime (7-day unlock)
    body += item(153, 840)           # emCountry
    body += item(154, 1)             # emWarZone (NA; language chat)
    for attr_id in CURRENCY_ATTR_IDS:
        body += item(attr_id, currency_balance(attr_id))
    body += item(164, currency_balance(164))  # emRankIdeal
    return body


# ---- "everything owned" player data -------------------------------------
# The client's RoleProxy / WeaponProxy / WareHouseProxy keep the ownership
# state sent by the server: roles via role_sync_ntf, skins via
# role_skin_sync_ntf, weapon skins and collectibles via
# bag_all_items_sync_ntf.  Nothing is granted from the client config alone.
def _item(itype, item_id, count=1):
    """ncmd_cs.lobby.item: type, uuid, id, count, expire, obtain_time."""
    return (f_varint(1, itype)
            + f_varint(2, item_id)       # uuid (unique per collectible)
            + f_varint(3, item_id)
            + f_varint(4, count)         # count
            + f_varint(5, 0)             # expire_time: 0 = permanent
            + f_varint(6, UNLOCK_OBTAIN_TIME))


def _repeated(field, values):
    """Pack a repeated int32/uint32 field as varints (tag + value)."""
    tag = varint(field << 3)
    return b"".join(tag + varint(v) for v in values)


def role_unlock_body():
    """role_sync_ntf: every character owned, default skin equipped."""
    body = f_varint(1, ACCOUNT_ID)
    for rid, skin in unlocks.ROLES:
        body += f_msg(2, f_varint(1, rid)       # role_id
                      + f_varint(2, skin)       # skin_id
                      + f_varint(4, 0)          # exp
                      + f_varint(5, 0)          # expire_time (permanent)
                      + f_varint(6, UNLOCK_OBTAIN_TIME)
                      + f_varint(7, 1))         # owned
    return body


def role_skin_unlock_body():
    """role_skin_sync_ntf: every base skin + its advanced skins.

    advanced_skin_id (5) and flutter_id (6) are sent explicitly even when 0:
    Lua checks `0 ~= serverData.advanced_skin_id`, so a missing field (nil)
    would be treated as an equipped advanced skin.
    """
    extras = player.role_skin_extra()
    body = f_varint(1, ACCOUNT_ID)
    for skin, advs in unlocks.ROLE_SKINS:
        extra = extras.get(int(skin), {})
        adv_id = int(extra.get("advanced_skin_id", 0) or 0)
        flutter_id = int(extra.get("flutter_id", 0) or 0)
        info = (f_varint(1, skin)             # role_skin_id
                + f_varint(2, 0)              # expire_time
                + f_varint(3, UNLOCK_OBTAIN_TIME))
        info += _repeated(4, advs)            # advanced_skins
        info += f_varint(5, adv_id)           # equipped advanced skin
        info += f_varint(6, flutter_id)       # equipped skin fly effect
        body += f_msg(2, info)
    return body


def bag_unlock_body():
    """bag_all_items_sync_ntf: every inventory item + all collectibles."""
    body = b""
    # item_list (field 1): the 39 item-form entries from Item.json plus any
    # extra bag items granted later.  Counts come from the persisted bag
    # state (tickets use the lottery balance) so uses/claims survive relogin.
    initial_ids = set()
    for itype, item_id in unlocks.INVENTORY_ITEMS:
        initial_ids.add(int(item_id))
        count = bag_item_count(item_id)
        if count > 0:
            body += f_msg(1, _item(itype, item_id, count))
    for key in sorted(_bag_counts().keys(), key=lambda x: int(x)):
        try:
            iid = int(key)
        except (TypeError, ValueError):
            continue
        if iid in initial_ids:
            continue
        itype = bag_item_type(iid)
        count = bag_item_count(iid)
        if itype > 0 and count > 0:
            body += f_msg(1, _item(itype, iid, count))
    # weapon_list (field 2) -- each row of Weapon.csv is a skin; advanced
    # skins are unlocked by being listed in the parent's advanced_skins.
    adv_equipped = weapon_advanced_skin_map()
    for wid, advs in unlocks.WEAPONS:
        weapon = (f_msg(1, _item(3, wid))
                  + f_varint(2, 1)            # level
                  + f_varint(3, 0))           # cur_exp
        weapon += _repeated(6, advs)          # advanced_skins
        adv_id = int(adv_equipped.get(wid, 0) or 0)
        if adv_id:
            weapon += f_varint(7, adv_id)     # equipped advanced skin
        body += f_msg(2, weapon)
    for field, ids, itype in (
            (3, unlocks.DECALS, 7),
            (4, unlocks.FLUTTERINGS, 11),
            (5, unlocks.EMOTIONS, 13),
            (6, unlocks.WEAPON_FX, 14),
            (7, unlocks.BIGHEADS, 0)):
        for item_id in ids:
            body += f_msg(field, _item(itype, item_id))
    return body


# ---- Lottery / "Consciousness Reconstruction" ---------------------------
# Client Lottery.json has four banners (two Newbie type 4, two RedMix type 3)
# with stale baked dates.  The server sends lottery_config_ntf with active
# windows and lottery_info_ntf with counts/bonuses; draws consume item 40001
# (ItemType_LOTTERY) and are persisted in player_state.json.
LOTTERY_TICKET_ITEM_ID = 40001
LOTTERY_TICKET_ITEM_TYPE = 401
# (quality, weight out of 10000): Exquisite/Blue 69%, Superior/Purple 25%,
# Perfect/Orange 5%, Legendary/Red 1%.
LOTTERY_QUALITY_WEIGHTS = ((2, 6900), (3, 2500), (4, 500), (5, 100))


def lottery_active_configs(now=None):
    now = int(time.time() if now is None else now)
    base = now - 86400 * 30
    out = {}
    for idx, lid in enumerate(getattr(unlocks, "LOTTERY_ACTIVE_IDS", ())):
        src = unlocks.LOTTERY_CLIENT_CFG.get(int(lid)) or {}
        out[int(lid)] = {
            "id": int(lid),
            "type": int(src.get("type", 0)),
            "item_id": int(src.get("item_id", LOTTERY_TICKET_ITEM_ID)),
            "start": base + idx,
            "finish": now + 86400 * 30 + idx,
            "normal_drop": int(src.get("normal_drop", 0)),
            "count_limit_type": 0,
            "count_limit_value": 0,
            "discount": 0,
        }
    return out


def lottery_cost(cfg, count):
    count = int(count)
    discount = int(cfg.get("discount") or 0)
    if count == 10 and 0 < discount < 10:
        return discount
    return count


def lottery_cfg_msg(cfg):
    return (f_varint(1, int(cfg["id"]))
            + f_varint(2, int(cfg["type"]))
            + f_varint(3, int(cfg["item_id"]))
            + f_varint(4, int(cfg["start"]))
            + f_varint(5, int(cfg["finish"]))
            + f_varint(6, int(cfg["normal_drop"]))
            + f_varint(7, int(cfg["count_limit_type"]))
            + f_varint(8, int(cfg["count_limit_value"]))
            + f_varint(9, int(cfg["discount"])))


def lottery_config_ntf_body():
    return b"".join(f_msg(1, lottery_cfg_msg(cfg))
                    for _, cfg in sorted(lottery_active_configs().items()))


def _lottery_pool_state(state, lottery_id):
    return state["pools"].get(int(lottery_id)) or {
        "count": 0, "bonuses": {}, "choose": 0, "history": [],
        "since_rare": 0, "since_legendary": 0}


def _lottery_item_info_msg(lottery_id, state):
    pool = _lottery_pool_state(state, lottery_id)
    body = f_varint(1, int(lottery_id))
    for quality in sorted(pool.get("bonuses") or {}):
        count = int(pool["bonuses"][quality])
        if count > 0:
            body += f_msg(2, f_varint(1, int(quality)) + f_varint(2, count))
    body += f_varint(3, int(pool.get("count") or 0))
    body += f_varint(4, int(pool.get("choose") or 0))
    return body


def lottery_info_ntf_body(state=None):
    state = player.lottery_state() if state is None else state
    return b"".join(f_msg(1, _lottery_item_info_msg(lid, state))
                    for lid in sorted(lottery_active_configs()))


def lottery_info_res_body():
    state = player.lottery_state()
    return (f_varint(1, 0)
            + b"".join(f_msg(2, _lottery_item_info_msg(lid, state))
                       for lid in sorted(lottery_active_configs())))


def lottery_prob_res_body(lottery_id):
    body = f_varint(1, 0)
    if int(lottery_id) not in lottery_active_configs():
        return body
    cells = b"".join(
        f_msg(2, f_varint(1, quality) + f_varint(2, weight))
        for quality, weight in LOTTERY_QUALITY_WEIGHTS)
    return body + f_msg(2, f_varint(1, int(lottery_id)) + cells)


def lottery_history_res_body(lottery_id, start_pos, end_pos):
    state = player.lottery_state()
    history = _lottery_pool_state(state, lottery_id).get("history") or []
    start_pos = max(1, int(start_pos or 1))
    end_pos = max(0, int(end_pos or 0))
    rows = history[start_pos - 1:end_pos] if end_pos >= start_pos else []
    body = (f_varint(1, 0)
            + f_varint(2, start_pos)
            + f_varint(3, end_pos))
    for row in rows:
        body += f_msg(4, f_varint(1, int(row["id"]))
                      + f_varint(2, int(row["item_id"]))
                      + f_varint(3, int(row["his_time"])))
    return body


def _lottery_draw_one(cfg, min_quality=0):
    group = unlocks.LOTTERY_DROPS.get(int(cfg.get("normal_drop") or 0), {})
    available = {int(q): items for q, items in group.items() if items}
    weighted = [(q, w) for q, w in LOTTERY_QUALITY_WEIGHTS if q in available]
    if weighted and min_quality:
        filtered = [(q, w) for q, w in weighted if q >= int(min_quality)]
        if filtered:
            weighted = filtered
    if not weighted:
        all_items = [(q, it) for q, items in available.items() for it in items]
        if not all_items:
            return 2, LOTTERY_TICKET_ITEM_ID, 1
        quality, (item_id, amount) = random.choice(all_items)
        return int(quality), int(item_id), int(amount)
    total = sum(w for _, w in weighted)
    roll = random.randrange(total)
    chosen_quality = weighted[-1][0]
    for quality, weight in weighted:
        if roll < weight:
            chosen_quality = quality
            break
        roll -= weight
    item_id, amount = random.choice(available[chosen_quality])
    return int(chosen_quality), int(item_id), int(amount)


def lottery_do_draw(lottery_id, count):
    """Draw ``count`` items from an active pool; returns (response_body, tickets).

    Implements the banner guarantees: at least one Rare+ (quality >= 3) in
    every 10 pulls, and a Legendary (quality 5) within 80 pulls since the
    previous Legendary, tracked per pool in player_state.json.
    """
    configs = lottery_active_configs()
    lottery_id = int(lottery_id)
    count = int(count)
    if lottery_id not in configs or not (1 <= count <= 10):
        return f_varint(1, 2), None
    cfg = configs[lottery_id]
    cost = lottery_cost(cfg, count)
    state = player.lottery_state()
    saved_pool = _lottery_pool_state(state, lottery_id)
    since_rare = int(saved_pool.get("since_rare") or 0)
    since_legendary = int(saved_pool.get("since_legendary") or 0)
    drawn = []
    for _ in range(count):
        since_rare += 1
        since_legendary += 1
        min_quality = 0
        if since_legendary >= 80:
            min_quality = 5
        elif since_rare >= 10:
            min_quality = 3
        quality, item_id, amount = _lottery_draw_one(cfg, min_quality)
        if quality >= 3:
            since_rare = 0
        if quality == 5:
            since_legendary = 0
        drawn.append((quality, item_id, amount))
    result = player.lottery_record_draw(
        lottery_id, cost, [(q, item_id) for q, item_id, _ in drawn],
        int(time.time()))
    if result is None:
        return f_varint(1, 3), None
    pool, tickets = result
    body = f_varint(1, 0)
    for _quality, item_id, amount in drawn:
        item = f_varint(1, int(item_id)) + f_varint(2, int(amount))
        body += f_msg(2, f_msg(1, item))       # obtain_data.result_list
    for quality in sorted(pool.get("bonuses") or {}):
        body += f_msg(3, f_varint(1, int(quality))
                      + f_varint(2, int(pool["bonuses"][quality])))
    body += f_msg(4, f_varint(1, lottery_id) + f_varint(2, count))
    body += f_varint(5, int(pool.get("count") or 0))
    return body, tickets


def lottery_bag_part_body(ticket_count):
    """bag_part_items_sync_ntf: refresh the 40001 lottery-ticket balance."""
    return f_msg(1, _item(LOTTERY_TICKET_ITEM_TYPE, LOTTERY_TICKET_ITEM_ID,
                          int(ticket_count)))


def voice_unlock_bodies(chunk=1500):
    """role_voice_sync_ntf (split: one message must fit in u16 length)."""
    ids = unlocks.ROLE_VOICES
    out = []
    for start in range(0, len(ids), chunk):
        out.append(_repeated(1, ids[start:start + chunk]))
    return out


def head_icon_ids():
    frames = set(unlocks.HEAD_FRAMES)
    return [item for item in unlocks.HEAD_ICONS if item not in frames]


def header_icon_body():
    """career_header_icon_ntf: all avatars and avatar frames."""
    return (_repeated(1, head_icon_ids())
            + _repeated(2, unlocks.HEAD_FRAMES))


def career_get_head_icons_res_body():
    """6803 career_get_head_icons_res: every unlocked HeadSculpture head."""
    return f_varint(1, 0) + _repeated(2, head_icon_ids())


def chat_bubble_body():
    """chat_bubble_sync_ntf: bubble_id + expire_time=0 for every bubble."""
    return b"".join(f_msg(1, f_varint(1, bid) + f_varint(2, 0))
                    for bid in unlocks.CHAT_BUBBLES)


def battlepass_season_ntf_body():
    """7410: the active battle-pass season (drives the SEASON badge)."""
    now = int(time.time())
    return (f_varint(1, SEASON_ID)
            + f_varint(2, now - 86400 * 7)
            + f_varint(3, now + 86400 * 60)
            + f_varint(4, now % 86400)
            + f_varint(5, 8))


def battlepass_vip_body():
    """Premium + super battle pass unlocked (shared by 7400 and 7405)."""
    return (f_varint(1, 1)             # battlepass_vip
            + f_varint(2, 1)           # battlepass_super
            + f_varint(3, int(time.time())))  # vip_buy_time


def battlepass_info_ntf_body():
    """7400: premium unlocked, all season rewards reached and claimed."""
    return (f_varint(1, 1)             # battlepass_vip
            + _repeated(2, unlocks.SEASON_REWARDS)
            + _repeated(3, unlocks.SEASON_REWARDS)
            + _repeated(4, unlocks.SEASON_REWARDS)
            + f_varint(5, 1)           # battlepass_super
            + f_varint(6, int(time.time())))


def vcard_resource_body():
    """6403 vcard_resource_sync_ntf: all player-card avatar/frame chips."""
    return b"".join(
        f_msg(1, f_varint(1, rid)          # resource_id
              + f_varint(2, 0)             # expire_time (permanent)
              + f_varint(3, UNLOCK_OBTAIN_TIME))
        for rid in unlocks.VCARD_RESOURCES)


def role_prepare_data_body(rid):
    """Complete role_prepare_data for one role.

    The client replaces RolePrepareServerDataMap[rid] with this whole message
    (6101 role_prepare_sync_ntf / 6102 role_prepare_ntf), so every section
    must be present: weapons, decals, communications, personalities and
    mb_communications (quick chat wheel lists).
    """
    info = f_varint(1, rid) + f_varint(6, equipped_skins().get(rid, 0))
    for slot, wid in sorted(equipped_weapons().get(rid, {}).items()):
        info += f_msg(2, f_varint(1, wid)   # weapon_uuid
                      + f_varint(2, slot)   # slot_pos (1..5)
                      + f_varint(3, wid))   # weapon_id
    for pos, decal in sorted(get_role_decals(rid).items()):
        info += f_msg(3, f_varint(1, pos)                       # decal_pos
                      + f_varint(2, int(decal.get("uuid", 0)))  # decal_uuid
                      + f_varint(3, int(decal.get("id", 0))))   # decal_id
    for entry in get_role_communications(rid):
        info += f_msg(4, f_varint(1, int(entry.get("id", 0)))
                      + f_varint(2, int(entry.get("type", 0))))
    for entry in get_role_personalities(rid):
        info += f_msg(5, f_varint(1, int(entry.get("id", 0)))
                      + f_varint(2, int(entry.get("type", 0))))
    for mode, ids in sorted(get_role_mb_communications(rid).items()):
        info += f_msg(7, f_varint(1, int(mode))
                      + _repeated(2, ids))
    info += f_varint(8, 0)  # bighead_id
    return info


def role_prepare_sync_body():
    """6101 role_prepare_sync_ntf: equipped role + loadout.

    Without this EquipRoomPrepareProxy.RolePrepareServerDataMap stays empty,
    so the weapon/tactical slots in the Agents screen are blank and the
    in-game HUD has no gun to show.
    """
    body = b""
    for rid in equipped_skins():
        body += f_msg(1, role_prepare_data_body(rid))
    return body + f_varint(3, 0)  # fluttering_uuid


def weapon_slots_body(rid):
    """Repeated `weapon_slot` list for equip_weapon_res (field 6)."""
    return b"".join(
        f_msg(6, f_varint(1, wid) + f_varint(2, slot) + f_varint(3, wid))
        for slot, wid in sorted(equipped_weapons().get(rid, {}).items()))


def role_prepare_ntf_body(rid):
    """role_prepare_ntf (6102): field 3 = repeated role_prepare_data."""
    return f_msg(3, role_prepare_data_body(rid))


def salon_playerinfo_body(role_id=SHOW_ROLE_ID):
    """salon_playerinfo: show_role_id drives the apartment/main-menu model."""
    return f_varint(1, 0) + f_varint(2, role_id)


def salon_roles_ntf_body(role_id=SHOW_ROLE_ID):
    """8002 salon_roles_ntf: oath level 10, all rewards claimed, pledges read.

    Field numbers follow the wire protocol (lobby_salon_cs.proto):
    1 role_id, 2 intimacy (required by ApartmentRoleInfoChangedCmd),
    3 intimacy_lv, 10 upgrade_rewards, 11 tasks, 17 pledges.
    The older decompiled Lua struct uses 7/8/12, but those did not clear the
    OATH red dots in-game -- the client decodes the .proto numbering.
    """
    tasks = sorted(tid for tid, (rid, _, _)
                   in unlocks.OATH_TASKS.items() if rid == role_id)
    if not tasks:
        tasks = (40001, 40002)
    # Apartment first-enter/dialogue settings come from persisted salon
    # settings saved by salon_setting_role_req (8003).  On the very first
    # visit they are absent, so the client plays its one-time sequence and
    # then POSTs the updated keys (FirstGoApartmentFlag=999 for the role's
    # ApartmentRoleSkin, RoleLikeLv/RoleLikeLvAnim=intimacy level).  Later
    # logins replay the saved keys and skip those sequences.
    settings = player.salon_settings().get(int(role_id), {})
    settings_fields = b"".join(
        f_msg(8, f_varint(1, int(key)) + f_varint(2, int(value)))
        for key, value in sorted(settings.items()))
    role = (f_varint(1, role_id)
            + f_varint(2, OATH_INTIMACY)
            + f_varint(3, OATH_LEVEL)
            + settings_fields                         # settings (proto field 8)
            + _repeated(10, range(1, OATH_LEVEL + 1))  # rewards taken
            + _repeated(11, tasks))                    # all missions unlocked
    # Pledge items for the displayed role, all fully stepped (no red dots).
    prefix = role_id % 10000
    for step in (1, 2, 3, 4):
        role += f_msg(17, f_varint(1, prefix * 100 + step)
                      + f_varint(2, 2))
    return f_msg(1, role)


def battlepass_task_progress_ntf_body():
    """7406: EVERY apartment mission finished and its prize taken."""
    body = b""
    for tid, (_, _, target) in sorted(unlocks.OATH_TASKS.items()):
        task = (f_varint(1, tid)
                + f_varint(2, 4)    # ETaskType.TaskType_ROLE (kApartmentTask)
                + f_varint(3, 5)    # ETaskState.PRIZE_TAKEN = complete
                + f_msg(4, f_varint(1, 0)      # behavior_id
                         + f_varint(2, target)))
        body += f_msg(2, task)      # update_task_datas
    return body


# ---- custom room / training ground --------------------------------------
def _map_play_mode_body(pm):
    return (f_varint(1, int(pm["play_mode"]))
            + f_varint(2, 1 if pm.get("match_open") else 0)
            + f_varint(3, 1 if pm.get("rank_open") else 0)
            + f_varint(4, 1 if pm.get("contest_open") else 0)
            + f_varint(5, 1 if pm.get("time_limit") else 0)
            + f_varint(6, 0) + f_varint(7, 0)
            + f_varint(8, 0) + f_varint(9, 0))


def _map_room_mode_body(rm):
    return (f_varint(1, int(rm["game_mode"]))
            + f_varint(2, int(rm["level"]))
            + f_varint(3, int(rm["mode_type"]))
            + f_varint(4, int(rm["play_mode"])))


def _map_room_set_body(rs):
    return (f_varint(1, int(rs["mode_type"]))
            + f_varint(2, int(rs["open_level"]))
            + f_varint(3, int(rs["options"])))


def map_sync_body(mode=None):
    """4051 map_sync_ntf: complete mode/room/room_set tables for the lobby."""
    body = _repeated(1, getattr(unlocks, "MAP_IDS", []))
    for pm in getattr(unlocks, "PLAY_MODES", []):
        body += f_msg(2, _map_play_mode_body(pm))
    for pm in getattr(unlocks, "PLAY_MODES", []):
        # skill_open_data: non-empty list, skills closed (unused in lobby)
        body += f_msg(3, f_varint(1, int(pm["play_mode"]))
                      + f_varint(2, 0) + f_varint(3, 0)
                      + f_varint(4, 0) + f_varint(5, 0)
                      + f_varint(6, 0) + f_varint(8, 0)
                      + f_varint(9, 0) + f_varint(10, 0))
    for rm in getattr(unlocks, "ROOM_MODES", []):
        body += f_msg(4, _map_room_mode_body(rm))
    for rs in getattr(unlocks, "ROOM_MODE_SETS", []):
        body += f_msg(5, _map_room_set_body(rs))
    return body


def player_match_mode_ntf_body():
    """2315 player_match_mode_ntf: default selected modes per room type."""
    out = b""
    for mode_type in (101, 102, 103):
        modes = sorted(int(rm["game_mode"])
                       for rm in getattr(unlocks, "ROOM_MODES", [])
                       if int(rm["mode_type"]) == mode_type)
        if not modes:
            continue
        entry = f_varint(1, mode_type) + _repeated(2, modes)
        out += f_msg(1, entry)
    return out


GUIDE_BATTLE_FINISHED_IDS = (1, 2, 3, 4, 6)


def guide_battle_list_ntf_body():
    return _repeated(1, GUIDE_BATTLE_FINISHED_IDS)


def guide_battle_list_res_body():
    return (f_varint(1, 0)
            + _repeated(2, GUIDE_BATTLE_FINISHED_IDS))


def guide_picture_list_res_body():
    """2451 guide_picture_list_res: all lobby play modes already seen."""
    modes = sorted({int(rm["play_mode"])
                    for rm in getattr(unlocks, "ROOM_MODES", [])
                    if int(rm["play_mode"]) > 0})
    return f_varint(1, 0) + _repeated(2, modes)


def _default_map_for_play_mode(play_mode):
    best = None
    for m in getattr(unlocks, "MAP_CFG", []):
        if int(m.get("type", 0)) != int(play_mode):
            continue
        key = (int(m.get("order", 999)), int(m.get("id", 0)))
        if best is None or key < best:
            best = key
    return best[1] if best else 1


def _room_play_mode_for_game_mode(game_mode):
    for rm in getattr(unlocks, "ROOM_MODES", []):
        if int(rm["game_mode"]) == int(game_mode):
            return int(rm.get("play_mode", 0))
    return 0


def _room_default_map(mode):
    pm = _room_play_mode_for_game_mode(mode)
    if pm:
        return _default_map_for_play_mode(pm)
    return 201


_FAKE_BOT_NAMES = (
    "Astra", "Borealis", "Vesper", "Rime", "Kestrel",
    "Taro", "Lumen", "Nyx", "Sable",
)


def _fake_match_player_body(pos, camp, nick, icon, level, robot=False,
                            pid=None, ready_confirm=False, is_self=False):
    if pid is None:
        pid = ACCOUNT_ID if is_self else 520000100 + pos
    body = (f_varint(1, int(camp))
            + f_varint(2, int(pid))
            + f_varint(3, 1 if robot else 0)
            + f_str(4, nick)
            + f_varint(5, int(icon))
            + f_varint(6, 1)              # sex
            + f_varint(7, 11)             # rank
            + f_varint(8, 1)              # player status / ready
            + f_varint(9, int(pos))
            + f_varint(10, int(level))
            + f_varint(11, get_avatar_id() if is_self else 0)
            + f_varint(12, 0)             # vc_frame_id
            + f_varint(13, get_border_id() if is_self else 0)
            + f_varint(14, 0)             # vc_achie_id
            + f_varint(15, 1 if ready_confirm else 0)
            + f_varint(16, 3)             # stars
            + f_varint(17, 35)            # rank_pos
            + f_varint(18, 1125))         # division_score
    if is_self:
        body += f_str(26, "offline-local")
        body += _repeated(20, (SHOW_ROLE_ID, 101, 105, 107, 109))
    return body


def fake_match_players_body():
    """10-player fake match lobby: self + 4 ally bots + 5 enemy bots."""
    players = [
        _fake_match_player_body(
            1, 1, player.nick(), get_head_icon(), player_level_value(),
            robot=False, pid=ACCOUNT_ID, ready_confirm=False, is_self=True)
    ]
    for idx, name in enumerate(_FAKE_BOT_NAMES):
        pos = idx + 2
        camp = 1 if pos <= 5 else 2
        lvl = max(12, 74 - idx * 3)
        players.append(_fake_match_player_body(
            pos, camp, name, DEFAULT_HEAD_ICON + (idx % 5), lvl, robot=True))
    return players


def fake_match_complete_body(mode, map_id):
    """3005 match_complete_ntf for the offline fake queue."""
    players = fake_match_players_body()
    room_id = int(ROOM_STATE.get("team_id", ROOM_TEAM_ID))
    body = (f_varint(1, 0)                 # code
            + f_varint(2, int(mode))
            + f_varint(3, int(map_id))
            + f_varint(4, len(players))   # total
            + f_varint(5, room_id)
            + f_varint(6, 30))            # timeout
    for p in players:
        body += f_msg(7, p)
    body += f_varint(8, FAKE_QUEUE_READY_SECONDS)
    return body


def fake_enter_battle_body(map_id, token):
    """3006 enter_battle_ntf with ip=offline; client opens the map locally."""
    room_id = int(ROOM_STATE.get("team_id", ROOM_TEAM_ID))
    return (f_varint(1, 0)                 # code
            + f_str(2, "offline")         # sentinel for Lua override
            + f_varint(3, 0)              # port
            + f_varint(4, room_id)
            + f_varint(5, int(token))
            + f_varint(6, 0)              # reconnect
            + f_str(7, "offline-session")
            + f_varint(8, int(map_id))
            + f_str(9, "")                # gromelink
            + f_varint(10, 0)             # is_use_gr
            + f_varint(11, 0))            # is_watcher


def start_fake_queue(conn, seq, ctx, ticket):
    """Wait FAKE_QUEUE_SECONDS then push match_complete_ntf."""
    old = ctx.get("queue_cancel")
    if old is not None:
        try:
            old.set()
        except Exception:
            pass
    cancel = threading.Event()
    ctx["queue_cancel"] = cancel
    ctx["queue_ticket"] = int(ticket)

    def worker():
        try:
            if cancel.wait(max(0.0, FAKE_QUEUE_SECONDS)):
                log("  fake queue cancelled ticket=%d" % ticket)
                return
            if ctx.get("queue_ticket") != int(ticket):
                log("  fake queue stale ticket=%d" % ticket)
                return
            mode = int(ROOM_STATE.get("mode", 1) or 1)
            map_id = int(ROOM_STATE.get("map_id", 0) or 0)
            valid_ids = set(getattr(unlocks, "MAP_IDS", []))
            if map_id not in valid_ids or map_id <= 1:
                map_id = _room_default_map(mode)
                ROOM_STATE["map_id"] = map_id
            conn.sendall(build(3005, seq,
                               fake_match_complete_body(mode, map_id)))
            log("  tx 3005 match_complete_ntf (fake queue) mode=%d map=%d "
                "players=10 ticket=%d" % (mode, map_id, ticket))
        except Exception as exc:
            log("  fake queue worker error %r" % (exc,))

    threading.Thread(target=worker, daemon=True).start()


def team_info_body(mode=3, map_id=1, comb_mode=0, special=0):
    """4017 team_info_ntf: the room page is opened by this notification."""
    member = (f_varint(1, ACCOUNT_ID)
              + f_str(2, player.nick())
              + f_varint(3, 1)                 # icon
              + f_varint(5, player_level_value())  # level
              + f_varint(6, 1)                 # pos
              + f_varint(8, 0))                # EReadyStatus.NONE
    # room_rule must contain at least one rule: RoomRuleProxy:SetCurRoomRule
    # calls table.sort(rule.rules, ...) and would nil-deref otherwise.
    one_rule = (f_varint(1, 0)
                + _repeated(2, (0,))
                + f_varint(3, 0)
                + f_varint(4, 0))
    rule = (f_str(1, "") + f_str(2, "") + f_msg(3, one_rule) + f_str(5, ""))
    setting = (f_str(1, "Local Room")
               + f_varint(2, 0)                # half_enter
               + f_varint(3, 0)                # visible: ALL
               + f_varint(4, 0)                # need_passwd
               + f_str(5, ""))                 # passwd
    return (f_varint(1, ROOM_STATE["team_id"])
            + f_varint(2, ACCOUNT_ID)          # leader_id == self
            + f_varint(3, mode)
            + f_msg(4, member)
            + f_varint(5, map_id)
            + f_varint(6, ROOM_STATE["room_code"])
            + f_varint(7, 0)                   # difficulty
            + f_varint(8, special)             # 0 => page jump allowed
            + f_msg(9, rule)
            + f_msg(10, setting)
            + f_varint(12, comb_mode))


def room_profile_body():
    """room_profile entry for 4202 room_list_res."""
    return (f_varint(1, ROOM_STATE["team_id"])
            + f_str(3, "Local Room")
            + f_varint(4, ROOM_STATE["map_id"])
            + f_varint(5, 1)                   # play_mode
            + f_varint(6, 10)                  # total
            + f_varint(7, 1)                   # count
            + f_varint(8, 0)                   # need_passwd
            + f_str(9, player.nick())
            + f_varint(10, ACCOUNT_ID)
            + f_varint(13, 1))                 # ERoomStatus.READY


# Float fields in career_battle_info (proto3 scalar float => wire type 5).
CAREER_BATTLE_FLOAT_FIELDS = frozenset((
    3, 4, 5, 6, 7, 9, 18, 26, 30, 32, 37, 38, 40, 41, 42, 45, 46, 48,
    52, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68,
    69, 70, 71, 72, 73, 74, 75, 76, 78,
))

# Profile/rank defaults used in every career_info response.  Division 11 is
# Atom (Gradation 3) in DivisionB; every PlayerRank row has valid
# min/avg/max values for the "Atom" gradation so the battle-stats radar
# never divides by nil.
CAREER_CUR_SEG = 11
CAREER_TOP_SEG = 11
CAREER_CUR_STARS = 3
CAREER_TOP_STARS = 4
CAREER_CUR_RANK_POS = 35
CAREER_TOP_RANK_POS = 12
CAREER_CUR_DIVISION_SCORE = 1125
CAREER_TOP_DIVISION_SCORE = 1104
CAREER_CUR_GRADE_SCORE = 1250
CAREER_TOP_GRADE_SCORE = 1100
CAREER_SUPER_STRING_COUNT = 1
CAREER_LIKE_NUM = 23
CAREER_LOGIN_TIME = 1704067200  # 2024-01-01


def career_battle_info_body(game_mode, rounds=None):
    """One career_battle_info entry with every field populated.

    Lua reads these fields directly from the decoded pb table; a missing
    field is nil there, so the profile page's career/battle/radar widgets
    would either show '-' or throw on arithmetic.  Keeping the full field
    set also makes the mobile battle-stats page look alive.
    """
    n = int(rounds) if rounds else (120 + (game_mode % 9) * 37)
    win_rate = 0.52 + ((game_mode * 7) % 11) / 100.0
    wins = max(1, min(n, int(round(n * win_rate))))
    mvp_count = max(1, int(round(wins * 0.24)))
    kills = max(1, wins * 8 + n * 2 + game_mode)
    deaths = max(1, int(round(n * 3.2)))
    assists = max(1, int(round(kills * 0.42)))
    vals = {
        1: game_mode,
        2: n,
        3: win_rate,
        4: mvp_count / float(n),
        5: 6250.0 + (game_mode % 7) * 185.0,
        6: 3.1 + (game_mode % 5) * 0.13,
        7: 0.41,
        8: max(1, n // 15),
        9: 86.5 + (game_mode % 5) * 4.0,
        10: 180 + game_mode,
        11: mvp_count,
        12: 16 + (game_mode % 5),
        13: 28 + (game_mode % 6),
        14: 14 + (game_mode % 4),
        15: kills,
        16: 42000 + game_mode * 310,
        17: assists,
        18: float(kills * 420),
        19: int(kills * 0.35),
        20: 45 + game_mode,
        21: 62 + game_mode,
        22: 28 + game_mode,
        23: 45 + game_mode,
        24: deaths,
        25: max(1, kills // 100),
        26: 18000.0 + game_mode * 100.0,
        27: wins,
        28: max(3, kills // max(1, n // 8)),
        29: max(2, assists // max(1, n // 6)),
        30: 24000.0 + game_mode * 90.0,
        31: max(2, kills // max(1, n) + 2),
        32: 2.1,
        33: 7,
        34: 8,
        35: 5400,
        36: 3200,
        37: 4180.0 + (game_mode % 5) * 65.0,
        38: 2.4,
        39: 120,
        40: 16200.0,
        41: 9.0,
        42: 12.0,
        43: 140,
        44: 2400,
        45: 1.82,
        46: 0.52,
        47: 12,
        48: 0.45,
        49: 1500,
        50: 2900,
        51: int(kills * 0.35),
        52: win_rate,
        53: wins,
        54: 0.28,
        55: 12.5,
        56: 2.8,
        57: 0.22,
        58: 8.5,
        59: 0.34,
        60: 0.41,
        61: 0.17,
        62: 6.2,
        63: 9.5,
        64: 4.2,
        65: 1.7,
        66: 0.4,
        67: 0.33,
        68: 4.8,
        69: 0.36,
        70: 0.41,
        71: 0.19,
        72: 0.23,
        73: 640.0,
        74: 1280.0,
        75: 4.0,
        76: 28.5,
        77: max(1, mvp_count // 2),
        78: 0.21,
        79: 1200,
        80: 900,
    }
    out = b""
    for fnum in range(1, 81):
        if fnum in CAREER_BATTLE_FLOAT_FIELDS:
            out += f_float(fnum, vals[fnum])
        else:
            out += f_varint(fnum, int(vals[fnum]))
    return out


CAREER_BATTLE_MODES = (1, 2, 3, 5, 7, 8, 9, 11, 12, 13, 14, 16, 31, 32)


def career_battle_infos_body(field=2, modes=CAREER_BATTLE_MODES):
    return b"".join(f_msg(field, career_battle_info_body(m)) for m in modes)


# role_id -> total games played; counts are summed over modes by the
# profile command so the three most-played roles end up as Celestia /
# Ming / etc.
CAREER_ROLE_EMPLOYS = (
    # game_mode, role_id, count, win_count
    (5, 146, 320, 188),
    (5, 101, 280, 160),
    (5, 105, 240, 131),
    (5, 107, 190, 104),
    (5, 109, 170, 92),
    (5, 137, 120, 65),
    (5, 124, 96, 50),
    (5, 132, 80, 42),
    (5, 131, 74, 38),
    (5, 133, 68, 35),
    (5, 128, 60, 30),
    (5, 112, 52, 25),
    (5, 110, 48, 24),
    (5, 108, 44, 22),
    (2, 146, 64, 38),
    (2, 101, 55, 31),
    (2, 105, 47, 25),
    (3, 146, 30, 17),
    (31, 146, 26, 14),
    (9, 146, 18, 10),
)


def career_role_employ_body(game_mode, role_id, count, win_count):
    damage = 810.0 + count * 1.25
    return (f_varint(1, game_mode)
            + f_varint(2, role_id)
            + f_varint(3, count)
            + f_varint(4, win_count)
            + f_varint(5, count * 2)
            + f_float(6, damage)
            + f_varint(7, int(count * 1.8) + 1)
            + f_varint(8, int(count * 5.2))
            + f_varint(9, int(count * 3.1))
            + f_varint(10, int(count * 1.2))
            + f_varint(11, int(count * 4.3))
            + f_varint(12, max(4, int(count // 8 + 3)))
            + f_float(13, 14200.0 + count * 5.0)
            + f_varint(14, int(count * 3.5))
            + f_varint(15, count // 2)
            + f_float(16, win_count / float(max(1, count)))
            + f_varint(17, max(1, count // 12))
            + f_varint(18, win_count * 20)
            + f_varint(19, max(1, count // 4)))


def career_role_employs_body(field=5):
    return b"".join(
        f_msg(field, career_role_employ_body(gm, rid, cnt, win))
        for gm, rid, cnt, win in CAREER_ROLE_EMPLOYS
    )


def career_collect_body():
    # Showcase slots persisted from 6828 career_change_skin_collect_req.
    showcase = get_skin_list()
    body = (f_varint(1, len(unlocks.ROLES))      # role_own
            + f_varint(2, len(unlocks.ROLES))    # role_max
            + f_varint(3, len(unlocks.ROLE_SKINS))   # skin_own
            + f_varint(4, len(unlocks.ROLE_SKINS))   # skin_max
            + f_varint(5, len(unlocks.WEAPONS))      # weapon_own
            + f_varint(6, len(unlocks.WEAPONS))      # weapon_max
            + f_varint(7, len(unlocks.WEAPONS))      # weapon_skin_own
            + f_varint(8, len(unlocks.WEAPONS)))     # weapon_skin_max
    body += _repeated(9, showcase)
    return body


def career_rank_body():
    return (f_varint(2, CAREER_TOP_SEG)
            + f_varint(3, SEASON_ID)
            + f_varint(4, CAREER_TOP_SEG)
            + f_varint(5, CAREER_CUR_SEG))


def career_module_body(module_id, pos):
    return f_varint(1, module_id) + f_varint(2, pos)


def career_battle_field_body(show_field_type, pos):
    return f_varint(1, show_field_type) + f_varint(2, pos)


def career_player_body():
    """Complete career_player (all scalar fields present, persisted choices)."""
    body = (f_varint(1, ACCOUNT_ID)
            + f_str(2, player.nick())
            + f_varint(3, get_head_icon())    # icon (HeadSculpture head)
            + f_varint(4, get_sex())          # sex
            + f_varint(5, player_exp_value())
            + f_varint(6, player_level_value())
            + f_varint(7, 128)                # laud
            + f_varint(8, CAREER_LOGIN_TIME)  # flogin_time
            + f_varint(9, get_avatar_id())    # avatar_id (Player Chip skin)
            + f_varint(10, 0)                 # frame_id
            + f_varint(11, get_border_id())   # border_id (Player Chip frame)
            + f_varint(12, 0)                 # achie_id
            + medals_field_body(13)           # medals / placeholder id 0
            + f_varint(14, player_birthday())  # persisted player birthday (0 = unset)
            + f_varint(15, 110100)            # city_code: Beijing
            + f_varint(16, get_privacy_type())  # privacy_type
            + f_varint(17, 1)                 # war_zone (nonzero fallback)
            + f_varint(18, get_head_frame())  # icon_frame (HeadSculpture frame)
            + f_varint(19, 0)                 # privilege_type
            + f_varint(20, 0)                 # privilege_time
            + f_varint(21, 7)                 # platform_id: Android
            + f_varint(22, ACCOUNT_ID))       # inner_player_id nonzero
    return body


def career_info_res_body():
    """6801 career_info_res: complete career_image.

    Every repeated field in career_image/career_collect must contain at
    least one item: lua-protobuf leaves absent repeated fields as nil and
    the Lua handlers iterate them directly (ipairs/pairs would throw,
    aborting OnCareerInfoRes before UpdateMainPanel, which is what kept the
    mobile profile page on the "No Data Yet" splash).
    """
    rm_role, rm_skin, rm_weapon, rm_show = get_role_module_tuple()
    role_module = (f_varint(1, rm_role)
                   + f_varint(2, rm_skin)
                   + f_varint(3, rm_weapon)
                   + f_varint(4, rm_show))    # Base_Board / Model

    # battle_fields: persisted 6826 layout or ProfileShootingData defaults.
    battle_fields = b"".join(
        f_msg(16, career_battle_field_body(fid, pos))
        for fid, pos in get_battle_field_equips()
    )
    # module_list: persisted 6824 layout or ProfileModuleData defaults.
    module_list = b"".join(
        f_msg(17, career_module_body(mid, pos))
        for mid, pos in get_module_equips()
    )
    freq_roles = _repeated(12, (146, 101, 105, 107, 109))
    freq_role_info = b"".join(
        f_msg(42, f_varint(1, rid)
              + f_varint(2, rate)
              + f_varint(3, cnt)
              + f_varint(4, mk))
        for rid, rate, cnt, mk in (
            (146, 59, 458, 21),
            (101, 57, 355, 18),
            (105, 55, 312, 17),
            (107, 55, 190, 14),
            (109, 54, 170, 13),
        )
    )
    setting_kv = f_msg(41, f_varint(1, 1))  # battle_record_value = open

    career = (f_msg(1, career_player_body())
              + career_battle_infos_body()
              + f_msg(3, career_rank_body())
              + f_msg(4, career_collect_body())
              + career_role_employs_body()
              + f_varint(6, CAREER_TOP_SEG)
              + f_varint(7, CAREER_CUR_SEG)
              + f_varint(8, CAREER_TOP_STARS)
              + f_varint(9, CAREER_CUR_STARS)
              + f_varint(10, CAREER_TOP_RANK_POS)
              + f_varint(11, CAREER_CUR_RANK_POS)
              + freq_roles
              + f_varint(13, CAREER_TOP_DIVISION_SCORE)
              + f_varint(14, CAREER_CUR_DIVISION_SCORE)
              + f_msg(15, role_module)
              + battle_fields
              + module_list
              + f_varint(18, CAREER_SUPER_STRING_COUNT)
              + f_varint(19, 0)          # visitor_reddot
              + f_varint(20, CAREER_TOP_GRADE_SCORE)
              + f_varint(21, CAREER_CUR_GRADE_SCORE)
              + f_varint(22, 0)          # like_tm
              + f_varint(23, 0)          # req_visit_list_tm
              + f_varint(24, CAREER_LIKE_NUM)
              + f_varint(26, 0)          # leisure_freq_game_mode
              + f_varint(27, 11)         # cur_leisure_rank
              + f_varint(28, 1125)       # cur_leisure_score
              + f_varint(29, 1104)       # top_leisure_score
              + f_varint(30, 11)         # top_leisure_rank
              + f_varint(31, 1125)       # top_history_leisure_score
              + f_varint(32, 11)         # top_history_leisure_rank
              + f_varint(33, CAREER_TOP_SEG)
              + f_varint(35, CAREER_TOP_RANK_POS)
              + f_varint(36, SEASON_ID)
              + f_varint(37, SEASON_ID)
              + f_varint(38, 3)
              + f_varint(39, 4)
              + setting_kv
              + freq_role_info
              + f_varint(43, 0))          # is_ai
    return f_varint(1, 0) + f_msg(2, career)


def career_set_head_icon_res_body(req_body):
    """6804 -> 6805: persist HeadSculpture avatar (head) + frame."""
    fields = _parse_varints(req_body)
    icon = _positive_int(fields.get(1), get_head_icon())
    frame = _positive_int(fields.get(2), get_head_frame())
    player.set_profile(icon=icon, icon_frame=frame)
    return (f_varint(1, 0)              # code
            + f_varint(2, icon)         # icon_id
            + f_varint(3, 0)            # reason
            + f_varint(4, 0)            # deadline
            + f_varint(5, frame))       # icon_frame


def career_vcard_update_res_body(req_body):
    """6401 -> 6402: persist Player Chip avatar/frame plus badge layout.

    resource_ids is a packed repeated int32 indexed by card type:
    [1]=avatar/IdCard skin, [2]=card frame.  medals are kept as raw
    medal_card_data message bytes so every axis/zoom/rotate/flip/level field
    round-trips exactly.
    """
    ids = parse_repeated_ints(req_body, 1)
    medals = [raw.hex() for raw in parse_repeated_msgs(req_body, 2)]
    avatar = ids[0] if len(ids) >= 1 else get_avatar_id()
    border = ids[1] if len(ids) >= 2 else get_border_id()
    player.set_profile(avatar_id=int(avatar), border_id=int(border),
                       medals=medals)
    return f_varint(1, 0)


def career_change_privacy_res_body(req_body):
    fields = _parse_varints(req_body)
    value = fields.get(1, get_privacy_type())
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = get_privacy_type()
    player.set_profile(privacy_type=value)
    return f_varint(1, 0) + f_varint(2, value)


def career_change_sex_res_body(req_body):
    fields = _parse_varints(req_body)
    value = fields.get(1, get_sex())
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = get_sex()
    if value not in (0, 1, 2):
        value = get_sex()
    player.set_profile(sex=value)
    return f_varint(1, 0) + f_varint(2, value)


def career_change_role_show_res_body(req_body):
    fields = _parse_varints(req_body)
    cur_role, cur_skin, cur_weapon, cur_show = get_role_module_tuple()
    role_id = _positive_int(fields.get(1), cur_role)
    skin_id = _positive_int(fields.get(2), cur_skin)
    weapon_id = _positive_int(fields.get(3), cur_weapon)
    try:
        show_type = int(fields.get(4, cur_show))
    except (TypeError, ValueError):
        show_type = cur_show
    player.set_profile(role_module={
        "role_id": role_id,
        "role_skin_id": skin_id,
        "weapon_skin_id": weapon_id,
        "profile_show_type": show_type,
    })
    return (f_varint(1, 0)
            + f_varint(2, role_id)
            + f_varint(3, skin_id)
            + f_varint(4, weapon_id)
            + f_varint(5, show_type))


def career_set_custom_module_res_body(req_body):
    entries = []
    for raw in parse_repeated_msgs(req_body, 1):
        fields = _parse_varints(raw)
        mid = _positive_int(fields.get(1), 0)
        pos = _positive_int(fields.get(2), 0)
        if mid and pos:
            entries.append({"module_id": mid, "pos": pos})
    if entries:
        player.set_profile(module_list=entries)
    else:
        entries = [{"module_id": m, "pos": p}
                   for m, p in get_module_equips()]
    out = f_varint(1, 0)
    for entry in entries:
        out += f_msg(2, career_module_body(entry["module_id"],
                                           entry["pos"]))
    return out


def career_set_custom_battle_field_res_body(req_body):
    entries = []
    for raw in parse_repeated_msgs(req_body, 1):
        fields = _parse_varints(raw)
        fid = _positive_int(fields.get(1), 0)
        pos = _positive_int(fields.get(2), 0)
        if fid and pos:
            entries.append({"show_field_type": fid, "pos": pos})
    if entries:
        player.set_profile(battle_fields=entries)
    else:
        entries = [{"show_field_type": f, "pos": p}
                   for f, p in get_battle_field_equips()]
    out = f_varint(1, 0)
    for entry in entries:
        out += f_msg(2, career_battle_field_body(entry["show_field_type"],
                                                 entry["pos"]))
    return out


def career_change_skin_collect_res_body(req_body):
    values = [int(v) for v in parse_repeated_ints(req_body, 1) if int(v) > 0]
    if values:
        player.set_profile(skin_list=values)
    else:
        values = get_skin_list()
    out = f_varint(1, 0) + _repeated(2, values)
    return out


def player_card_info_body(player_id=None):
    """ncmd_cs.player_card_info used by 6853 get_player_card_res."""
    pid = int(player_id or ACCOUNT_ID)
    body = (f_varint(2, ACCOUNT_ID)        # player_id
            + f_str(3, player.nick())      # nick
            + f_varint(4, get_sex())       # sex
            + f_varint(5, player_level_value())  # level
            + f_varint(6, CAREER_CUR_SEG)  # rank
            + f_varint(7, CAREER_CUR_RANK_POS)  # rank_pos
            + f_varint(8, get_border_id())  # border_id
            + f_varint(9, get_avatar_id()))  # avatar_id
    medals = get_medals_hex()
    if medals:
        body += b"".join(f_msg(10, bytes.fromhex(h)) for h in medals)
    return body


def get_player_card_res_body(req_body):
    fields = _parse_varints(req_body)
    pid = fields.get(1, ACCOUNT_ID) or ACCOUNT_ID
    return f_varint(1, 0) + f_msg(2, player_card_info_body(pid))


def career_visitor_data_res_body():
    """6817 career_visitor_data_res with two plausible recent visitors."""
    now = int(time.time())
    out = f_varint(1, 0)
    for idx, nick in enumerate(("Astra", "Borealis")):
        visitor = (f_varint(1, 2000000001 + idx)
                   + f_varint(2, 31000001 + idx)   # avatar_id
                   + f_varint(3, 32000001)         # border_id
                   + f_str(4, nick)
                   + f_varint(5, 1)                # sex
                   + f_varint(6, now - 3600 * (idx + 1))
                   + f_varint(7, DEFAULT_HEAD_ICON + idx)
                   + f_varint(8, DEFAULT_HEAD_FRAME)
                   + f_varint(9, PLAYER_LEVEL))
        out += f_msg(2, visitor)
    return out


def career_visitor_like_res_body(req_body):
    fields = _parse_varints(req_body)
    pid = fields.get(1, 0) or 0
    return f_varint(1, 0) + f_varint(2, pid)


def rankinfo_sync_body():
    """6051 rankinfo_sync_ntf: current season rank.

    CareerRankDataProxy:GetRankInfo().season is used by PlayerDataProxy and
    ProfileRankUpdateCmd; without this notification season is nil and the
    first career_info response dies updating seasonData[nil].
    """
    return (f_varint(1, SEASON_ID)              # season
            + f_varint(2, CAREER_CUR_STARS)     # stars
            + f_varint(3, CAREER_CUR_DIVISION_SCORE)
            + f_varint(4, 2)                    # streak_win
            + f_varint(5, 0)                    # is_new_season
            + f_varint(6, CAREER_CUR_STARS - 1) # old_stars
            + f_varint(8, 0)                    # is_grading
            + f_varint(10, 0)                   # has_prize
            + f_varint(11, CAREER_CUR_SEG)      # old_rank
            + f_varint(12, CAREER_CUR_SEG)      # rank
            + f_varint(13, CAREER_CUR_RANK_POS + 5)
            + f_varint(14, CAREER_CUR_RANK_POS)
            + f_varint(15, CAREER_TOP_DIVISION_SCORE)
            + f_varint(16, CAREER_CUR_DIVISION_SCORE)
            + f_varint(17, 0)                   # divison_score_pro
            + f_varint(18, 0)                   # grading_total
            + f_varint(19, CAREER_TOP_GRADE_SCORE)
            + f_varint(20, CAREER_CUR_GRADE_SCORE)
            + f_varint(21, 11)                  # old_leisure_rank
            + f_varint(22, 11)                  # leisure_rank
            + f_varint(23, 1104)                # old_leisure_score
            + f_varint(24, 1125)                # leisure_score
            + f_varint(25, 0)                   # has_leisure_prize
            + f_varint(26, 0)                   # has_leisure_settle
            + f_varint(27, 0))                  # grading_cur_count


def his_career_info_res_body(req_body):
    """6803 his_career_info_res for historical season selection."""
    fields = _parse_varints(req_body)
    season_id = fields.get(1, 1) or 1
    player_id = fields.get(2, ACCOUNT_ID) or ACCOUNT_ID
    body = (f_varint(1, 0)
            + f_varint(2, season_id)
            + f_varint(3, CAREER_CUR_SEG)      # final_seg
            + f_varint(4, CAREER_TOP_SEG)      # top_seg
            + career_battle_infos_body(field=5)
            + career_role_employs_body(field=6)
            + _repeated(7, (146, 101, 105, 107, 109))
            + f_varint(8, CAREER_CUR_STARS)
            + f_varint(9, CAREER_TOP_STARS)
            + f_varint(10, CAREER_CUR_RANK_POS)
            + f_varint(11, CAREER_TOP_RANK_POS)
            + f_varint(12, CAREER_CUR_DIVISION_SCORE)
            + f_varint(13, CAREER_TOP_DIVISION_SCORE)
            + f_varint(14, CAREER_CUR_GRADE_SCORE)
            + f_varint(15, CAREER_TOP_GRADE_SCORE)
            + f_varint(16, CAREER_SUPER_STRING_COUNT)
            + f_varint(17, 0)                  # leisure_freq_game_mode
            + f_varint(18, 11)                 # cur_leisure_rank
            + f_varint(19, 1125)               # cur_leisure_score
            + f_varint(20, 11)                 # top_history_leisure_rank
            + f_varint(21, 1125)               # top_history_leisure_score
            + f_varint(22, CAREER_TOP_SEG)     # his_top_rank
            + f_varint(24, CAREER_TOP_RANK_POS)
            + f_varint(25, player_id)
            + f_varint(26, 3)                  # cur_leisure_star
            + f_varint(27, 4))                 # top_history_leisure_star
    return body


def career_battle_data_res_body(req_body):
    """6843 career_get_battle_data_res (mobile battle stats page)."""
    fields = _parse_varints(req_body)
    season_id = fields.get(1, SEASON_ID) or SEASON_ID
    target = fields.get(2, ACCOUNT_ID) or ACCOUNT_ID
    return (f_varint(1, 0)
            + f_varint(2, season_id)
            + f_varint(3, target)
            + career_battle_infos_body(field=4)
            + f_varint(5, CAREER_CUR_SEG)      # cur_season_seg
            + f_varint(6, 0))                  # last_play_game_mode: use default


# Match-history fixtures shown in the profile's MATCH HISTORY tab.
MATCH_RECORDS = (
    dict(game_mode=5, play_mode=2, room_mode_type=103, map_id=201,
         scores=(7, 5), my_team=1, winner_team=(1,), time_offset=3600,
         room_id=900001, fight_time=1320, attack_camp_id=1,
         my_ranking=1, can_switch_camp=1, divison_score=1125,
         old_division_score=1104, role_id=146, kill_num=24, dead_num=15,
         assists_num=6, ps=32, combat_evaluation=32.5),
    dict(game_mode=5, play_mode=2, room_mode_type=103, map_id=202,
         scores=(4, 7), my_team=1, winner_team=(2,), time_offset=7200,
         room_id=900002, fight_time=1465, attack_camp_id=1,
         my_ranking=2, can_switch_camp=1, divison_score=1104,
         old_division_score=1125, role_id=146, kill_num=18, dead_num=19,
         assists_num=5, ps=27, combat_evaluation=27.4),
    dict(game_mode=2, play_mode=2, room_mode_type=102, map_id=200,
         scores=(7, 3), my_team=1, winner_team=(1,), time_offset=10800,
         room_id=900003, fight_time=1140, attack_camp_id=1,
         my_ranking=1, can_switch_camp=1, divison_score=0,
         old_division_score=0, role_id=101, kill_num=28, dead_num=11,
         assists_num=8, ps=36, combat_evaluation=35.8),
    dict(game_mode=1, play_mode=1, room_mode_type=102, map_id=112,
         scores=(40, 32), my_team=1, winner_team=(1,), time_offset=18000,
         room_id=900004, fight_time=980, attack_camp_id=1,
         my_ranking=1, can_switch_camp=1, divison_score=0,
         old_division_score=0, role_id=105, kill_num=21, dead_num=9,
         assists_num=7, ps=31, combat_evaluation=31.2),
)

MATCH_BOTS = (
    (2000000001, "Astra", 101),
    (2000000002, "Borealis", 105),
    (2000000003, "Cinder", 107),
)
MATCH_TEAMS = (ACCOUNT_ID, 2000000001, 2000000002, 2000000003)


def standings_title_body(rec, room_id=None, now=None):
    t = int(now if now is not None else time.time()) - rec["time_offset"]
    rid = room_id if room_id is not None else rec["room_id"]
    body = (f_varint(1, rec["game_mode"])
            + f_varint(2, rec["play_mode"])
            + f_varint(3, rec["map_id"])
            + _repeated(4, rec["scores"])
            + f_varint(5, rec["my_team"])
            + _repeated(6, rec["winner_team"])
            + f_varint(7, t)
            + f_varint(8, rid)
            + f_varint(9, rec["fight_time"])
            + _repeated(10, MATCH_TEAMS)
            + f_varint(11, rec["attack_camp_id"])
            + f_varint(12, rec["my_ranking"])
            + f_varint(13, rec["can_switch_camp"])
            + f_varint(14, rec["divison_score"])
            + f_varint(15, rec["old_division_score"])
            + f_varint(16, rec["role_id"])
            + f_varint(17, rec["kill_num"])
            + f_varint(18, rec["dead_num"])
            + f_varint(19, rec["assists_num"])
            + f_varint(20, rec["ps"])
            + f_varint(21, 0)                 # is_setup_match
            + f_varint(22, rec["room_mode_type"]))
    body += f_float(24, rec["combat_evaluation"])
    return body


def standings_list_res_body(req_body):
    """7101 standings_list_res: recent match-history rows + mode filters."""
    fields = _parse_varints(req_body)
    player_id = fields.get(1, ACCOUNT_ID) or ACCOUNT_ID
    index = fields.get(2, 1) or 1
    f_game_mode = fields.get(3, 0) or 0
    f_mode_type = fields.get(4, 0) or 0
    f_play_mode = fields.get(5, 0) or 0
    selected = [
        r for r in MATCH_RECORDS
        if (not f_game_mode or r["game_mode"] == f_game_mode)
        and (not f_mode_type or r["room_mode_type"] == f_mode_type)
        and (not f_play_mode or r["play_mode"] == f_play_mode)
    ]
    if not selected:
        selected = list(MATCH_RECORDS)
    # Page index is echoed via a room_id offset so paging never duplicates
    # an existing id; page 1 uses the base fixtures.
    page_offset = max(0, int(index) - 1) * 100000
    now = time.time()
    body = f_varint(1, 0)
    seen_modes = []
    for rec in selected:
        body += f_msg(2, standings_title_body(
            rec, room_id=rec["room_id"] + page_offset, now=now))
        key = (rec["game_mode"], rec["room_mode_type"], rec["play_mode"])
        if key not in seen_modes:
            seen_modes.append(key)
    for gm, mtype, pmode in seen_modes:
        num = sum(1 for r in selected if r["game_mode"] == gm
                  and r["room_mode_type"] == mtype
                  and r["play_mode"] == pmode)
        body += f_msg(3, f_varint(1, gm) + f_varint(2, num)
                      + f_varint(3, mtype) + f_varint(4, pmode))
    body += f_varint(4, player_id)
    return body


def player_settle_body(pid, nick, team, role_id, rec, idx, won, now):
    kills = max(0, rec["kill_num"] - idx * 3)
    deaths = max(1, rec["dead_num"] - idx)
    assists = max(0, rec["assists_num"] - idx)
    damage = 4200 - idx * 420
    win_type = 1 if won else 2   # EWinType: WinType_WIN=1, WinType_LOSE=2
    combat = rec["combat_evaluation"] - idx * 2.25
    body = (f_varint(1, pid)
            + f_varint(2, team)
            + f_varint(3, kills)
            + f_varint(4, 0)                          # relive_num
            + f_varint(5, assists)
            + f_varint(6, deaths)
            + f_varint(7, 1800 - idx * 170)           # scores
            + f_varint(8, damage)
            + f_varint(9, 0)                          # cures
            + f_varint(10, 0)                         # on_hook
            + f_varint(11, win_type)
            + f_varint(12, 1 if idx == 0 and won else 0)  # mvp
            + f_varint(13, 3200 + idx * 120)          # res_score
            + f_varint(14, max(4, kills // 2))
            + f_varint(15, max(8, kills * 2))
            + f_str(17, nick)
            + f_varint(18, 1)                         # icon
            + f_varint(19, 2 if idx == 0 else 1)      # place_bomb_num
            + f_varint(20, 3 if idx == 0 else 1)      # remove_bomb_num
            + f_varint(21, role_id)
            + f_varint(22, 0)                         # mine
            + f_varint(23, 0)                         # defeat_num
            + f_varint(24, 0)                         # escape_num
            + f_varint(25, 0)                         # smvp
            + f_varint(27, 420 + idx * 30)            # car_forward_time
            + f_varint(28, 180 + idx * 20)            # car_back_time
            + f_varint(29, 600)                       # car_useful_time
            + f_varint(30, 8)                         # skill_assist
            + f_varint(31, 15)                        # skill_hit
            + f_varint(32, 3600)                      # bear_damage
            + f_varint(33, 420)                       # personal_score
            + f_varint(34, 160)                       # strategy_score
            + f_varint(35, 300)                       # teamwork_score
            + f_varint(36, 0)                         # from_team_id
            + f_varint(37, 0)                         # hu_num
            + f_varint(38, 0)                         # survival
            + f_varint(40, idx + 1)                   # pos_num
            + f_varint(45, 5)                         # total_bomb_cnt
            + f_varint(46, 310)                       # personal_tech_score
            + f_varint(47, 260)                       # team_coop_score
            + f_varint(52, 1)                         # sex
            + f_varint(54, 0)                         # occupy_score
            + f_varint(55, 0)                         # tvp
            + f_float(56, combat)
            + f_varint(58, 420)                       # accu_personal_score
            + f_varint(59, 300)                       # accu_teamwork_score
            + f_float(60, combat - 1.5)
            + f_float(61, combat + 1.0))
    return body


def standings_info_res_body(req_body):
    """7103 standings_info_res: detail panel for a clicked match record."""
    fields = _parse_varints(req_body)
    room_id = fields.get(2, 900001) or 900001
    now = time.time()
    rec = dict(MATCH_RECORDS[0])
    page_offset = 0
    for r in MATCH_RECORDS:
        if r["room_id"] == room_id:
            rec = dict(r)
            break
    if rec["room_id"] != room_id and room_id > 900000:
        # Page-offset room id: strip the page offset.
        page_offset = ((room_id - 900001) // 100000) * 100000
        base = 900001 + (room_id - 900001) % 100000
        for r in MATCH_RECORDS:
            if r["room_id"] == base:
                rec = dict(r)
                break
        rec["room_id"] = room_id
    winner = rec["winner_team"][0] if rec["winner_team"] else 0
    players = [(ACCOUNT_ID, player.nick(), 1, rec["role_id"])]
    for i, (pid, nick, role_id) in enumerate(MATCH_BOTS):
        players.append((pid, nick, 1 if i == 0 else 2, role_id))
    player_bodies = []
    for idx, (pid, nick, team, role_id) in enumerate(players):
        player_bodies.append(player_settle_body(
            pid, nick, team, role_id, rec, idx, team == winner, now))
    players_bytes = b"".join(f_msg(1, b) for b in player_bodies)
    # One FINAL round carrying the same player list keeps the detail
    # panel's round selector and InitBattleRecordDataPanelCmd happy.
    # round_settle_info.players is field 2 (not 1 like standings_info).
    round_msg = f_varint(1, 0) + b"".join(f_msg(2, b) for b in player_bodies)
    standings = players_bytes + f_msg(2, round_msg)
    return f_varint(1, 0) + f_msg(2, standings) + f_varint(3, room_id)


def unlock_syncs():
    """All notifications that grant owned content after login."""
    sends = [
        (2076, role_unlock_body()),
        (2084, role_skin_unlock_body()),
        (6101, role_prepare_sync_body()),
        (7996, f_msg(2, salon_playerinfo_body())),
        (8002, salon_roles_ntf_body()),
        (7406, all_task_progress_body()),
        (5051, bag_unlock_body()),
        (6840, header_icon_body()),
        (13602, chat_bubble_body()),
        (6403, vcard_resource_body()),
        (7410, battlepass_season_ntf_body()),
        (7400, battlepass_info_ntf_body()),
        (7405, battlepass_vip_body()),
        # Native guide state: mark target/forced guide lists empty, and mark
        # every frontend guide battle as finished (6 = PushCardGuidance) so
        # RankRoomMobileMediator:OnClickButtonStart goes to matchmaking
        # instead of replaying the PushCar guidance.
        (2419, b""),
        (2462, b""),
        (2482, guide_battle_list_ntf_body()),
    ]
    sends.extend((2097, body) for body in voice_unlock_bodies())
    return sends


def login_res():
    body = f_varint(1, 0)            # code = success
    body += f_varint(2, ACCOUNT_ID)  # account_id
    body += f_msg(3, player_msg())   # player
    return body


MSG_NAMES = {
    1001: "NID_HEARTBEAT_REQ", 1002: "NID_HEARTBEAT_RES",
    2001: "NID_GET_TOKEN_REQ", 2002: "NID_GET_TOKEN_RES",
    2003: "NID_GET_LOBBY_INFO_REQ", 2004: "NID_GET_LOBBY_INFO_RES",
    2051: "NID_LOGIN_REQ", 2052: "NID_LOGIN_RES",
    2057: "NID_INIT_STATE_SYNC_FINISH_NTF", 2060: "NID_PLAYER_SYNC_NTF",
    2063: "NID_PLAYER_CREATE_REQ", 2064: "NID_PLAYER_CREATE_RES",
    2406: "NID_PLAYER_RENAME_REQ", 2407: "NID_PLAYER_RENAME_RES",
    5067: "NID_BAG_MOD_NAME_REQ", 5068: "NID_BAG_MOD_NAME_RES",
    2122: "NID_ROLE_SELECT_FLUTTER_REQ", 2123: "NID_ROLE_SELECT_FLUTTER_RES",
    2304: "NID_GET_PLAYER_SETTING_REQ", 2305: "NID_GET_PLAYER_SETTING_RES",
    6200: "NID_ATTRIBUTE_SYNC_NTF",
    6900: "NID_ACHIEVEMENT_LIST_REQ", 6901: "NID_ACHIEVEMENT_LIST_RES",
    11132: "NID_FRIEND_SOCIAL_LIST_REQ", 11133: "NID_FRIEND_SOCIAL_LIST_RES",
    11518: "NID_SHOP_CFG_DATA_REQ", 11519: "NID_SHOP_CFG_DATA_RES",
    11520: "NID_SHOP_LIMIT_DATA_REQ", 11521: "NID_SHOP_LIMIT_DATA_RES",
    11545: "NID_SHOP_DAILY_RANDOM_REQ", 11546: "NID_SHOP_DAILY_RANDOM_RES",
    11549: "NID_PAY_DIRECTLY_GOODS_CFGS_REQ", 11550: "NID_PAY_DIRECTLY_GOODS_CFGS_RES",
    11601: "NID_RECHARGE_COMMODITY_SYNC_REQ", 11602: "NID_RECHARGE_COMMODITY_SYNC_RES",
    8020: "NID_SALON_GET_MESSAGE_REQ", 8021: "NID_SALON_GET_MESSAGE_RES",
    11901: "NID_GET_LOTTERY_INFO_REQ", 11902: "NID_GET_LOTTERY_INFO_RES",
    11903: "NID_DO_LOTTERY_REQ", 11904: "NID_DO_LOTTERY_RES",
    11905: "NID_GET_LOTTERY_PROB_REQ", 11906: "NID_GET_LOTTERY_PROB_RES",
    11907: "NID_LOTTERY_INFO_NTF", 11908: "NID_GET_LOTTERY_HISTORY_REQ",
    11909: "NID_GET_LOTTERY_HISTORY_RES", 11910: "NID_LOTTERY_CONFIG_NTF",
    11911: "NID_LOTTERY_SELECT_UP_REQ", 11912: "NID_LOTTERY_SELECT_UP_RES",
    11913: "NID_LOTTERY_UP_LOTTERY_LIST_REQ",
    11914: "NID_LOTTERY_UP_LOTTERY_LIST_RES",
    11915: "NID_LOTTERY_CHOOSE_DIRECTION_REQ",
    11916: "NID_LOTTERY_CHOOSE_DIRECTION_RES",
}


# REQ -> RES id for every NID_*_REQ with a matching NID_*_RES
# (generated from work/enum_map.json). Used for the generic
# "code=0, empty payload" fallback so unknown lobby panels at least
# get a well-formed response instead of hanging.
REQ2RES = {
    1001: 1002,
    1003: 1004,
    1051: 1052,
    1053: 1054,
    1100: 1101,
    1102: 1103,
    1104: 1105,
    1106: 1107,
    1108: 1109,
    1999: 2000,
    2001: 2002,
    2003: 2004,
    2005: 2006,
    2007: 2008,
    2009: 2010,
    2011: 2012,
    2015: 2016,
    2047: 2048,
    2049: 2050,
    2051: 2052,
    2053: 2054,
    2063: 2064,
    2067: 2068,
    2069: 2070,
    2073: 2071,
    2074: 2075,
    2077: 2078,
    2079: 2080,
    2082: 2083,
    2085: 2086,
    2090: 2091,
    2101: 2102,
    2103: 2104,
    2105: 2106,
    2107: 2108,
    2110: 2111,
    2112: 2113,
    2120: 2121,
    2122: 2123,
    2150: 2151,
    2152: 2153,
    2300: 2301,
    2302: 2303,
    2304: 2305,
    2310: 2311,
    2313: 2314,
    2316: 2317,
    2351: 2352,
    2353: 2354,
    2361: 2362,
    2401: 2402,
    2404: 2405,
    2406: 2407,
    2408: 2409,
    2410: 2411,
    2412: 2413,
    2414: 2415,
    2417: 2418,
    2421: 2422,
    2430: 2431,
    2433: 2434,
    2450: 2451,
    2452: 2453,
    2454: 2455,
    2460: 2461,
    2463: 2464,
    2470: 2471,
    2473: 2474,
    2480: 2481,
    3001: 3002,
    3003: 3004,
    3010: 3011,
    3100: 3101,
    4001: 4002,
    4003: 4004,
    4005: 4006,
    4007: 4008,
    4009: 4010,
    4011: 4012,
    4013: 4014,
    4015: 4016,
    4024: 4025,
    4029: 4030,
    4032: 4033,
    4034: 4035,
    4036: 4037,
    4039: 4040,
    4041: 4042,
    4043: 4044,
    4046: 4047,
    4049: 4050,
    4052: 4053,
    4055: 4056,
    4057: 4058,
    4060: 4061,
    4063: 4064,
    4066: 4067,
    4068: 4069,
    4070: 4071,
    4074: 4075,
    4076: 4077,
    4080: 4081,
    4090: 4091,
    4101: 4102,
    4103: 4104,
    4201: 4202,
    4203: 4204,
    4205: 4206,
    4208: 4209,
    4302: 4303,
    4304: 4305,
    4306: 4307,
    4308: 4309,
    4401: 4402,
    4403: 4404,
    4407: 4408,
    4409: 4410,
    4501: 4502,
    4503: 4504,
    4506: 4507,
    5003: 5004,
    5053: 5054,
    5055: 5066,
    5067: 5068,
    5069: 5070,
    5071: 5072,
    5073: 5074,
    5076: 5077,
    6001: 6002,
    6103: 6104,
    6105: 6106,
    6107: 6108,
    6109: 6110,
    6112: 6113,
    6115: 6116,
    6117: 6118,
    6120: 6121,
    6122: 6123,
    6140: 6141,
    6142: 6143,
    6150: 6151,
    6162: 6163,
    6164: 6165,
    6166: 6167,
    6202: 6203,
    6302: 6303,
    6304: 6305,
    6306: 6307,
    6309: 6310,
    6401: 6402,
    6405: 6406,
    6407: 6408,
    6501: 6502,
    6503: 6504,
    6505: 6506,
    6610: 6611,
    6702: 6703,
    6704: 6705,
    6800: 6801,
    6802: 6803,
    6804: 6805,
    6806: 6807,
    6808: 6809,
    6810: 6811,
    6812: 6813,
    6814: 6815,
    6816: 6817,
    6818: 6819,
    6820: 6821,
    6824: 6825,
    6826: 6827,
    6828: 6829,
    6830: 6831,
    6833: 6834,
    6836: 6837,
    6838: 6839,
    6842: 6843,
    6850: 6851,
    6852: 6853,
    6900: 6901,
    6902: 6903,
    6904: 6905,
    7001: 7002,
    7100: 7101,
    7102: 7103,
    7106: 7107,
    7108: 7109,
    7110: 7111,
    7121: 7122,
    7150: 7151,
    7200: 7201,
    7203: 7204,
    7205: 7206,
    7210: 7211,
    7212: 7214,
    7401: 7402,
    7403: 7404,
    7407: 7408,
    7411: 7412,
    7413: 7414,
    7421: 7422,
    7423: 7424,
    7801: 7802,
    7803: 7804,
    7805: 7806,
    7807: 7808,
    7809: 7810,
    7997: 7998,
    7999: 8000,
    8003: 8004,
    8005: 8006,
    8008: 8009,
    8020: 8021,
    8023: 8024,
    8050: 8051,
    8052: 8053,
    8054: 8055,
    8064: 8065,
    8066: 8067,
    9001: 9002,
    9003: 9004,
    9005: 9006,
    9007: 9008,
    9009: 9010,
    9011: 9012,
    9015: 9016,
    9017: 9018,
    9019: 9020,
    9021: 9022,
    9023: 9024,
    9026: 9027,
    9028: 9029,
    9030: 9031,
    9033: 9034,
    9036: 9037,
    9039: 9040,
    9042: 9043,
    9045: 9046,
    9048: 9049,
    9052: 9053,
    11099: 11100,
    11103: 11104,
    11106: 11107,
    11109: 11110,
    11111: 11112,
    11114: 11115,
    11116: 11117,
    11118: 11119,
    11120: 11121,
    11122: 11123,
    11125: 11126,
    11127: 11128,
    11130: 11131,
    11132: 11133,
    11134: 11135,
    11136: 11137,
    11138: 11139,
    11140: 11141,
    11151: 11152,
    11155: 11156,
    11157: 11158,
    11161: 11162,
    11170: 11171,
    11201: 11202,
    11203: 11204,
    11205: 11206,
    11207: 11208,
    11209: 11210,
    11301: 11302,
    11307: 11308,
    11311: 11312,
    11351: 11352,
    11353: 11354,
    11355: 11356,
    11359: 11360,
    11361: 11362,
    11364: 11365,
    11367: 11368,
    11370: 11371,
    11372: 11373,
    11401: 11402,
    11404: 11405,
    11406: 11407,
    11408: 11409,
    11411: 11412,
    11413: 11414,
    11503: 11504,
    11505: 11506,
    11507: 11508,
    11509: 11510,
    11511: 11512,
    11513: 11514,
    11515: 11516,
    11518: 11519,
    11520: 11521,
    11522: 11523,
    11526: 11527,
    11531: 11532,
    11533: 11534,
    11535: 11536,
    11537: 11538,
    11540: 11541,
    11543: 11544,
    11545: 11546,
    11549: 11550,
    11552: 11553,
    11555: 11556,
    11557: 11558,
    11601: 11602,
    11603: 11604,
    11605: 11606,
    11607: 11608,
    11609: 11610,
    11701: 11702,
    11801: 11802,
    11813: 11814,
    11815: 11816,
    11817: 11818,
    11819: 11820,
    11901: 11902,
    11903: 11904,
    11905: 11906,
    11908: 11909,
    11911: 11912,
    11913: 11914,
    11915: 11916,
    12001: 12002,
    12006: 12007,
    12101: 12102,
    12103: 12104,
    12105: 12106,
    12123: 12124,
    12201: 12202,
    12251: 12252,
    12253: 12254,
    12261: 12262,
    12263: 12264,
    12265: 12266,
    12267: 12268,
    12271: 12272,
    12273: 12274,
    12275: 12276,
    12301: 12302,
    12303: 12304,
    12351: 12352,
    12353: 12354,
    12355: 12356,
    12400: 12401,
    12402: 12403,
    12404: 12405,
    12406: 12407,
    12501: 12502,
    12503: 12504,
    12510: 12511,
    12512: 12513,
    12514: 12515,
    12516: 12517,
    12520: 12521,
    12522: 12523,
    12524: 12525,
    12526: 12527,
    12537: 12538,
    12539: 12540,
    12542: 12543,
    12544: 12545,
    12546: 12547,
    12550: 12551,
    12552: 12553,
    12560: 12561,
    12562: 12563,
    12600: 12601,
    12603: 12604,
    12700: 12701,
    12720: 12721,
    12722: 12723,
    12724: 12725,
    12726: 12727,
    12730: 12731,
    12732: 12733,
    12734: 12735,
    12750: 12751,
    12752: 12753,
    12754: 12755,
    12756: 12757,
    12758: 12759,
    12760: 12761,
    12800: 12801,
    12802: 12803,
    12850: 12851,
    12853: 12854,
    12855: 12856,
    12858: 12859,
    12860: 12861,
    12862: 12863,
    12864: 12865,
    12867: 12868,
    12869: 12870,
    12871: 12872,
    12873: 12874,
    12875: 12876,
    12877: 12878,
    12881: 12882,
    12883: 12884,
    12886: 12887,
    12890: 12891,
    12892: 12893,
    12894: 12895,
    12896: 12897,
    12900: 12901,
    12910: 12911,
    12912: 12913,
    12914: 12915,
    12916: 12917,
    12918: 12919,
    12920: 12921,
    12922: 12923,
    12924: 12925,
    13000: 13001,
    13002: 13003,
    13004: 13005,
    13020: 13021,
    13025: 13026,
    13027: 13028,
    13030: 13031,
    13032: 13033,
    13034: 13035,
    13100: 13101,
    13103: 13104,
    13105: 13106,
    13110: 13111,
    13113: 13114,
    13115: 13116,
    13118: 13119,
    13120: 13121,
    13122: 13123,
    13125: 13126,
    13200: 13201,
    13202: 13203,
    13400: 13401,
    13403: 13404,
    13500: 13501,
    13503: 13504,
    13510: 13511,
    13513: 13514,
    13520: 13521,
    13530: 13531,
    13533: 13534,
    13600: 13601,
    13603: 13604,
    14000: 14001,
    14002: 14003,
    14004: 14005,
    14006: 14007,
    14008: 14009,
    14010: 14011,
    14012: 14013,
    14014: 14015,
    14016: 14017,
    14018: 14019,
    14020: 14021,
    14023: 14024,
    14025: 14026,
    14028: 14029,
    14034: 14035,
    14036: 14037,
    14040: 14041,
    14501: 14502,
    14504: 14505,
    14506: 14507,
    14508: 14509,
    14510: 14511,
    14521: 14522,
    14523: 14524,
    14525: 14526,
    14527: 14528,
    14529: 14530,
    14531: 14532,
    14533: 14534,
    14601: 14602,
    14603: 14604,
    14605: 14606,
    14650: 14651,
}

def friend_social_list_res(body):
    sync_type = 0
    for n, wt, v in pb_parse(body):
        if n == 1 and wt == 0:
            sync_type = v
    # code=0, sync_type, is_end=true (no friends)
    return f_varint(1, 0) + f_varint(2, sync_type) + f_varint(5, 1)


def player_setting_res(body):
    player_id = ACCOUNT_ID
    for n, wt, v in pb_parse(body):
        if n == 1 and wt == 0:
            player_id = v
    return f_varint(1, 0) + f_varint(2, player_id)


def achievement_list_res(body):
    return f_varint(1, 0)


def credit_info():
    """player_credit: healthy score, ban chat time 0 (nil here crashes
    CreditScoreProxy.lua:204 os.difftime)."""
    return (f_varint(1, 0)      # is_appoint_level
            + f_varint(2, 100)  # credit_score
            + f_varint(3, 100)  # credit_voice_point
            + f_varint(4, 0))   # credit_ban_chat_time




# ===========================================================================
# Birthday / settings persistence, world+area chat, inbox, store, events,
# season quests, inventory actions, rankings and badge (role proficiency).
# ===========================================================================
def _int_value(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _signed_int64(value):
    value = int(value or 0) & ((1 << 64) - 1)
    if value >= (1 << 63):
        value -= (1 << 64)
    return value


def _setting_item_body(key, value):
    return f_varint(1, int(key)) + f_varint(2, int(value))


def saved_settings():
    raw = player.section("settings", {})
    out = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            try:
                key = int(k)
                val = int(v)
            except (TypeError, ValueError):
                continue
            if key > 0:
                out[key] = val
    return out


def merge_saved_settings(items):
    def mutate(data):
        if not isinstance(data, dict):
            data = {}
        for key, value in items:
            if int(key) > 0:
                data[str(int(key))] = int(value)
        return data
    return player.update_section("settings", mutate, {})


def settings_sync_ntf_body():
    """2062 setting_sync_ntf: InitFlag + every persisted client setting."""
    items = [(0, 1)]
    saved = saved_settings()
    items.extend(sorted(saved.items()))
    body = b"".join(f_msg(1, _setting_item_body(k, v))
                    for k, v in items)
    return body + f_varint(2, 1)


def setting_sync_res_body(req_body):
    fields = _parse_varints(req_body)
    key = fields.get(1, 0)
    saved = saved_settings()
    items = []
    if key == 0:
        items.append((0, 1))
        items.extend(sorted(saved.items()))
    elif key in saved:
        items.append((key, saved[key]))
    body = f_varint(1, 0)
    body += b"".join(f_msg(2, _setting_item_body(k, v))
                     for k, v in items)
    return body + f_varint(3, 1)


def setting_update_res_body(req_body):
    items = []
    for raw in parse_repeated_msgs(req_body, 1):
        f = _parse_varints(raw)
        key = f.get(1, 0)
        if key > 0:
            items.append((key, _signed_int64(f.get(2, 0))))
    if items:
        merge_saved_settings(items)
    return f_varint(1, 0)


PLAYER_SETTING_COUNT = 15


def saved_player_settings():
    raw = player.section("player_settings", {})
    out = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            try:
                key = int(k)
                val = _signed_int64(v)
            except (TypeError, ValueError):
                continue
            if 0 <= key < PLAYER_SETTING_COUNT:
                out[key] = val
    return out


def player_settings_array():
    saved = saved_player_settings()
    return [int(saved.get(i, 0)) for i in range(PLAYER_SETTING_COUNT)]


def set_player_setting_res_body(req_body):
    keys = [int(k) for k in parse_repeated_ints(req_body, 1)]
    values = [_signed_int64(v) for v in parse_repeated_ints(req_body, 2)]
    pairs = list(zip(keys, values))

    def mutate(data):
        if not isinstance(data, dict):
            data = {}
        for key, value in pairs:
            if 0 <= int(key) < PLAYER_SETTING_COUNT:
                data[str(int(key))] = int(value)
        return data
    if pairs:
        player.update_section("player_settings", mutate, {})
    arr = player_settings_array()
    return f_varint(1, 0) + _repeated(2, arr)


def get_player_setting_res_body(req_body):
    pid = _int_value(_parse_varints(req_body).get(1, ACCOUNT_ID), ACCOUNT_ID)
    return (f_varint(1, 0) + f_varint(2, pid)
            + _repeated(3, player_settings_array()))


def player_birthday():
    return _int_value(player.section("birthday", 0), 0)


def set_player_birthday(value):
    value = max(0, int(value or 0))
    player.set_section("birthday", value)
    return value


# ---- world / area / language public chat ----------------------------------
CHAT_TYPE_WORLD = 1
CHAT_TYPE_LOCATION = 7
CHAT_TYPE_LANGUAGE = 9
CHAT_MAX_HISTORY = 100


def _chat_channel_id(chat_type, sub_type, num=1, war_zone=0):
    return (int(chat_type) * 10000000 + int(war_zone) * 1000000
            + int(sub_type) * 100 + int(num))


CHAT_WORLD_CHANNELS = [_chat_channel_id(CHAT_TYPE_WORLD, i, 1)
                       for i in range(1, 6)]
# I18N build (Client_Dist_Mobile_I18N, PM_I18N = true): regional channels
# use the two-digit RegionChannelId from CyRegionChannelNameTableRow;
# subtype 6 (US / default) must be present, otherwise the Lua chat channel
# handler calls GetRegionNameByID(subtype) == nil and aborts before
# CreateChatHistory() runs.
CHAT_REGION_CHANNELS = [
    _chat_channel_id(CHAT_TYPE_LOCATION, i, 1)
    for i in (6, 1, 2, 3, 4, 5)
]
CHAT_LANGUAGE_CHANNELS = [
    _chat_channel_id(CHAT_TYPE_LANGUAGE, i, 1, war_zone=1)
    for i in range(1, 10)
]
CHAT_DEFAULT_WORLD = CHAT_WORLD_CHANNELS[0]
CHAT_DEFAULT_REGION = CHAT_REGION_CHANNELS[0]
CHAT_DEFAULT_LANGUAGE = _chat_channel_id(CHAT_TYPE_LANGUAGE, 2, 1,
                                         war_zone=1)


def _chat_seed_messages(now):
    return {
        str(CHAT_DEFAULT_WORLD): [
            {"player_id": 510000001, "msg": "Welcome to the world channel! GLHF~",
             "nick": "Astra", "time": now - 180, "icon": DEFAULT_HEAD_ICON,
             "vc_border_id": 0, "bubble_id": 0,
             "icon_frame": DEFAULT_HEAD_FRAME, "level": 52},
            {"player_id": 510000002, "msg": "Anyone up for a ranked match?",
             "nick": "Borealis", "time": now - 60, "icon": DEFAULT_HEAD_ICON + 1,
             "vc_border_id": 0, "bubble_id": 0,
             "icon_frame": DEFAULT_HEAD_FRAME, "level": 38},
        ],
        str(CHAT_DEFAULT_REGION): [
            {"player_id": 510000003, "msg": "Hello from the regional channel!",
             "nick": "Vesper", "time": now - 90, "icon": DEFAULT_HEAD_ICON + 2,
             "vc_border_id": 0, "bubble_id": 0,
             "icon_frame": DEFAULT_HEAD_FRAME, "level": 27},
        ],
        str(CHAT_DEFAULT_LANGUAGE): [
            {"player_id": 510000004, "msg": "Welcome! Feel free to chat here.",
             "nick": "Lumen", "time": now - 75, "icon": DEFAULT_HEAD_ICON + 3,
             "vc_border_id": 0, "bubble_id": 0,
             "icon_frame": DEFAULT_HEAD_FRAME, "level": 41},
        ],
    }


def chat_state():
    def mutate(data):
        if not isinstance(data, dict):
            data = {}
        if not data.get("seeded"):
            data["seeded"] = 1
            data["history"] = _chat_seed_messages(int(time.time()))
        if not isinstance(data.get("history"), dict):
            data["history"] = {}
        history = data["history"]
        deflang = str(CHAT_DEFAULT_LANGUAGE)
        if not history.get(deflang):
            # Older saves seeded the pre-migration default language channel;
            # ensure the current default (English, subtype 2) has its seed.
            history[deflang] = _chat_seed_messages(
                int(time.time()))[deflang]
        return data
    return player.update_section("chat", mutate, {})


def chat_history(channel):
    st = chat_state()
    raw = st.get("history", {}).get(str(int(channel)), [])
    return raw if isinstance(raw, list) else []


def chat_append(channel, msg):
    channel = int(channel)
    def mutate(data):
        if not isinstance(data, dict):
            data = {}
        if not data.get("seeded"):
            data["seeded"] = 1
            data["history"] = _chat_seed_messages(int(time.time()))
        history = data.get("history")
        if not isinstance(history, dict):
            history = {}
            data["history"] = history
        entries = history.get(str(channel))
        if not isinstance(entries, list):
            entries = []
        entries.append(msg)
        history[str(channel)] = entries[-CHAT_MAX_HISTORY:]
        return data
    player.update_section("chat", mutate, {})
    return chat_history(channel)


def chat_msg_item_body(m):
    return (f_varint(1, int(m.get("player_id", 0)))
            + f_str(2, str(m.get("msg", "")))
            + f_str(3, str(m.get("nick", "")))
            + f_varint(4, int(m.get("time", 0)))
            + f_varint(5, int(m.get("icon", 0)))
            + f_varint(6, int(m.get("vc_border_id", 0)))
            + f_varint(7, int(m.get("bubble_id", 0)))
            + f_varint(8, int(m.get("icon_frame", 0)))
            + f_varint(9, int(m.get("level", 1))))


def chat_type_info_body(channel, chat_type):
    return f_varint(1, int(channel)) + f_varint(2, int(chat_type))


def world_chat_channel_ntf_body():
    entries = [
        (CHAT_DEFAULT_WORLD, CHAT_TYPE_WORLD),
        (CHAT_DEFAULT_REGION, CHAT_TYPE_LOCATION),
        (CHAT_DEFAULT_LANGUAGE, CHAT_TYPE_LANGUAGE),
    ]
    return b"".join(f_msg(1, chat_type_info_body(ch, typ))
                    for ch, typ in entries)


def chat_player_body():
    return (f_varint(1, ACCOUNT_ID)
            + f_str(2, player.nick())
            + f_varint(3, get_head_icon())
            + f_varint(4, 0)
            + f_varint(5, 0)
            + f_varint(6, 0)
            + f_varint(7, 0)
            + f_varint(8, get_head_frame())
            + f_varint(9, player_level_value()))


def chat_group_info_ntf_body(channel, chat_type):
    """11304 chat_group_info_ntf for a default public channel.

    Mobile ChatMainPage only builds its public-channel history map when
    GetGroupChatList has at least one group; seeding the default World / Area
    / Language channels in ChatDataProxy this way makes all three tabs ready
    and keeps incoming messages displayable.
    """
    return (f_varint(1, int(channel))
            + f_str(2, "")
            + f_varint(3, int(chat_type))
            + f_msg(4, chat_player_body()))


def _chat_channels_for_type(chat_type):
    if chat_type == CHAT_TYPE_WORLD:
        return CHAT_WORLD_CHANNELS
    if chat_type == CHAT_TYPE_LOCATION:
        return CHAT_REGION_CHANNELS
    if chat_type == CHAT_TYPE_LANGUAGE:
        return CHAT_LANGUAGE_CHANNELS
    return []


def _chat_channel_count(channel):
    return len(chat_history(channel))


def world_chat_all_channel_res_body(req_body):
    chat_type = _int_value(_parse_varints(req_body).get(1, CHAT_TYPE_WORLD),
                           CHAT_TYPE_WORLD)
    channels = _chat_channels_for_type(chat_type)
    body = b""
    all_channel = 0
    for idx, ch in enumerate(channels):
        count = _chat_channel_count(ch) + (20 if idx == 0 else 0)
        body += f_msg(1, f_varint(1, int(ch)) + f_varint(2, count))
        if idx == 0:
            all_channel = ch
    return body + f_varint(2, int(all_channel))


def world_chat_modify_channel_res_body(req_body):
    new_channel = _int_value(_parse_varints(req_body).get(1, 0), 0)
    if new_channel <= 0:
        new_channel = CHAT_DEFAULT_WORLD
    return f_varint(1, 0) + f_varint(2, int(new_channel))


def _world_chat_send_req_fields(body):
    channel = _int_value(_parse_varints(body).get(2, 0), 0)
    item_body = b""
    for n, wt, v in pb_parse(body):
        if n == 1 and wt == 2:
            item_body = v
            break
    msg = pb_str(item_body, 2) if item_body else ""
    return channel, (msg or "")


def _self_chat_message(msg, now=None):
    return {
        "player_id": ACCOUNT_ID,
        "msg": msg,
        "nick": player.nick(),
        "time": int(now if now is not None else time.time()),
        "icon": get_head_icon(),
        "vc_border_id": 0,
        "bubble_id": 0,
        "icon_frame": get_head_frame(),
        "level": player_level_value(),
    }


def world_chat_send_res_body():
    return f_varint(1, 0) + f_varint(2, 0) + f_str(3, "")


def world_chat_recv_ntf_body(channel, msg):
    return f_msg(1, chat_msg_item_body(msg)) + f_varint(2, int(channel))


def world_chat_msgs_res_body(req_body, ctx):
    channel = _int_value(_parse_varints(req_body).get(1, 0), 0)
    history = chat_history(channel) if channel > 0 else []
    cursors = ctx.setdefault("chat_cursors", {})
    cursor = _int_value(cursors.get(str(channel), 0), 0)
    start = max(0, cursor)
    new_msgs = history[start:]
    cursors[str(channel)] = len(history)
    body = f_varint(1, 0)
    for m in new_msgs:
        body += f_msg(2, chat_msg_item_body(m))
    body += f_varint(3, int(channel))
    return body


# ---- KaPhone mail / character oath letters --------------------------------
def _default_oath_mails(now=None):
    now = int(time.time() if now is None else now)
    mails = {}
    for idx, (rid, _skin) in enumerate(unlocks.ROLES):
        mid = 900001 + idx
        name = getattr(unlocks, "ROLE_NAMES", {}).get(rid,
                                                       "Agent %d" % rid)
        send_time = now + (120 if rid == SHOW_ROLE_ID else -idx * 180)
        title = "Oath Letter from %s" % name
        content = (
            "To the one who holds my promise,\n\n"
            "However far the stars may scatter, my oath to you will never "
            "fade. Whenever you return to the apartment, I will be waiting "
            "there for you.\n\n"
            "— %s" % name
        )
        mails[str(mid)] = {
            "mail_id": mid,
            "type": 1,
            "sub_type": 0,
            "src_player_id": 900000000 + rid,
            "src_player_name": name,
            "send_time": send_time,
            "tar_player_id": ACCOUNT_ID,
            "title": title,
            "content": content,
            "attach_items": [
                {"item_id": 3, "item_count": 100, "expire_time": 0},
            ],
            "mail_state": 0,
            "attach_state": 0,
            "expire_time": now + 86400 * 30,
        }
    return mails


def mail_state():
    def mutate(data):
        if not isinstance(data, dict):
            data = {}
        if not data.get("seeded"):
            data["seeded"] = 1
            data["mails"] = _default_oath_mails(int(time.time()))
        if not isinstance(data.get("mails"), dict):
            data["mails"] = {}
        return data
    return player.update_section("mail", mutate, {})


def _mail_list():
    raw = mail_state().get("mails", {})
    out = []
    for k, v in raw.items():
        if isinstance(v, dict):
            vv = dict(v)
            vv["mail_id"] = _int_value(vv.get("mail_id", k), _int_value(k))
            out.append(vv)
    out.sort(key=lambda m: m["mail_id"])
    return out


def attach_item_body(item):
    return (f_varint(1, _int_value(item.get("item_id", 0)))
            + f_varint(2, _int_value(item.get("item_count", 0)))
            + f_varint(3, _int_value(item.get("expire_time", 0))))


def mail_info_body(m):
    body = (f_varint(1, _int_value(m.get("mail_id", 0)))
            + f_varint(2, _int_value(m.get("type", 1)))
            + f_varint(3, _int_value(m.get("sub_type", 0)))
            + f_varint(4, _int_value(m.get("src_player_id", 0)))
            + f_str(5, str(m.get("src_player_name", "")))
            + f_varint(6, _int_value(m.get("send_time", 0)))
            + f_varint(7, _int_value(m.get("tar_player_id", ACCOUNT_ID)))
            + f_str(8, str(m.get("title", "")))
            + f_str(9, str(m.get("content", ""))))
    for item in m.get("attach_items", []) or []:
        if isinstance(item, dict):
            body += f_msg(10, attach_item_body(item))
    body += (f_varint(12, _int_value(m.get("mail_state", 0)))
             + f_varint(13, _int_value(m.get("attach_state", 0)))
             + f_varint(14, _int_value(m.get("expire_time", 0))))
    return body


def mail_sync_ntf_body():
    msgs = _mail_list()
    body = b"".join(f_msg(1, mail_info_body(m)) for m in msgs)
    # finish=1 triggers the client's red-dot recount
    return body + f_varint(2, 1)


def mail_read_res_body(req_body):
    ids = [int(v) for v in parse_repeated_ints(req_body, 1)]
    id_set = set(ids)

    def mutate(data):
        mails = data.get("mails", {}) if isinstance(data, dict) else {}
        for k, m in mails.items():
            if not isinstance(m, dict):
                continue
            mid = _int_value(m.get("mail_id", k), _int_value(k))
            if mid in id_set:
                m["mail_state"] = 1
        return data
    if ids:
        player.update_section("mail", mutate, {})
    return f_varint(1, 0) + _repeated(2, ids)


def mail_delete_res_body(req_body):
    ids = [int(v) for v in parse_repeated_ints(req_body, 1)]
    id_set = set(ids)

    def mutate(data):
        mails = data.get("mails", {}) if isinstance(data, dict) else {}
        for k in list(mails.keys()):
            m = mails.get(k)
            mid = _int_value(m.get("mail_id", k) if isinstance(m, dict) else k,
                             _int_value(k))
            if mid in id_set:
                mails.pop(k, None)
        return data
    if ids:
        player.update_section("mail", mutate, {})
    return f_varint(1, 0) + _repeated(2, ids)


def mail_take_attach_result(req_body):
    """mail_attach_take_req -> (response body, changed bag items, attrs, obtained)."""
    ids = [int(v) for v in parse_repeated_ints(req_body, 1)]
    id_set = set(ids)
    taken = []

    def mutate(data):
        mails = data.get("mails", {}) if isinstance(data, dict) else {}
        for k, m in mails.items():
            if not isinstance(m, dict):
                continue
            mid = _int_value(m.get("mail_id", k), _int_value(k))
            if mid not in id_set:
                continue
            if _int_value(m.get("attach_state", 0)) == 0:
                for item in m.get("attach_items", []) or []:
                    if isinstance(item, dict):
                        taken.append(dict(item))
            m["attach_state"] = 1
            m["mail_state"] = 1
        return data
    if ids:
        player.update_section("mail", mutate, {})
    body = f_varint(1, 0)
    for item in taken:
        body += f_msg(2, attach_item_body(item))
    pairs = [(_int_value(it.get("item_id", 0), 0),
              _int_value(it.get("item_count", 0), 0)) for it in taken]
    changed, attrs, obtained = grant_items(pairs) if pairs else ([], [], [])
    return body, changed, attrs, obtained


def mail_attach_take_res_body(req_body):
    return mail_take_attach_result(req_body)[0]


def mail_send_res_body():
    return f_varint(1, 0)


def mail_load_res_body():
    return f_varint(1, 0)


# ---- Hermes store: config, hot list, limits and buying --------------------
# (goods_id, store_param, goods_page, price_currency, original_price, now_price,
#  goods_base_items)
# Store goods are priced in Bablo (currency 3 = CurrencyType_CRYSTAL /
# emCrystal attr 5), not Dream Tokens (currency 2 / emIdeal attr 9).
STORE_GOODS = [
    {"id": 20004, "param": 1, "page": 1, "currency": 3,
     "price": 200, "now": 120, "items": [(10001, 1)]},
    {"id": 20001, "param": 2, "page": 2, "currency": 3,
     "price": 1480, "now": 980,
     "items": [(20107103, 1), (10301104, 1), (31001003, 1)]},
    {"id": 20002, "param": 2, "page": 3, "currency": 3,
     "price": 980, "now": 680,
     "items": [(20132103, 1), (10102106, 1), (31001004, 1)]},
    {"id": 20003, "param": 2, "page": 4, "currency": 3,
     "price": 980, "now": 680,
     "items": [(20131102, 1), (10501103, 1), (31001005, 1)]},
]
STORE_GOODS_BY_ID = {g["id"]: g for g in STORE_GOODS}
STORE_LIMITS = {g["id"]: 1 for g in STORE_GOODS}


def store_state():
    def mutate(data):
        if not isinstance(data, dict):
            data = {}
        bought = data.get("bought")
        if not isinstance(bought, dict):
            bought = {}
        data["bought"] = bought
        return data
    return player.update_section("store", mutate, {})


def store_bought_count(goods_id):
    return _int_value(store_state().get("bought", {}).get(str(int(goods_id)), 0), 0)


def store_record_bought(goods_id, count):
    goods_id = int(goods_id)
    count = int(count)

    def mutate(data):
        if not isinstance(data, dict):
            data = {}
        bought = data.get("bought")
        if not isinstance(bought, dict):
            bought = {}
        key = str(goods_id)
        bought[key] = _int_value(bought.get(key, 0), 0) + count
        data["bought"] = bought
        return data
    return player.update_section("store", mutate, {})


def _price_detail_body(currency_id, amount):
    return f_varint(1, int(currency_id)) + f_varint(2, int(amount))


def shop_cfg_data_body(g, now):
    up = now - 86400 * 7
    down = now + 86400 * 30
    body = (f_varint(1, g["id"])
            + f_varint(2, 1)                 # EStoreType_HOT
            + f_varint(3, g["param"])
            + f_varint(4, up)
            + f_varint(5, down)
            + f_varint(6, g["id"])
            + f_varint(7, 1)
            + f_msg(8, _price_detail_body(g["currency"], g["now"]))
            + f_varint(10, 0)
            + _repeated(11, (1, 1, 1, 1))
            + f_varint(14, up)
            + f_varint(15, down)
            + f_msg(16, _price_detail_body(g["currency"], g["price"]))
            + f_varint(17, up)
            + f_varint(18, down))
    return body


def shop_cfg_data_res_body():
    now = int(time.time())
    body = f_varint(1, 0) + f_varint(2, 1)
    for g in STORE_GOODS:
        body += f_msg(3, shop_cfg_data_body(g, now))
    return body


def shop_limit_info_body(goods_id, count):
    return f_varint(1, int(goods_id)) + f_varint(2, int(count))


def shop_limit_data_res_body():
    body = f_varint(1, 0)
    for g in STORE_GOODS:
        body += f_msg(2, shop_limit_info_body(g["id"],
                                              store_bought_count(g["id"])))
    return body


def shop_limit_buy_ntf_body(goods_id):
    return f_msg(1, shop_limit_info_body(goods_id,
                                         store_bought_count(goods_id)))


def shop_daily_random_res_body():
    return f_varint(1, 0) + _repeated(2, [20004])


def shop_hermesdisplay_ntf_body():
    now = int(time.time())
    up = now - 86400 * 7
    down = now + 86400 * 30
    body = b""
    for g in STORE_GOODS:
        cfg = (f_varint(1, g["id"])
               + f_varint(2, g["page"])
               + _repeated(3, (1, 1, 1, 1))
               + f_str(4, "0")
               + f_varint(5, up)
               + f_varint(6, down)
               + f_varint(7, g["id"])
               + f_str(8, "")
               + f_varint(9, 1)
               + f_varint(10, 1)         # goods_label: 1 = hot-list
               + f_str(11, ""))
        body += f_msg(1, cfg)
    return body


def shop_buy_commodity_result(req_body):
    """shop_buy_commodity_req -> (response body, changed items, attrs, obtained)."""
    fields = _parse_varints(req_body)
    goods_id = _int_value(fields.get(1, 0), 0)
    count = max(1, _int_value(fields.get(2, 1), 1))
    g = STORE_GOODS_BY_ID.get(goods_id)
    if g is None:
        return f_varint(1, 1), [], [], []
    limit = STORE_LIMITS.get(goods_id, 0)
    if limit > 0 and store_bought_count(goods_id) + count > limit:
        return f_varint(1, 2), [], [], []
    currency_id = int(g.get("currency", 2))
    price = int(g.get("now", 0)) * count
    attrs = []
    if currency_id in CURRENCY_ITEM_ATTR:
        attr = CURRENCY_ITEM_ATTR[currency_id]
        if currency_balance(attr) < price:
            return f_varint(1, 3), [], [], []
        _currency_adjust_key(attr, -price)
        attrs.append(attr)
    store_record_bought(goods_id, count)
    items = [(int(iid), int(amt) * count) for iid, amt in g["items"]]
    changed, g_attrs, obtained = grant_items(items)
    attrs = sorted(set(attrs) | set(g_attrs))
    body = f_varint(1, 0)
    obtain = b""
    for item_id, amount in g["items"]:
        total = int(amount) * count
        body += f_msg(2, f_varint(1, int(item_id)) + f_varint(2, total))
        obtain += f_msg(1, f_varint(1, int(item_id)) + f_varint(2, total))
    body += f_msg(3, obtain)            # obtain_data.result_list
    return body, changed, attrs, obtained


def shop_buy_commodity_res_body(req_body):
    return shop_buy_commodity_result(req_body)[0]


def pay_directly_goods_cfgs_res_body():
    return f_varint(1, 0)


def recharge_commodity_sync_res_body():
    # Keep one valid recharge commodity so HermesProxy never iterates a nil
    # repeated field on login.
    info = (f_varint(1, 1)
            + f_varint(2, 1)               # ERechargeType_CRYSTAL
            + f_str(3, "CNY")
            + f_varint(4, 600)
            + f_str(5, "60 Crystals")
            + f_varint(6, 60))
    return f_varint(1, 0) + f_msg(2, info)


# ---- task state shared by Events / Season / Badge -------------------------
TASK_STATE_WAITING = 1
TASK_STATE_PROGRESSING = 2
TASK_STATE_FINISH = 4
TASK_STATE_PRIZE_TAKEN = 5

MAIN_TASK_TYPE = 7
SEVEN_TASK_TYPE = 8
DAY_TASK_TYPE = 1
WEEK_TASK_TYPE = 2
LOOP_TASK_TYPE = 3
PROF_TASK_TYPE = 10

_MAIN_BY_ID = {int(t["id"]): t for t in getattr(unlocks, "MAIN_TASKS", [])}
_SEVEN_BY_ID = {int(t["id"]): t for t in getattr(unlocks, "SEVEN_DAY_TASKS", [])}
_PROF_BY_ID = {int(t["id"]): t for t in getattr(unlocks, "ROLE_PROF_TASKS", [])}
_DAY_BY_ID = {int(t["id"]): t for t in getattr(unlocks, "BP_DAY_TASKS", [])}
_WEEK_BY_ID = {int(t["id"]): t for t in getattr(unlocks, "BP_WEEK_TASKS", [])}
_LOOP_BY_ID = {int(t["id"]): t for t in getattr(unlocks, "BP_LOOP_TASKS", [])}
_SEVEN_STAGES_BY_ID = {int(s["id"]): s
                       for s in getattr(unlocks, "SEVEN_DAY_STAGES", [])}
_PROF_ROLES = sorted({int(t["role"]) for t in
                      getattr(unlocks, "ROLE_PROF_TASKS", [])})
_PROF_LEVELS = list(getattr(unlocks, "ROLE_PROF_LEVELS", [(1, 0)]))


def _new_task_entry(t, state=TASK_STATE_WAITING, progress=0):
    return {"state": int(state), "progress": int(progress)}


def _ensure_task_group(data, key, tasks, init_fn):
    group = data.get(key)
    if not isinstance(group, dict):
        group = {}
        data[key] = group
    for t in tasks:
        tid = str(int(t["id"]))
        if tid not in group or not isinstance(group[tid], dict):
            group[tid] = init_fn(t)
    return group


def ensure_task_state():
    def mutate(data):
        if not isinstance(data, dict):
            data = {}
        def init_main(t):
            if int(t["id"]) == int(getattr(unlocks, "MAIN_TASKS", [{}])[0].get("id", 70001)):
                return _new_task_entry(t, TASK_STATE_FINISH, t["target"])
            return _new_task_entry(t, TASK_STATE_WAITING, 0)

        def init_seven(t):
            tid = int(t["id"])
            if tid in (80101, 80102, 80103, 80104):
                return _new_task_entry(t, TASK_STATE_FINISH, t["target"])
            if tid == 80105:
                return _new_task_entry(t, TASK_STATE_PROGRESSING, 0)
            return _new_task_entry(t, TASK_STATE_WAITING, 0)

        def init_bp(t):
            return _new_task_entry(t, TASK_STATE_PROGRESSING, 0)

        def init_prof(t):
            tid = int(t["id"])
            if tid == 914601:
                return _new_task_entry(t, TASK_STATE_FINISH, t["target"])
            progress = 5 if int(t["role"]) == SHOW_ROLE_ID and t["kind"] == 1 else 0
            return _new_task_entry(t, TASK_STATE_PROGRESSING, progress)

        _ensure_task_group(data, "main", getattr(unlocks, "MAIN_TASKS", []), init_main)
        _ensure_task_group(data, "seven", getattr(unlocks, "SEVEN_DAY_TASKS", []), init_seven)
        _ensure_task_group(data, "day", getattr(unlocks, "BP_DAY_TASKS", []), init_bp)
        _ensure_task_group(data, "week", getattr(unlocks, "BP_WEEK_TASKS", []), init_bp)
        _ensure_task_group(data, "loop", getattr(unlocks, "BP_LOOP_TASKS", []), init_bp)
        _ensure_task_group(data, "proficiency", getattr(unlocks, "ROLE_PROF_TASKS", []), init_prof)
        if not isinstance(data.get("seven_stages"), list):
            data["seven_stages"] = []
        return data
    return player.update_section("tasks", mutate, {})


def _task_group_and_cfg(task_id):
    tid = int(task_id)
    if tid in _MAIN_BY_ID:
        return "main", MAIN_TASK_TYPE, _MAIN_BY_ID[tid]
    if tid in _SEVEN_BY_ID:
        return "seven", SEVEN_TASK_TYPE, _SEVEN_BY_ID[tid]
    if tid in _DAY_BY_ID:
        return "day", DAY_TASK_TYPE, _DAY_BY_ID[tid]
    if tid in _WEEK_BY_ID:
        return "week", WEEK_TASK_TYPE, _WEEK_BY_ID[tid]
    if tid in _LOOP_BY_ID:
        return "loop", LOOP_TASK_TYPE, _LOOP_BY_ID[tid]
    if tid in _PROF_BY_ID:
        return "proficiency", PROF_TASK_TYPE, _PROF_BY_ID[tid]
    return None, None, None


def _task_entry(state, group, tid):
    group_data = state.get(group, {})
    entry = group_data.get(str(int(tid)))
    if not isinstance(entry, dict):
        return {"state": TASK_STATE_WAITING, "progress": 0}
    return entry


def task_info_body(task_id, task_type, state, progress, behavior_id=1):
    return (f_varint(1, int(task_id))
            + f_varint(2, int(task_type))
            + f_varint(3, int(state))
            + f_msg(4, f_varint(1, int(behavior_id))
                    + f_varint(2, int(progress))))


def all_task_progress_body():
    state = ensure_task_state()
    body = b""
    # Keep the existing apartment/oath missions (already claimed).
    for tid, (_rid, _lv, target) in sorted(unlocks.OATH_TASKS.items()):
        body += f_msg(2, task_info_body(tid, 4, TASK_STATE_PRIZE_TAKEN,
                                        target, behavior_id=0))
    groups = (
        ("main", MAIN_TASK_TYPE, getattr(unlocks, "MAIN_TASKS", [])),
        ("seven", SEVEN_TASK_TYPE, getattr(unlocks, "SEVEN_DAY_TASKS", [])),
        ("day", DAY_TASK_TYPE, getattr(unlocks, "BP_DAY_TASKS", [])),
        ("week", WEEK_TASK_TYPE, getattr(unlocks, "BP_WEEK_TASKS", [])),
        ("loop", LOOP_TASK_TYPE, getattr(unlocks, "BP_LOOP_TASKS", [])),
        ("proficiency", PROF_TASK_TYPE,
         getattr(unlocks, "ROLE_PROF_TASKS", [])),
    )
    for group, task_type, tasks in groups:
        for t in tasks:
            tid = int(t["id"])
            entry = _task_entry(state, group, tid)
            body += f_msg(2, task_info_body(
                tid, task_type,
                _int_value(entry.get("state", TASK_STATE_PROGRESSING),
                           TASK_STATE_PROGRESSING),
                _int_value(entry.get("progress", 0), 0)))
    return body


def _task_update_ntf_body(updated_entries):
    return b"".join(f_msg(2, task_info_body(
        tid, typ, state, progress))
        for tid, typ, state, progress in updated_entries)


def _obtain_data_body(items):
    result = b""
    for item_id, count in items:
        result += f_msg(1, f_varint(1, int(item_id)) + f_varint(2, int(count)))
    return result


def bag_part_sync_body(changed_item_ids=None, obtain_items=None):
    """bag_part_items_sync_ntf: updated item counts + optional obtain_data."""
    body = b""
    seen = set()
    for raw_id in changed_item_ids or []:
        try:
            iid = int(raw_id)
        except (TypeError, ValueError):
            continue
        if iid <= 0 or iid in seen:
            continue
        seen.add(iid)
        itype = bag_item_type(iid)
        if itype > 0:
            body += f_msg(1, _item(itype, iid, bag_item_count(iid)))
    obtain = _aggregate_item_pairs(obtain_items or [])
    if obtain:
        body += f_msg(5, _obtain_data_body(obtain))
    return body


def push_bag_updates(conn, seq, changed_items=None, obtain_items=None,
                     attrs_changed=None):
    """Push 5052 bag_part sync and optional 6200 attribute sync."""
    changed = list(changed_items or [])
    obtain = list(obtain_items or [])
    if changed or obtain:
        try:
            conn.sendall(build(5052, seq,
                               bag_part_sync_body(changed, obtain)))
            log("  tx 5052 bag_part_items_sync_ntf items=%r obtain=%r" %
                (changed, obtain))
        except Exception as exc:
            log("  push 5052 err %r" % (exc,))
    if attrs_changed:
        try:
            conn.sendall(build(6200, seq, attribute_sync_body()))
            log("  tx 6200 attribute_sync_ntf (bag/currency update)")
        except Exception as exc:
            log("  push 6200 err %r" % (exc,))


_LOOT_BOX_POOL = (
    (2, 50), (2, 100), (2, 150),
    (3, 10), (3, 25), (3, 40),
    (6, 5), (6, 10),
    (9, 20), (9, 50),
    (40001, 1), (10203, 1),
)


def _loot_box_rewards(box_count):
    rewards = []
    for _ in range(max(0, int(box_count))):
        iid, cnt = random.choice(_LOOT_BOX_POOL)
        rewards.append((int(iid), int(cnt)))
    return _aggregate_item_pairs(rewards)


def item_use_result(req_body):
    """Handle item_use_req (5053): consume count, apply effect, return 5054."""
    fields = _parse_varints(req_body)
    uuid = _int_value(fields.get(1, 0), 0)
    item_id = _int_value(fields.get(2, 0), 0)
    count = max(1, _int_value(fields.get(3, 0), 1))
    if item_id <= 0:
        item_id = uuid
    if item_id <= 0 or bag_item_type(item_id) <= 0:
        resp = (f_varint(1, 5051) + f_varint(3, uuid or item_id)
                + f_varint(4, item_id) + f_varint(5, count))
        return resp, [], [], []
    available = bag_item_count(item_id)
    if available < count:
        resp = (f_varint(1, 5052) + f_varint(3, uuid or item_id)
                + f_varint(4, item_id) + f_varint(5, count))
        return resp, [], [], []
    changed = []
    obtain = []
    attrs = set()
    # Item effects
    if item_id == 10203:
        # 5,000 EXP Card -> emEXP (attribute 3), 5,000 per card.
        add_player_exp(5000 * count)
        attrs.add(3)
    elif item_id == 22001:
        # Dimension Gift Box -> random rewards.
        rewards = _loot_box_rewards(count)
        g_changed, g_attrs, g_obtain = grant_items(rewards)
        changed.extend(g_changed)
        attrs.update(g_attrs)
        obtain.extend(g_obtain)
    # Consume the used items (including box / exp card / rename card etc.).
    bag_set_count(item_id, available - count)
    changed.append(item_id)
    resp = f_varint(1, 0)
    if obtain:
        resp += f_msg(2, _obtain_data_body(obtain))
    resp += (f_varint(3, uuid or item_id) + f_varint(4, item_id)
             + f_varint(5, count))
    return resp, sorted(set(changed)), obtain, sorted(attrs)


def optional_gift_use_result(req_body):
    """Handle optional_gift_use_req (5071): consume boxes, grant picks."""
    fields = _parse_varints(req_body)
    gift_id = _int_value(fields.get(1, 0), 0)
    count = max(1, _int_value(fields.get(2, 0), 1))
    optionals = [int(v) for v in parse_repeated_ints(req_body, 3)]
    resp_err = (f_varint(1, 5055) + f_varint(2, gift_id)
                + f_varint(3, count) + _repeated(4, optionals))
    cfg = getattr(unlocks, "OPTIONAL_GIFTS", {}).get(int(gift_id))
    if not cfg or not optionals:
        return resp_err, [], [], []
    items_cfg = cfg.get("items") or []
    chosen = []
    for idx in optionals:
        if idx < 1 or idx > len(items_cfg):
            return resp_err, [], [], []
        iid, amount = items_cfg[idx - 1]
        chosen.append((int(iid), int(amount)))
    available = bag_item_count(gift_id)
    if available < count or not bag_item_type(gift_id):
        resp = (f_varint(1, 5052) + f_varint(2, gift_id)
                + f_varint(3, count) + _repeated(4, optionals))
        return resp, [], [], []
    bag_set_count(gift_id, available - count)
    g_changed, g_attrs, g_obtain = grant_items(chosen)
    changed = sorted(set(g_changed + [gift_id]))
    resp = (f_varint(1, 0) + f_varint(2, gift_id)
            + f_varint(3, count) + _repeated(4, optionals))
    return resp, changed, g_obtain, sorted(g_attrs)


def item_use_ret_gift_result(req_body):
    """Handle item_use_ret_gift_req (5076): consume no-return gift box."""
    fields = _parse_varints(req_body)
    uuid = _int_value(fields.get(1, 0), 0)
    item_id = _int_value(fields.get(2, 0), 0)
    count = max(1, _int_value(fields.get(3, 0), 1))
    if item_id <= 0:
        item_id = uuid
    if item_id <= 0 or bag_item_type(item_id) <= 0:
        resp = (f_varint(1, 5051) + f_msg(2, _obtain_data_body([]))
                + f_varint(3, uuid or item_id) + f_varint(4, item_id)
                + f_varint(5, count))
        return resp, [], [], []
    available = bag_item_count(item_id)
    if available < count:
        resp = (f_varint(1, 5052) + f_msg(2, _obtain_data_body([]))
                + f_varint(3, uuid or item_id) + f_varint(4, item_id)
                + f_varint(5, count))
        return resp, [], [], []
    bag_set_count(item_id, available - count)
    rewards = _loot_box_rewards(count)
    g_changed, g_attrs, g_obtain = grant_items(rewards)
    changed = sorted(set(g_changed + [item_id]))
    resp = (f_varint(1, 0) + f_msg(2, _obtain_data_body(g_obtain))
            + f_varint(3, uuid or item_id) + f_varint(4, item_id)
            + f_varint(5, count))
    return resp, changed, g_obtain, sorted(g_attrs)


def bag_item_sell_result(req_body):
    """Handle bag_item_sell_req (5055): consume items, credit Bablo."""
    fields = _parse_varints(req_body)
    uuid = _int_value(fields.get(1, 0), 0)
    sell_count = max(1, _int_value(fields.get(2, 0), 1))
    item_id = uuid if uuid > 0 else 0
    if item_id <= 0 or bag_item_type(item_id) <= 0:
        resp = (f_varint(1, 5051) + f_varint(2, uuid)
                + f_varint(3, sell_count) + f_varint(4, 3)
                + f_varint(5, 0) + f_varint(6, item_id))
        return resp, [], [], []
    available = bag_item_count(item_id)
    if available < sell_count:
        resp = (f_varint(1, 5052) + f_varint(2, uuid)
                + f_varint(3, sell_count) + f_varint(4, 3)
                + f_varint(5, 0) + f_varint(6, item_id))
        return resp, [], [], []
    total = sell_count * 100
    bag_set_count(item_id, available - sell_count)
    _currency_adjust_key(5, total)  # Bablo Crystals (currency 3 / emCrystal)
    resp = (f_varint(1, 0) + f_varint(2, uuid)
            + f_varint(3, sell_count) + f_varint(4, 3)
            + f_varint(5, total) + f_varint(6, item_id))
    return resp, [item_id], [], [5]


def task_prize_res_body(req_body):
    tid = _int_value(_parse_varints(req_body).get(1, 0), 0)
    group, task_type, cfg = _task_group_and_cfg(tid)
    if not group or not cfg:
        return f_varint(1, 1) + f_varint(3, tid), [], [], [], []
    updates = []
    prize = []

    def mutate(data):
        state = data if isinstance(data, dict) else {}
        group_data = state.get(group)
        if not isinstance(group_data, dict):
            group_data = {}
            state[group] = group_data
        entry = group_data.get(str(tid))
        if not isinstance(entry, dict) or _int_value(
                entry.get("state", 0), 0) != TASK_STATE_FINISH:
            return state
        entry["state"] = TASK_STATE_PRIZE_TAKEN
        target = _int_value(cfg.get("target", 0), 0)
        if _int_value(entry.get("progress", 0), 0) < target:
            entry["progress"] = target
        updates.append((tid, task_type, TASK_STATE_PRIZE_TAKEN,
                        _int_value(entry.get("progress", target), target)))
        prize.extend(cfg.get("prize", []) or [])
        if group == "main":
            nxt = int(cfg.get("next", 0) or 0)
            ncfg = _MAIN_BY_ID.get(nxt)
            if ncfg:
                nentry = group_data.get(str(nxt))
                if not isinstance(nentry, dict):
                    nentry = {}
                if _int_value(nentry.get("state", 0), 0) in (
                        0, TASK_STATE_WAITING):
                    nentry["state"] = TASK_STATE_FINISH
                    nentry["progress"] = int(ncfg["target"])
                    group_data[str(nxt)] = nentry
                    updates.append((nxt, MAIN_TASK_TYPE, TASK_STATE_FINISH,
                                    int(ncfg["target"])))
        return state

    if group in ("main", "seven", "day", "week", "loop", "proficiency"):
        player.update_section("tasks", mutate, {})
    if not updates:
        return f_varint(1, 1) + f_varint(3, tid), [], [], [], []
    if group == "proficiency":
        rid = int(cfg.get("role", 0) or 0)
        if rid:
            def mutate_prof(pdata):
                if not isinstance(pdata, dict):
                    pdata = {}
                roles = pdata.get("roles")
                if not isinstance(roles, dict):
                    roles = {}
                cur = roles.get(str(rid))
                if not isinstance(cur, dict):
                    cur = {"exp": 0, "lv": 1}
                cur["exp"] = _int_value(cur.get("exp", 0), 0) + 50
                cur["lv"] = _prof_level_for_exp(cur["exp"])
                roles[str(rid)] = cur
                pdata["roles"] = roles
                return pdata
            player.update_section("proficiency", mutate_prof, {})
    changed, attrs, obtained = grant_items(prize) if prize else ([], [], [])
    resp = f_varint(1, 0)
    if obtained:
        resp += f_msg(2, _obtain_data_body(obtained))
    resp += f_varint(3, tid)
    return resp, updates, changed, attrs, obtained


def seven_day_task_stage_res_body():
    state = ensure_task_state()
    claimed = [int(x) for x in state.get("seven_stages", [])
               if _int_value(x, 0) > 0]
    seven = state.get("seven", {})
    item_num = 0
    for t in getattr(unlocks, "SEVEN_DAY_TASKS", []):
        entry = seven.get(str(int(t["id"])), {})
        if isinstance(entry, dict) and _int_value(
                entry.get("state", 0), 0) == TASK_STATE_PRIZE_TAKEN:
            item_num += 1
    return (f_varint(1, 0) + _repeated(2, claimed)
            + f_varint(3, item_num))


def seven_day_stage_reward_res_body(req_body):
    sid = _int_value(_parse_varints(req_body).get(1, 0), 0)
    stage = _SEVEN_STAGES_BY_ID.get(sid)
    if not stage:
        return f_varint(1, 1) + f_varint(2, sid), [], [], []
    state = ensure_task_state()
    seven = state.get("seven", {})
    item_num = sum(1 for t in getattr(unlocks, "SEVEN_DAY_TASKS", [])
                   if _int_value(seven.get(str(int(t["id"])), {}).get("state", 0),
                                 0) == TASK_STATE_PRIZE_TAKEN)
    claimed = [int(x) for x in state.get("seven_stages", [])]
    if item_num < int(stage.get("number", 0)) or sid in claimed:
        return f_varint(1, 1) + f_varint(2, sid), [], [], []

    def mutate(data):
        stages = data.get("seven_stages")
        if not isinstance(stages, list):
            stages = []
        if sid not in stages:
            stages.append(sid)
        data["seven_stages"] = sorted(set(int(x) for x in stages))
        return data
    player.update_section("tasks", mutate, {})
    prize = list(stage.get("prize", []) or [])
    changed, attrs, obtained = grant_items(prize) if prize else ([], [], [])
    return (f_varint(1, 0) + f_varint(2, sid), changed, attrs, obtained)


def task_pass_res_body(req_body):
    tid = _int_value(_parse_varints(req_body).get(1, 0), 0)
    group, task_type, cfg = _task_group_and_cfg(tid)
    if not group or group not in ("day", "week", "loop"):
        return f_varint(1, 0), []
    updates = []

    def mutate(data):
        gd = data.get(group)
        if not isinstance(gd, dict):
            gd = {}
            data[group] = gd
        entry = gd.get(str(tid))
        if not isinstance(entry, dict):
            entry = {"state": TASK_STATE_PROGRESSING, "progress": int(cfg["target"])}
            gd[str(tid)] = entry
        entry["state"] = TASK_STATE_FINISH
        entry["progress"] = int(cfg["target"])
        updates.append((tid, task_type, TASK_STATE_FINISH, int(cfg["target"])))
        return data
    player.update_section("tasks", mutate, {})
    return f_varint(1, 0), updates


# ---- Battle pass level rewards (7403/7404, 7421/7422) ---------------------
def _bp_prizes():
    table = getattr(unlocks, "BATTLEPASS_PRIZES", {}) or {}
    return table.get(int(SEASON_ID), {}) or {}


def _bp_current_level():
    explore = currency_balance(10)
    level = 0
    for lv, threshold in sorted(
            (int(k), int(v))
            for k, v in (getattr(unlocks, "SEASON_EXPLORE", {}) or {}).items()):
        if explore >= threshold:
            level = lv
        else:
            break
    return level


def _bp_claim_state():
    def mutate(data):
        if not isinstance(data, dict):
            data = {}
        for key in ("claimed_free", "claimed_vip"):
            vals = data.get(key)
            if not isinstance(vals, list):
                vals = []
            data[key] = sorted({int(x) for x in vals
                                if _int_value(x, 0) > 0})
        return data
    return player.update_section("battlepass_rewards", mutate, {})


def _bp_mark_claimed(levels, vip):
    key = "claimed_vip" if vip else "claimed_free"
    levels = [int(x) for x in levels if int(x) > 0]
    if not levels:
        return

    def mutate(data):
        if not isinstance(data, dict):
            data = {}
        vals = data.get(key)
        if not isinstance(vals, list):
            vals = []
        vals = sorted({int(x) for x in vals if _int_value(x, 0) > 0}
                      | set(levels))
        data[key] = vals
        return data
    player.update_section("battlepass_rewards", mutate, {})


def battlepass_claim_reward(level, vip):
    lvl = int(level)
    vip = bool(vip)
    cfg = _bp_prizes().get(lvl)
    if not cfg:
        return [], [], []
    key = "claimed_vip" if vip else "claimed_free"
    st = _bp_claim_state()
    if lvl in set(int(x) for x in st.get(key, [])):
        return [], [], []
    items = list(cfg.get("p2") if vip else cfg.get("p1")) or []
    _bp_mark_claimed([lvl], vip)
    return grant_items(items) if items else ([], [], [])


def battlepass_claim_all():
    prize = _bp_prizes()
    cur_level = _bp_current_level()
    st = _bp_claim_state()
    claimed_free = set(int(x) for x in st.get("claimed_free", []))
    claimed_vip = set(int(x) for x in st.get("claimed_vip", []))
    new_free = []
    new_vip = []
    for lvl in sorted(prize.keys()):
        if lvl > cur_level:
            continue
        cfg = prize.get(lvl) or {}
        if cfg.get("p1") and lvl not in claimed_free:
            new_free.append(lvl)
        if cfg.get("p2") and lvl not in claimed_vip:
            new_vip.append(lvl)
    items = []
    for lvl in new_free:
        items.extend(prize[lvl].get("p1") or [])
    for lvl in new_vip:
        items.extend(prize[lvl].get("p2") or [])
    _bp_mark_claimed(new_free, False)
    _bp_mark_claimed(new_vip, True)
    if not items:
        return [], [], []
    return grant_items(items)


# ---- activities preview (Events) ------------------------------------------
def _activity_preview_data_body(aid, name, sort, blueprint, now):
    start = now - 86400
    end = now + 86400 * 30
    cfg = (f_varint(1, int(aid))
           + f_varint(2, 1)
           + f_varint(3, int(sort))
           + f_str(4, name)
           + f_str(5, "")
           + f_varint(7, start)
           + f_varint(8, start)
           + f_varint(9, end)
           + f_varint(10, end)
           + f_varint(11, 0)
           + f_varint(12, 2)
           + f_str(13, blueprint)
           + f_str(15, "")
           + f_str(16, "Enter")
           + f_varint(17, 0)
           + f_str(18, ""))
    return f_varint(1, int(aid)) + f_msg(2, cfg) + f_varint(3, 1) + f_varint(4, 2)


def activity_preview_list_body():
    now = int(time.time())
    entries = [
        _activity_preview_data_body(20002, "Seven-Day Tasks", 20,
                                    "SevenDaysTaskPage", now),
        _activity_preview_data_body(20001, "Main Tasks", 10,
                                    "MainTaskPage", now),
    ]
    return b"".join(f_msg(2, e) for e in entries)


def activity_preview_list_res_body():
    return f_varint(1, 0) + activity_preview_list_body()


def activity_preview_list_ntf_body():
    # notification field is 1 (not response field 2)
    now = int(time.time())
    entries = [
        _activity_preview_data_body(20002, "Seven-Day Tasks", 20,
                                    "SevenDaysTaskPage", now),
        _activity_preview_data_body(20001, "Main Tasks", 10,
                                    "MainTaskPage", now),
    ]
    return b"".join(f_msg(1, e) for e in entries)


# ---- rankings --------------------------------------------------------------
RANK_NAMES = ("Aster", "Borealis", "Calyx", "Drift", "Echo", "Fable", "Gale",
              "Halo", "Iris", "Juno", "Kite", "Lumen", "Mira", "Nova",
              "Orbit", "Pulse", "Quill", "Rune", "Sable", "Talon")
RANK_TOTAL = 100
RANK_SELF_POS = CAREER_CUR_RANK_POS
RANK_ROLE_IDS = [int(rid) for rid, _skin in unlocks.ROLES]


def _rank_nick(pos):
    base = RANK_NAMES[(pos - 1) % len(RANK_NAMES)]
    return "%s%02d" % (base, pos)


def _rank_node_bodies(rank_type, pos, is_self=False):
    stars = max(1, 30 - (pos // 4))
    division_score = max(100, 2600 - pos * 17)
    grade_score = max(100, 1500 - pos * 9)
    win_games = max(1, 220 - pos)
    rank_seg = CAREER_CUR_SEG
    division = (f_varint(1, stars)
                + f_varint(2, win_games)
                + f_varint(3, rank_seg)
                + f_varint(4, division_score)
                + f_varint(5, grade_score))
    team = f_varint(1, win_games) + f_varint(2, max(1, 3200 - pos * 21))
    role_score = max(100, 9800 - pos * 63)
    role = f_varint(1, role_score) + f_varint(2, win_games)
    train = (f_varint(1, max(100, 50000 - pos * 300))
             + f_varint(2, 180 + pos)
             + f_varint(3, int(time.time()) - pos * 60))
    crystal = (f_varint(1, max(10, 1600 - pos * 11))
               + f_varint(2, max(10, 4200 - pos * 25))
               + f_varint(3, win_games))
    pushcar = (f_varint(1, max(10, 2900 - pos * 18))
               + f_varint(2, 600 + pos * 4)
               + f_varint(3, max(1, 160 - pos)))
    leisure = (f_varint(1, max(100, 2400 - pos * 12))
               + f_varint(2, 1 if is_self else pos)
               + f_varint(3, win_games)
               + f_varint(4, max(1, 18 - pos // 6)))
    zombie = (f_varint(1, max(10000, 420000 - pos * 2100))
              + f_varint(2, max(1, 140 - pos))
              + f_varint(3, max(1, 3200 - pos * 12)))
    return division, team, role, train, crystal, pushcar, leisure, zombie


def rank_row_body(rank_type, pos, is_self=False):
    if is_self:
        pid = ACCOUNT_ID
        nick = player.nick()
        icon = get_head_icon()
        icon_frame = get_head_frame()
        level = player_level_value()
    else:
        pid = 520000000 + pos
        nick = _rank_nick(pos)
        icon = DEFAULT_HEAD_ICON + (pos % 5)
        icon_frame = DEFAULT_HEAD_FRAME
        level = max(10, 70 - (pos % 40))
    roles = [RANK_ROLE_IDS[(pos + i) % len(RANK_ROLE_IDS)] for i in range(3)]
    division, team, role, train, crystal, pushcar, leisure, zombie = \
        _rank_node_bodies(rank_type, pos, is_self)
    body = (f_varint(1, pid)
            + f_varint(2, int(pos))
            + f_str(3, nick)
            + f_varint(4, icon)
            + _repeated(5, roles)
            + f_varint(6, 110100)
            + f_varint(7, level)
            + f_varint(8, 0)
            + f_varint(9, 0)
            + f_varint(10, 0)
            + f_str(17, "CN")
            + f_varint(18, 1)
            + f_varint(22, icon_frame))
    # Emit the rank-type specific node(s).  Sending a few harmless extra
    # nodes keeps UI code that inspects multiple fields happy.
    if rank_type == 1:
        body += f_msg(11, division)
    elif rank_type == 2:
        body += f_msg(12, team)
    elif rank_type == 3:
        body += f_msg(15, crystal)
    elif rank_type == 4:
        body += f_msg(13, role)
    elif rank_type == 5:
        body += f_msg(14, train)
    elif rank_type == 6:
        body += f_msg(16, pushcar)
    elif rank_type == 7:
        body += f_msg(19, leisure)
    elif rank_type == 8:
        body += f_msg(21, zombie)
    else:
        body += f_msg(11, division)
    if is_self:
        # Always include the primary node so self row never lacks display data.
        if rank_type != 1:
            body += f_msg(11, division)
        body += f_msg(19, leisure)
    return body


def _rank_rows_range(rank_type, start_pos, end_pos):
    out = []
    for pos in range(int(start_pos), int(end_pos) + 1):
        if 1 <= pos <= RANK_TOTAL:
            out.append((pos, rank_row_body(rank_type, pos,
                                           is_self=(pos == RANK_SELF_POS))))
    return out


def _rank_self_body(rank_type):
    return rank_row_body(rank_type, RANK_SELF_POS, is_self=True)


def rank_data_res_body(req_body):
    fields = _parse_varints(req_body)
    rank_type = _int_value(fields.get(1, 1), 1)
    sub_type = _int_value(fields.get(2, 0), 0)
    start_pos = max(1, _int_value(fields.get(3, 1), 1))
    end_pos = max(start_pos, _int_value(fields.get(4, start_pos + 19),
                                        start_pos + 19))
    custom = _int_value(fields.get(5, 0), 0)
    city_code = _int_value(fields.get(6, 110100), 110100)
    version = int(time.time())
    rows = _rank_rows_range(rank_type, start_pos, end_pos)
    body = (f_varint(1, 0)
            + f_varint(2, rank_type)
            + f_varint(3, sub_type)
            + f_varint(4, start_pos)
            + f_varint(5, end_pos)
            + f_varint(6, custom)
            + f_varint(7, city_code)
            + f_varint(8, version)
            + f_varint(9, RANK_TOTAL))
    for _pos, row in rows:
        body += f_msg(10, row)
    body += f_msg(11, _rank_self_body(rank_type))
    return body


def rank_friend_data_res_body(req_body):
    fields = _parse_varints(req_body)
    rank_type = _int_value(fields.get(1, 1), 1)
    sub_type = _int_value(fields.get(2, 0), 0)
    self_row = _rank_self_body(rank_type)
    # Friend rank list includes only self in this offline profile.
    return (f_varint(1, 0)
            + f_varint(2, 1)            # finish = true
            + f_msg(3, self_row)
            + f_msg(4, self_row)
            + f_varint(5, rank_type)
            + f_varint(6, sub_type))


def rank_search_res_body(req_body):
    fields = _parse_varints(req_body)
    rank_type = _int_value(fields.get(1, 1), 1)
    sub_type = _int_value(fields.get(2, 0), 0)
    custom = _int_value(fields.get(3, 0), 0)
    city_code = _int_value(fields.get(4, 110100), 110100)
    version = _int_value(fields.get(5, 0), 0)
    nick = (pb_str(req_body, 6) or "").strip().lower()
    matches = []
    for pos in range(1, RANK_TOTAL + 1):
        name = _rank_nick(pos)
        pid = 520000000 + pos
        if pos == RANK_SELF_POS:
            name = player.nick()
            pid = ACCOUNT_ID
        if not nick or nick in name.lower():
            matches.append((pos, rank_row_body(rank_type, pos,
                                               is_self=(pos == RANK_SELF_POS))))
        if len(matches) >= 20:
            break
    body = (f_varint(1, 0)
            + f_varint(2, rank_type)
            + f_varint(3, sub_type)
            + f_varint(4, custom)
            + f_varint(5, city_code)
            + f_varint(6, version)
            + f_str(7, nick))
    for _pos, row in matches:
        body += f_msg(8, row)
    return body


def rank_city_code_res_body():
    return (f_varint(1, 0)
            + f_varint(2, 110100)
            + f_str(3, "CN")
            + f_varint(4, 1)
            + f_varint(5, 1))


def rank_set_city_code_res_body(req_body):
    fields = _parse_varints(req_body)
    war_zone = _int_value(fields.get(3, 1), 1) or 1
    return f_varint(1, 0) + f_varint(2, war_zone)


def rank_block_hole_res_body():
    return f_varint(1, 0) + f_varint(2, 1) + f_varint(3, 1)


# ---- role proficiency / badge ---------------------------------------------
def _prof_level_for_exp(exp):
    lv = 1
    for level, need in _PROF_LEVELS:
        if int(exp) >= int(need):
            lv = int(level)
    return lv


def ensure_proficiency_state():
    def mutate(data):
        if not isinstance(data, dict):
            data = {}
        roles = data.get("roles")
        if not isinstance(roles, dict):
            roles = {}
        for rid in _PROF_ROLES:
            key = str(rid)
            if key not in roles or not isinstance(roles[key], dict):
                exp = 300 if rid == SHOW_ROLE_ID else 0
                roles[key] = {"exp": exp, "lv": _prof_level_for_exp(exp)}
            else:
                exp = _int_value(roles[key].get("exp", 0), 0)
                roles[key]["exp"] = exp
                roles[key]["lv"] = _prof_level_for_exp(exp)
        data["roles"] = roles
        return data
    return player.update_section("proficiency", mutate, {})


def print_node_body(rid, exp, lv):
    return (f_varint(1, int(rid))
            + f_varint(2, int(exp))
            + f_varint(3, int(lv)))


def print_list_res_body():
    state = ensure_proficiency_state()
    roles = state.get("roles", {})
    body = f_varint(1, 0)
    for rid in _PROF_ROLES:
        r = roles.get(str(rid), {})
        body += f_msg(2, print_node_body(rid, _int_value(r.get("exp", 0), 0),
                                         _int_value(r.get("lv", 1), 1)))
    return body


def print_list_ntf_body():
    state = ensure_proficiency_state()
    roles = state.get("roles", {})
    body = b""
    for rid in _PROF_ROLES:
        r = roles.get(str(rid), {})
        body += f_msg(1, print_node_body(rid, _int_value(r.get("exp", 0), 0),
                                         _int_value(r.get("lv", 1), 1)))
    return body


def handle(conn, addr):
    conn = LockedConn(conn)
    log("connect from %s:%d" % (addr[0], addr[1]))
    buf = b""
    ctx = {"tutorial": False}
    try:
        while True:
            data = conn.recv(65536)
            if not data:
                log("closed by peer %s:%d" % (addr[0], addr[1]))
                break
            log("rx %d bytes: %s" % (len(data), binascii.hexlify(data).decode()))
            buf += data
            while len(buf) >= 12:
                total = int.from_bytes(buf[0:2], "little")
                if total < 12 or total > 0x10000:
                    log("bad length field %d, dropping buffer" % total)
                    buf = b""
                    break
                if len(buf) < total:
                    break
                frame, buf = buf[:total], buf[total:]
                parsed = parse(frame)
                if not parsed:
                    continue
                _, seq, msg_id, result, body = parsed
                log("msg id=%d(%s) seq=%d result=%d body=%s" %
                    (msg_id, msg_name(msg_id), seq, result,
                     binascii.hexlify(body).decode()))
                ov = overrides(msg_id)
                if ov is not None:
                    rid = int(ov.get("res", REQ2RES.get(msg_id, msg_id + 1)))
                    body_out = bytes.fromhex(ov.get("body", ""))
                    resp = build(rid, seq, body_out,
                                 int(ov.get("result", 0)))
                    conn.sendall(resp)
                    log("  tx OVERRIDE %d: %s" %
                        (rid, binascii.hexlify(resp).decode()))
                elif msg_id == 2001:
                    oid = pb_str(body, 1)
                    log("  get_token_req open_id=%s" % oid)
                    resp = build(2002, seq, get_token_res(oid))
                    conn.sendall(resp)
                    log("  tx 2002: %s" % binascii.hexlify(resp).decode())
                elif msg_id == 2051:
                    # lobby NID_LOGIN_REQ -> NID_LOGIN_RES
                    fields = pb_parse(body)
                    oid = None
                    tok = None
                    for n, wt, v in fields:
                        if n == 2 and wt == 2:
                            oid = v.decode("utf-8", "replace")
                        elif n == 5 and wt == 2:
                            tok = v.decode("utf-8", "replace")
                    log("  login_req open_id=%s token=%s fields=%s" %
                        (oid, tok, [(n, wt) for n, wt, _ in fields]))
                    if EARLY_GUIDE_PUSH and (tut.is_completed()
                                             or SKIP_TO_NAMING):
                        try:
                            conn.sendall(build(2403, seq, guide_info_body()))
                            conn.sendall(build(2416, seq, f_varint(1, 2)))
                            log("  tx EARLY 2403/2416 before 2052")
                        except Exception as exc:
                            log("  early guide push error %r" % (exc,))
                    resp = build(2052, seq, login_res())
                    conn.sendall(resp)
                    log("  tx 2052: %s" % binascii.hexlify(resp).decode())
                    # Public chat channels must be present in ChatDataProxy /
                    # WorldChatProxy *before* the lobby UI constructs its chat
                    # panels.  Send them immediately after login_res (not after
                    # the delayed unlock syncs) so GetGroupChatListCmd sees the
                    # seeded World/Area/Language groups.
                    conn.sendall(build(11350, seq,
                                       world_chat_channel_ntf_body()))
                    log("  tx PUSH 11350 world_chat_channel_ntf (early)")
                    # Only seed the default World group in ChatDataProxy.
                    # GetGroupChatListCmd then builds the mobile mediator's
                    # history map and binds World; Area and Language stay
                    # unbound until clicked so their normal 11353 -> 11354 ->
                    # 11351 -> 11352 flow activates the channel and starts
                    # polling for that tab.
                    conn.sendall(build(
                        11304, seq,
                        chat_group_info_ntf_body(CHAT_DEFAULT_WORLD,
                                                 CHAT_TYPE_WORLD)))
                    log("  tx PUSH 11304 chat_group_info_ntf ch=%d" %
                        CHAT_DEFAULT_WORLD)
                    # push the server-driven sync notifications right after
                    # login, so the data is present before the client starts
                    # the lobby preload (experiment run8)
                    def push_syncs(c, s):
                        # The apartment state machine checks
                        # NewPlayerGuideProxy:IsAllGuideComplete() almost
                        # immediately after login. Send the completed guide
                        # state FIRST, before any other sync, or it starts the
                        # BeginnerGuidance (dorm) cutscene on every process.
                        time.sleep(0.1)
                        role_cfgs = b"".join(
                            f_msg(2, f_varint(1, rid))
                            for rid in (101, 105, 107, 108, 109, 110,
                                        112, 124, 128, 131, 132, 133,
                                        137, 146))
                        pushes = []
                        if tut.is_completed():
                            pushes.append((2403, guide_info_body()))
                            pushes.append((2416, f_varint(1, 2)))
                        elif SKIP_TO_NAMING:
                            # Skip the tutorial match (train flag 2) and open
                            # PlayerNamePage directly via the guide step.
                            pushes.append((2403, guide_info_body()))
                            pushes.append((2416, f_varint(1, 2)))
                        pushes.extend([
                            # 6200 attribute_sync_ntf: level 67 + currencies
                            (6200, attribute_sync_body()),
                            # 4051 map_sync_ntf: room modes + room_set tables
                            # required by the mobile Play menu
                            # (RoomModeSelectProxy / RoomModeNavigationPage).
                            (4051, map_sync_body()),
                            # 2315 default selected modes per room type.
                            (2315, player_match_mode_ntf_body()),
                            # 6051 rankinfo_sync_ntf: current season/rank.
                            # Without this, CareerRankDataProxy.rankInfo is
                            # empty and career_info handling dies on
                            # seasonData[nil].
                            (6051, rankinfo_sync_body()),
                            # 2072 role_cfg_sync_ntf: v1 + all roles
                            (2072, f_varint(1, 1) + role_cfgs),
                            # 2060 player_sync_ntf: one player (self)
                            (2060, player_sync_ntf_body()),
                            # 2062 setting_sync_ntf: InitFlag + persisted
                            # client settings (birthday prompt key 495 etc.)
                            (2062, settings_sync_ntf_body()),
                            # 13102 credit_info_ntf: player_credit.
                            # credit_ban_chat_time is REQUIRED by
                            # CreditScoreProxy.lua:204 (os.difftime) —
                            # nil aborts the Lua flow every login.
                            (13102, f_varint(1, 0) + f_msg(2, credit_info())),
                        ])
                        if UNLOCK_ALL:
                            pushes.extend(unlock_syncs())
                        # New feature pushes: world/area chat channels,
                        # character oath inbox letters, Hermes hot-list
                        # display, and Events preview entries.
                        pushes.append((11211, mail_sync_ntf_body()))
                        pushes.append((11528, shop_hermesdisplay_ntf_body()))
                        pushes.append((12005, activity_preview_list_ntf_body()))
                        # Lottery config/info must arrive after 5051 so
                        # lottery_info reads the warehouse ticket balance.
                        pushes.append((11910, lottery_config_ntf_body()))
                        pushes.append((11907, lottery_info_ntf_body()))
                        for mid, body2 in pushes:
                            try:
                                c.sendall(build(mid, s, body2))
                                log("  tx PUSH %d" % mid)
                            except Exception as e:
                                log("  push %d err %r" % (mid, e))
                            # The unlock syncs are many small packets; don't
                            # delay the guide/name screen behind them.
                            time.sleep(0.02 if mid in (2076, 2084, 6101,
                                                       7996, 8002, 7406,
                                                       5051, 6840, 13602,
                                                       6403, 7410, 7400, 7405,
                                                       2419, 2462, 2482,
                                                       2097, 11910, 11907,
                                                       11350, 11304, 11211,
                                                       11528, 12005, 4051,
                                                       2315)
                                       else 0.3)
                        threading.Thread(target=attr_ticker,
                                         args=(c, s), daemon=True).start()
                        if tut.is_completed() or SKIP_TO_NAMING:
                            guide_ticker(c, s, ctx)
                    threading.Thread(target=push_syncs,
                                     args=(conn, seq), daemon=True).start()
                elif msg_id == 1053:
                    # NID_TS_ACE_LOGIN_REQ -> NID_TS_ACE_LOGIN_RES (code=0)
                    resp = build(1054, seq, f_varint(1, 0))
                    conn.sendall(resp)
                    log("  tx 1054 ace_login_res")
                elif msg_id == 13100:
                    # NID_CREDIT_INFO_REQ -> RES with healthy credit
                    resp = build(13101, seq, f_varint(1, 0) + f_msg(2, credit_info()))
                    conn.sendall(resp)
                    log("  tx 13101 credit_info_res")
                elif msg_id == 2063:
                    # NID_PLAYER_CREATE_REQ -> RES (code=0 + player)
                    nick = player.set_nick(pb_str(body, 1))
                    log("  player_create_req nick=%r -> saved" % nick)
                    resp = build(2064, seq,
                                 f_varint(1, 0) + f_msg(2, player_msg(nick)))
                    conn.sendall(resp)
                    log("  tx 2064 player_create_res")
                    # Refresh the visible nickname right away (the naming page
                    # can open after the login attr ticker has expired).
                    push_player_identity(conn, seq)
                    # Creating/renaming the investigator is the last step of
                    # the new-player guide.  Persist completion and announce
                    # it so the naming page closes and the guide is skipped
                    # on the next login.
                    mark_tutorial_complete("player_create nick=%r" % nick)
                    push_tutorial_state(conn, seq)
                elif msg_id == 2406:
                    # NID_PLAYER_RENAME_REQ -> RES.  The post-intro
                    # PlayerNamePage uses this when a profile already exists;
                    # without a reply the page stays open and the guide step
                    # is never completed.
                    nick = player.set_nick(pb_str(body, 1))
                    log("  player_rename_req nick=%r -> saved" % nick)
                    resp = build(2407, seq, f_varint(1, 0))
                    conn.sendall(resp)
                    log("  tx 2407 player_rename_res")
                    push_player_identity(conn, seq)
                    mark_tutorial_complete("player_rename nick=%r" % nick)
                    push_tutorial_state(conn, seq)
                elif msg_id == 5067:
                    # bag_mod_name_req (Change Nickname card): persist the
                    # requested nickname, consume one Rename Card (10001),
                    # reply with code=0, then push the refreshed bag/identity.
                    fields = _parse_varints(body)
                    item_uuid = fields.get(1, 0)
                    nick = player.set_nick(pb_str(body, 2))
                    card_id = 10001
                    renamed_changed = []
                    if bag_item_count(card_id) > 0:
                        bag_set_count(card_id, bag_item_count(card_id) - 1)
                        renamed_changed.append(card_id)
                    log("  bag_mod_name_req item_uuid=%d nick=%r -> saved" %
                        (item_uuid, nick))
                    resp = (f_varint(1, 0)          # code = success
                            + f_varint(2, 0)        # rest_cd
                            + f_varint(3, 0)        # ban_time
                            + f_str(4, ""))         # ban_reason
                    conn.sendall(build(5068, seq, resp))
                    log("  tx 5068 bag_mod_name_res")
                    if renamed_changed:
                        push_bag_updates(conn, seq, renamed_changed)
                    push_player_identity(conn, seq)
                    conn.sendall(build(6801, seq, career_info_res_body()))
                    log("  tx PUSH 6801 career_info_res (rename)")
                elif msg_id == 1001:
                    fields = _parse_varints(body)
                    serial = fields.get(1, 0)
                    ts = fields.get(2)
                    # heartbeat_res: reply with the server's current Unix time
                    # (the server runs on the device, so this is also device
                    # time).  Native GetServerTime() drives the lobby clock,
                    # lottery validity, countdowns and time-gated features.
                    now = int(time.time())
                    resp_body = (f_varint(1, 0)          # code = success
                                 + f_varint(2, serial)   # echo serial
                                 + f_varint(3, now))     # server time
                    resp = build(1002, seq, resp_body)
                    conn.sendall(resp)
                    log("  tx 1002 heartbeat req_ts=%s server_ts=%s" %
                        (ts, now))
                elif msg_id == 11132:
                    resp = build(11133, seq, friend_social_list_res(body))
                    conn.sendall(resp)
                    log("  tx 11133: %s" % binascii.hexlify(resp).decode())
                elif msg_id == 13600:
                    # get_chat_bubble_req -> all bubbles owned
                    resp = build(13601, seq, f_varint(1, 0)
                                 + (chat_bubble_body() if UNLOCK_ALL else b""))
                    conn.sendall(resp)
                    log("  tx 13601 get_chat_bubble_res")
                elif msg_id == 6800:
                    # career_info_req -> full career_image for the profile UI
                    conn.sendall(build(6801, seq, career_info_res_body()))
                    log("  tx 6801 career_info_res")
                elif msg_id == 6401:
                    # self_vcard_update_req -> persist Player Chip selection
                    conn.sendall(build(6402, seq,
                                       career_vcard_update_res_body(body)))
                    log("  tx 6402 self_vcard_update_res")
                elif msg_id == 6802:
                    # career_get_head_icons_req -> unlocked avatar heads
                    conn.sendall(build(6803, seq,
                                       career_get_head_icons_res_body()))
                    log("  tx 6803 career_get_head_icons_res")
                elif msg_id == 6804:
                    # career_set_head_icon_req -> persist avatar/frame choice
                    conn.sendall(build(6805, seq,
                                       career_set_head_icon_res_body(body)))
                    log("  tx 6805 career_set_head_icon_res")
                elif msg_id == 6808:
                    # his_career_info_req -> historical season career block
                    conn.sendall(build(6809, seq,
                                       his_career_info_res_body(body)))
                    log("  tx 6809 his_career_info_res")
                elif msg_id == 6812:
                    conn.sendall(build(6813, seq,
                                       career_change_privacy_res_body(body)))
                    log("  tx 6813 career_change_privacy_res")
                elif msg_id == 6814:
                    conn.sendall(build(6815, seq,
                                       career_visitor_like_res_body(body)))
                    log("  tx 6815 career_visitor_like_res")
                elif msg_id == 6816:
                    conn.sendall(build(6817, seq,
                                       career_visitor_data_res_body()))
                    log("  tx 6817 career_visitor_data_res")
                elif msg_id == 6818:
                    conn.sendall(build(6819, seq,
                                       career_change_sex_res_body(body)))
                    log("  tx 6819 career_change_sex_res")
                elif msg_id == 6824:
                    conn.sendall(build(6825, seq,
                                       career_set_custom_module_res_body(body)))
                    log("  tx 6825 career_set_custom_module_res")
                elif msg_id == 6826:
                    conn.sendall(build(6827, seq,
                                       career_set_custom_battle_field_res_body(body)))
                    log("  tx 6827 career_set_custom_battledata_field_res")
                elif msg_id == 6828:
                    conn.sendall(build(6829, seq,
                                       career_change_skin_collect_res_body(body)))
                    log("  tx 6829 career_change_skin_collect_res")
                elif msg_id == 6852:
                    conn.sendall(build(6853, seq,
                                       get_player_card_res_body(body)))
                    log("  tx 6853 get_player_card_res")
                elif msg_id == 6842:
                    # career_get_battle_data_req -> mobile battle stats data
                    conn.sendall(build(6843, seq,
                                       career_battle_data_res_body(body)))
                    log("  tx 6843 career_get_battle_data_res")
                elif msg_id == 7100:
                    # standings_list_req -> match history list
                    conn.sendall(build(7101, seq,
                                       standings_list_res_body(body)))
                    log("  tx 7101 standings_list_res")
                elif msg_id == 7102:
                    # standings_info_req -> match detail panel
                    conn.sendall(build(7103, seq,
                                       standings_info_res_body(body)))
                    log("  tx 7103 standings_info_res")
                elif msg_id == 6820:
                    # career_change_role_show_req: persist displayed role
                    conn.sendall(build(6821, seq,
                                       career_change_role_show_res_body(body)))
                    log("  tx 6821 career_change_role_show_res")
                elif msg_id == 7999:
                    # salon_playerinfo_req -> current apartment role
                    conn.sendall(build(8000, seq, f_varint(1, 0)
                                       + f_msg(2, salon_playerinfo_body())))
                    log("  tx 8000 salon_playerinfo_res")
                elif msg_id == 7997:
                    # salon_set_playerinfo_req -> update apartment role
                    fields = _parse_varints(body)
                    rid = fields.get(1, SHOW_ROLE_ID)
                    conn.sendall(build(7998, seq, f_varint(1, 0)))
                    conn.sendall(build(7996, seq,
                                       f_msg(2, salon_playerinfo_body(rid))))
                    # Re-assert the oath state for the newly displayed role.
                    conn.sendall(build(8002, seq, salon_roles_ntf_body(rid)))
                    conn.sendall(build(7406, seq,
                                       all_task_progress_body()))
                    log("  tx 7998/7996/8002/7406 salon role -> %d" % rid)
                elif msg_id == 8003:
                    # salon_setting_role_req: persist apartment condition
                    # settings (first-enter flag, intimacy animation levels)
                    # so one-time oath/welcome sequences do not replay.
                    fields = _parse_varints(body)
                    rid = fields.get(1, SHOW_ROLE_ID)
                    kv = {}
                    for sub in parse_repeated_msgs(body, 2):
                        sf = _parse_varints(sub)
                        key = sf.get(1, 0)
                        if key:
                            kv[int(key)] = int(sf.get(2, 0))
                    if rid and kv:
                        player.merge_salon_settings(rid, kv)
                    conn.sendall(build(8004, seq, f_varint(1, 0)))
                    log("  tx 8004 salon setting role=%d keys=%s" %
                        (rid, sorted(kv)))
                elif msg_id == 2101:
                    # role_set_communications_req: persist one voice/action
                    # slot and echo the full dense list.
                    fields = _parse_varints(body)
                    rid = fields.get(1, 0)
                    index = fields.get(2, 0)
                    ctype = fields.get(3, 0)
                    item_id = fields.get(4, 0)
                    entries = get_role_communications(rid)
                    if rid and index > 0:
                        while len(entries) < max(index, COMM_SLOT_COUNT):
                            entries.append({"id": 0, "type": 0})
                        entries[index - 1] = {"id": int(item_id),
                                              "type": int(ctype)}
                        entries = set_role_communications(rid, entries)
                    resp = f_varint(1, 0) + f_varint(2, rid)
                    for e in entries:
                        resp += f_msg(3, f_varint(1, int(e["id"]))
                                      + f_varint(2, int(e["type"])))
                    conn.sendall(build(2102, seq, resp))
                    log("  tx 2102 communications role=%d index=%d id=%d" %
                        (rid, index, item_id))
                elif msg_id == 2103:
                    # role_set_personality_req: set a spray/emote/action
                    # roulette slot and echo the full 8-slot roulette.
                    fields = _parse_varints(body)
                    rid = fields.get(1, 0)
                    index = fields.get(2, 0)
                    item_id = fields.get(4, 0)
                    if rid and index:
                        slots = update_role_personality(rid, index, item_id)
                    else:
                        slots = get_role_personalities(rid)
                    resp = f_varint(1, 0) + f_varint(2, rid)
                    for s in slots:
                        resp += f_msg(3, f_varint(1, int(s["id"]))
                                      + f_varint(2, int(s["type"])))
                    resp += f_varint(4, index) + f_varint(5, item_id)
                    conn.sendall(build(2104, seq, resp))
                    log("  tx 2104 personality role=%d index=%d id=%d" %
                        (rid, index, item_id))
                elif msg_id == 2105:
                    # role_swap_personality_req: swap two roulette slots.
                    fields = _parse_varints(body)
                    rid = fields.get(1, 0)
                    slot1 = fields.get(2, 0)
                    slot2 = fields.get(3, 0)
                    slots = get_role_personalities(rid)
                    if (rid and 1 <= slot1 <= len(slots)
                            and 1 <= slot2 <= len(slots)):
                        slots[slot1 - 1], slots[slot2 - 1] = (
                            slots[slot2 - 1], slots[slot1 - 1])
                        set_role_personalities(rid, slots)
                    resp = (f_varint(1, 0) + f_varint(2, rid)
                            + f_varint(3, slot1) + f_varint(4, slot2))
                    conn.sendall(build(2106, seq, resp))
                    log("  tx 2106 swap personality role=%d %d<->%d" %
                        (rid, slot1, slot2))
                elif msg_id == 2107:
                    # role_set_mb_communications_req: quick-chat list for one
                    # mode; persist and echo role/mode/list.
                    fields = _parse_varints(body)
                    rid = fields.get(1, 0)
                    mode = fields.get(2, 0)
                    ids = parse_repeated_ints(body, 3)
                    if rid and mode:
                        player.set_role_mb_communications(rid, mode, ids)
                    resp = (f_varint(1, 0) + f_varint(2, rid)
                            + f_varint(3, mode) + _repeated(4, ids))
                    conn.sendall(build(2108, seq, resp))
                    log("  tx 2108 mb communications role=%d mode=%d ids=%s" %
                        (rid, mode, ids))
                elif msg_id == 2150:
                    # role_set_mb_all_communications_req: copy quick-chat mode
                    # to all owned roles.
                    fields = _parse_varints(body)
                    rid = fields.get(1, 0)
                    mode = fields.get(2, 0)
                    if rid and mode:
                        copy_role_mb_communications(rid, mode)
                    conn.sendall(build(2151, seq,
                                       f_varint(1, 0) + f_varint(2, rid)
                                       + f_varint(3, mode)))
                    log("  tx 2151 mb all communications role=%d mode=%d" %
                        (rid, mode))
                elif msg_id == 2152:
                    # role_set_mb_personality_req: bulk update roulette slots
                    # (Clear All sends id=0 entries).  Response field 3 is
                    # mb_personality_info {index, id} for all 8 slots.
                    fields = _parse_varints(body)
                    rid = fields.get(1, 0)
                    entries = []
                    for sub in parse_repeated_msgs(body, 2):
                        sf = _parse_varints(sub)
                        entries.append((sf.get(1, 0), sf.get(2, 0)))
                    slots = get_role_personalities(rid)
                    if rid and entries:
                        for index, item_id in entries:
                            if 1 <= index:
                                while len(slots) < index:
                                    slots.append({"id": 0, "type": 0})
                                slots[index - 1] = {
                                    "id": int(item_id),
                                    "type": personality_type_for_id(item_id)}
                        slots = set_role_personalities(rid, slots)
                    resp = f_varint(1, 0) + f_varint(2, rid)
                    for idx, s in enumerate(slots, 1):
                        resp += f_msg(3, f_varint(1, idx)
                                      + f_varint(2, int(s["id"])))
                    conn.sendall(build(2153, seq, resp))
                    log("  tx 2153 mb personality role=%d entries=%s" %
                        (rid, entries))
                elif msg_id == 6105:
                    # equip_decal_req -> persist one spray/emote slot.
                    fields = _parse_varints(body)
                    pos = fields.get(1, 0)
                    decal_uuid = fields.get(2, 0)
                    rid = fields.get(3, 0)
                    decal_id = fields.get(4, 0)
                    slots = get_role_decals(rid)
                    if rid and pos:
                        slots[int(pos)] = {"uuid": int(decal_uuid),
                                           "id": int(decal_id)}
                        set_role_decals(rid, slots)
                    resp = (f_varint(1, 0) + f_varint(2, pos)
                            + f_varint(3, decal_uuid) + f_varint(4, rid)
                            + f_varint(5, decal_id))
                    conn.sendall(build(6106, seq, resp))
                    log("  tx 6106 equip decal role=%d pos=%d id=%d" %
                        (rid, pos, decal_id))
                elif msg_id == 2090:
                    # role_skin_select_req: echo the ids so Lua applies the
                    # outfit in the Agents screen (a bare code=0 is ignored).
                    # Persist both the role's equipped skin and the chosen
                    # advanced variant for that base skin.
                    fields = _parse_varints(body)
                    rid = fields.get(1, 0)
                    sid = fields.get(2, 0)
                    adv = fields.get(3, 0)
                    if rid and sid:
                        player.set_equipped_skin(rid, sid)
                        player.set_role_skin_extra(sid, advanced_skin_id=adv)
                    resp = (f_varint(1, 0)
                            + f_varint(2, rid)
                            + f_varint(3, sid)
                            + f_varint(4, adv))
                    conn.sendall(build(2091, seq, resp))
                    log("  tx 2091 role skin -> role=%d skin=%d adv=%d" %
                        (rid, sid, adv))
                    if rid and sid:
                        conn.sendall(build(6101, seq, role_prepare_sync_body()))
                elif msg_id == 2122:
                    # role_select_flutter_req: skin_id + flutter_id (0 = off).
                    # OnRoleSelectFlutterRes writes flutter_id into the base
                    # skin server data; without the echoed ids the fly effect
                    # never appears equipped or applies in game.
                    fields = _parse_varints(body)
                    sid = fields.get(1, 0)
                    flutter = fields.get(2, 0)
                    if sid:
                        player.set_role_skin_extra(sid, flutter_id=flutter)
                    resp = (f_varint(1, 0)
                            + f_varint(2, sid)
                            + f_varint(3, flutter))
                    conn.sendall(build(2123, seq, resp))
                    log("  tx 2123 flutter -> skin=%d flutter=%d" %
                        (sid, flutter))
                elif msg_id == 6103:
                    # equip_weapon_req -> equip_weapon_res. The res must echo
                    # the ids AND carry the full weapon_slot list: Lua replaces
                    # the whole loadout with `weapons` and fires the 3D swap.
                    fields = _parse_varints(body)
                    rid = fields.get(1, 0)
                    slot = fields.get(3, 0)
                    wid = fields.get(4, 0) or fields.get(2, 0)
                    adv = fields.get(5, 0)
                    if rid and slot and wid:
                        player.set_equipped_weapon(rid, slot, wid)
                        player.set_weapon_advanced_skin(wid, adv)
                    resp = (f_varint(1, 0)
                            + f_varint(2, rid)
                            + f_varint(3, wid)
                            + f_varint(4, slot)
                            + f_varint(5, wid)
                            + weapon_slots_body(rid)
                            + f_varint(7, adv))
                    conn.sendall(build(6104, seq, resp))
                    log("  tx 6104 weapon role=%d slot=%d weapon=%d adv=%d" %
                        (rid, slot, wid, adv))
                    if rid and wid:
                        conn.sendall(build(6101, seq, role_prepare_sync_body()))
                elif msg_id == 6117:
                    # equip_multi_weapon_req: res has no echo, so push the new
                    # loadout via role_prepare_ntf (6102, roles in field 3).
                    for n, wt, sub in pb_parse(body):
                        if n == 1 and wt == 2:
                            fields = _parse_varints(sub)
                            rid = fields.get(1, 0)
                            slot = fields.get(3, 0)
                            wid = fields.get(4, 0) or fields.get(2, 0)
                            adv = fields.get(5, 0)
                            if rid and slot and wid:
                                player.set_equipped_weapon(rid, slot, wid)
                                player.set_weapon_advanced_skin(wid, adv)
                            conn.sendall(build(6102, seq,
                                               role_prepare_ntf_body(rid)))
                    conn.sendall(build(6118, seq, f_varint(1, 0)))
                    log("  tx 6118 equip_multi_weapon_res")
                elif msg_id == 6120:
                    # equip_weapon_advanced_skin_req -> persist + echo.
                    fields = _parse_varints(body)
                    wid = fields.get(1, 0)
                    adv = fields.get(2, 0)
                    if wid:
                        player.set_weapon_advanced_skin(wid, adv)
                    conn.sendall(build(6121, seq,
                                       f_varint(1, 0)
                                       + f_varint(2, wid)
                                       + f_varint(3, adv)))
                    log("  tx 6121 advanced skin res weapon=%d adv=%d" %
                        (wid, adv))
                elif msg_id == 6140:
                    # equip_all_personality_req -> copy roulette to all roles
                    fields = _parse_varints(body)
                    rid = fields.get(1, 0)
                    if rid:
                        copy_role_personalities(rid)
                    conn.sendall(build(6141, seq,
                                       f_varint(1, 0) + f_varint(2, rid)))
                    log("  tx 6141 equip all personality role=%d" % rid)
                elif msg_id == 6142:
                    # equip_all_decal_req -> copy decal slots to all roles
                    fields = _parse_varints(body)
                    rid = fields.get(1, 0)
                    if rid:
                        copy_role_decals(rid)
                    conn.sendall(build(6143, seq,
                                       f_varint(1, 0) + f_varint(2, rid)))
                    log("  tx 6143 equip all decal role=%d" % rid)
                elif msg_id == 2085:
                    fields = _parse_varints(body)
                    conn.sendall(build(2086, seq,
                                       f_varint(1, 0)
                                       + f_varint(2, fields.get(1, 0))))
                    log("  tx 2086 apply res")
                elif msg_id == 2304:
                    conn.sendall(build(2305, seq,
                                       get_player_setting_res_body(body)))
                    log("  tx 2305 get_player_setting_res")
                elif msg_id == 6900:
                    resp = build(6901, seq, achievement_list_res(body))
                    conn.sendall(resp)
                    log("  tx 6901: %s" % binascii.hexlify(resp).decode())
                    # initial sync is done: tell the client to leave the
                    # loading screen and enter the lobby
                    ntf = build(2057, seq, b"")
                    conn.sendall(ntf)
                    log("  tx 2057 NID_INIT_STATE_SYNC_FINISH_NTF: %s" %
                        binascii.hexlify(ntf).decode())
                elif msg_id == 8020:
                    conn.sendall(build(8021, seq, f_varint(1, 0)))
                    log("  tx 8021 salon_get_message_res")
                elif msg_id == 2401:
                    # player_guide_info_req -> player_guide_info_res
                    resp = build(2402, seq, f_varint(1, 0) + guide_info_body())
                    conn.sendall(resp)
                    log("  tx 2402 player_guide_info_res completed=%s" %
                        tut.is_completed())
                elif msg_id == 2404:
                    # update_player_guide_req -> update_player_guide_res
                    fields = _parse_varints(body)
                    gtype = fields.get(1, 0)
                    gvalue = fields.get(2, 0)
                    log("  update_player_guide_req type=%d value=%d" %
                        (gtype, gvalue))
                    # EGUIDE_TYPE_END(3) is the authoritative "guide finished"
                    # signal.  CREATE(1) with value 8 is the new-player
                    # guide's DONE_STEP and must also persist, otherwise the
                    # intro/naming guide replays on the next login.
                    if (gtype == 3 and gvalue) or (gtype == 1 and gvalue >= 8):
                        if mark_tutorial_complete(
                                "update_player_guide type=%d value=%d"
                                % (gtype, gvalue)):
                            log("TUTORIAL: marked complete by "
                                "update_player_guide")
                        ctx["guide_acked"] = True
                    resp = build(2405, seq, f_varint(1, 0))
                    conn.sendall(resp)
                    log("  tx 2405 update_player_guide_res")
                elif msg_id == 2410:
                    # player_guide_battle_settle_req -> settle_res
                    if GATE_ENABLED and GATE_LEAVE and not tut.is_completed():
                        _gate_pending(conn, seq, 2411, f_varint(1, 0),
                                      "guide battle finished (2410 settle)")
                    else:
                        if AUTO_TUTORIAL_COMPLETE and mark_tutorial_complete(
                                "guide battle settle (2410)"):
                            log("TUTORIAL: marked complete by 2410 settle")
                            push_tutorial_state(conn, seq)
                        conn.sendall(build(2411, seq, f_varint(1, 0)))
                        log("  tx 2411 player_guide_battle_settle_res")
                elif msg_id == 4001:
                    # team_create_req: create a custom room / training room /
                    # combined match room.  comb_mode (field 7) encodes the
                    # room mode type in bits 56+ and selected room modes in
                    # bits 0..55 (see RoomModeSelectProxy:CombineMode).
                    fields = _parse_varints(body)
                    mode = fields.get(1, 0) or 0
                    map_id = fields.get(2, 0) or 0
                    comb_mode = fields.get(7, 0) or 0
                    special = fields.get(4, 0) or 0
                    if comb_mode:
                        mode_type = comb_mode >> 56
                        mask = comb_mode & ((1 << 56) - 1)
                        selected = [bit + 1 for bit in range(56)
                                    if mask & (1 << bit)]
                        valid = [m for m in selected
                                 if any(int(rm["game_mode"]) == m
                                        and int(rm["mode_type"]) == mode_type
                                        for rm in getattr(unlocks,
                                                          "ROOM_MODES", []))]
                        if valid:
                            selected = valid
                        if selected:
                            mode = selected[0]
                        elif mode_type == 103:
                            mode = 31
                        elif mode_type == 102:
                            mode = 1
                        elif mode_type == 101:
                            mode = 3
                        else:
                            mode = 1
                        if not map_id:
                            pm = _room_play_mode_for_game_mode(mode)
                            map_id = _default_map_for_play_mode(pm)
                    if not mode:
                        mode = 3
                    if not map_id:
                        map_id = 1
                    old_queue = ctx.get("queue_cancel")
                    if old_queue is not None:
                        try:
                            old_queue.set()
                        except Exception:
                            pass
                    ctx["queue_ticket"] = None
                    ctx.pop("match_entering", None)
                    ROOM_STATE.update(mode=mode, map_id=map_id,
                                      comb_mode=comb_mode)
                    resp = (f_varint(1, 0)
                            + f_varint(2, mode)
                            + f_varint(3, map_id)
                            + f_varint(4, comb_mode))
                    conn.sendall(build(4002, seq, resp))
                    log("  tx 4002 team_create_res mode=%d map=%d "
                        "comb=%d" % (mode, map_id, comb_mode))
                    conn.sendall(build(4051, seq, map_sync_body()))
                    log("  tx 4051 map_sync_ntf")
                    conn.sendall(build(4017, seq, team_info_body(
                        mode, map_id, comb_mode, special)))
                    log("  tx 4017 team_info_ntf team=%d" % ROOM_TEAM_ID)
                elif msg_id == 2313:
                    # set_player_match_mode_req -> res (client keeps its own
                    # lastRoomModes after receiving code=0).
                    conn.sendall(build(2314, seq, f_varint(1, 0)))
                    log("  tx 2314 set_player_match_mode_res")
                elif msg_id == 2450:
                    conn.sendall(build(2451, seq,
                                       guide_picture_list_res_body()))
                    log("  tx 2451 guide_picture_list_res")
                elif msg_id == 2452:
                    one_id = _parse_varints(body).get(1, 0)
                    conn.sendall(build(2453, seq, f_varint(1, 0)
                                       + f_varint(2, one_id)))
                    log("  tx 2453 guide_picture_add_res id=%d" % one_id)
                elif msg_id == 2454:
                    conn.sendall(build(2455, seq, f_varint(1, 0)))
                    log("  tx 2455 guide_unlock_room_mode_res")
                elif msg_id == 2480:
                    conn.sendall(build(2481, seq,
                                       guide_battle_list_res_body()))
                    log("  tx 2481 guide_battle_list_res")
                elif msg_id == 4201:
                    # room_list_req -> one local room so the list is not empty
                    resp = (f_varint(1, 0)
                            + f_msg(2, room_profile_body())
                            + f_varint(3, 0))
                    conn.sendall(build(4202, seq, resp))
                    log("  tx 4202 room_list_res")
                elif msg_id == 4003:
                    # team_ready_req -> res + ready ntf for the local player
                    fields = _parse_varints(body)
                    status = fields.get(2, 1)
                    conn.sendall(build(4004, seq, f_varint(1, 0)))
                    ready = f_msg(1, f_varint(1, ACCOUNT_ID)
                                  + f_varint(2, status))
                    conn.sendall(build(4021, seq, ready))
                    log("  tx 4004/4021 ready status=%d" % status)
                elif msg_id == 2417:
                    # get_train_battle_score_req -> echo requested id
                    fields = _parse_varints(body)
                    battle = (f_varint(1, fields.get(1, 0))
                              + f_varint(2, 0)
                              + f_varint(3, 0)
                              + f_varint(4, 0))
                    conn.sendall(build(2418, seq, f_varint(1, 0)
                                       + f_msg(2, battle)))
                    log("  tx 2418 train battle score")
                elif msg_id == 7403:
                    # battlepass_reward_req -> grant level/vip reward
                    fields = _parse_varints(body)
                    lvl = _int_value(fields.get(1, 0), 0)
                    vip = _int_value(fields.get(2, 0), 0) != 0
                    bp_changed, bp_attrs, bp_obt = \
                        battlepass_claim_reward(lvl, vip)
                    conn.sendall(build(7404, seq,
                                       f_varint(1, 0)
                                       + f_varint(2, lvl)
                                       + f_varint(3, 1 if vip else 0)))
                    log("  tx 7404 battlepass reward res lvl=%d vip=%d" %
                        (lvl, 1 if vip else 0))
                    push_bag_updates(conn, seq, bp_changed, bp_obt,
                                     bp_attrs)
                elif msg_id in (7421, 7423):
                    # claim-all: grant every unclaimed level reward; client
                    # marks every level taken after code=0.
                    bpa_changed, bpa_attrs, bpa_obt = \
                        battlepass_claim_all()
                    rid = 7422 if msg_id == 7421 else 7424
                    conn.sendall(build(rid, seq, f_varint(1, 0)))
                    log("  tx %d battlepass reward_all res items=%r" %
                        (rid, bpa_obt))
                    push_bag_updates(conn, seq, bpa_changed, bpa_obt,
                                     bpa_attrs)
                elif msg_id == 4043:
                    # team_enter_practice_req -> team_enter_practice_res
                    fields = _parse_varints(body)
                    train_type = fields.get(1, 0)
                    is_tutorial = train_type in TUTORIAL_TRAIN_TYPES
                    if is_tutorial:
                        ctx["tutorial"] = True
                    log("  team_enter_practice_req train_type=%d tutorial=%s"
                        % (train_type, is_tutorial))
                    resp_body = f_varint(1, 0) + f_varint(2, train_type)
                    if (is_tutorial and GATE_ENABLED and GATE_ENTRY
                            and not tut.is_completed()):
                        _gate_pending(
                            conn, seq, 4044, resp_body,
                            "tutorial entry (4043 train_type=%d)" % train_type)
                    else:
                        conn.sendall(build(4044, seq, resp_body))
                        log("  tx 4044 team_enter_practice_res train_type=%d"
                            % train_type)
                        conn.sendall(build(4045, seq,
                                           f_varint(1, ACCOUNT_ID)))
                        log("  tx 4045 team_enter_practice_ntf")
                elif msg_id == 4046:
                    # team_leave_practice_req -> team_leave_practice_res
                    # The novice tutorial is native/local: it never asks the
                    # lobby to enter practice, but it *does* send 4046 when
                    # the match ends.  This is our reliable completion point.
                    was_tutorial = ctx.get("tutorial", False)
                    ctx["tutorial"] = False
                    resp_body = f_varint(1, 0)
                    if (GATE_ENABLED and GATE_LEAVE
                            and not tut.is_completed()):
                        _gate_pending(
                            conn, seq, 4047, resp_body,
                            "tutorial finished (4046 leave practice, "
                            "entered=%s)" % was_tutorial)
                    else:
                        marked = (AUTO_TUTORIAL_COMPLETE and
                                  mark_tutorial_complete(
                                      "team_leave_practice (4046 tutorial finished)"))
                        if marked:
                            log("TUTORIAL: marked complete by 4046 leave "
                                "practice")
                        conn.sendall(build(4047, seq, resp_body))
                        log("  tx 4047 team_leave_practice_res")
                        if marked:
                            push_tutorial_state(conn, seq)
                elif msg_id == 2408 and BATTLE_HOST:
                    # player_guide_battle_req -> player_guide_battle_res
                    battle_type = 0
                    for n, wt, v in pb_parse(body):
                        if n == 1 and wt == 0:
                            battle_type = v
                    resp_body = (
                        f_str(1, BATTLE_HOST)
                        + f_varint(2, BATTLE_PORT)
                        + f_varint(3, BATTLE_ROOM)
                        + f_str(4, str(BATTLE_TOKEN))
                        + f_varint(5, int(time.time()))
                        + f_varint(6, battle_type))
                    resp = build(2409, seq, resp_body)
                    conn.sendall(resp)
                    log("  tx 2409 guide battle -> %s:%d type=%d" %
                        (BATTLE_HOST, BATTLE_PORT, battle_type))
                elif msg_id == 3001 and (FAKE_QUEUE or not BATTLE_HOST):
                    # match_join_req -> offline fake queue: immediate res +
                    # match_join_ntf, delayed match_complete_ntf, then 3010
                    # confirm -> enter_battle_ntf(ip=offline) -> local map.
                    ticket = ((int(time.time() * 1000) & 0x7fffffff) | 1)
                    expect = max(1, int(round(FAKE_QUEUE_SECONDS)))
                    conn.sendall(build(3002, seq,
                                       f_varint(1, 0)
                                       + f_varint(2, 0)
                                       + f_varint(3, 0)
                                       + f_varint(6, 0)
                                       + f_varint(7, 0)
                                       + f_varint(8, 0)))
                    log("  tx 3002 match_join_res (fake queue)")
                    conn.sendall(build(3007, seq,
                                       f_varint(1, 0)
                                       + f_varint(2, ticket)
                                       + f_varint(3, expect)))
                    log("  tx 3007 match_join_ntf ticket=%d expect=%d" %
                        (ticket, expect))
                    start_fake_queue(conn, seq, ctx, ticket)
                elif msg_id == 3001 and BATTLE_HOST:
                    # match_join_req -> match_join_res, then the two
                    # server-driven notifications that hand out the DS.
                    resp = build(3002, seq, schema_body(3002)
                                 if SCHEMA_ENABLED else f_varint(1, 0))
                    conn.sendall(resp)
                    log("  tx 3002 match_join_res")
                    complete = build(3005, seq,
                                     f_varint(1, 0)      # code
                                     + f_varint(2, 0)    # mode
                                     + f_varint(3, 1)    # map_id
                                     + f_varint(5, BATTLE_ROOM))
                    conn.sendall(complete)
                    log("  tx 3005 match_complete_ntf")
                    enter = build(3006, seq,
                                  f_varint(1, 0)
                                  + f_str(2, BATTLE_HOST)
                                  + f_varint(3, BATTLE_PORT)
                                  + f_varint(4, BATTLE_ROOM)
                                  + f_varint(5, BATTLE_TOKEN)
                                  + f_varint(6, 0))
                    conn.sendall(enter)
                    log("  tx 3006 enter_battle_ntf -> %s:%d" %
                        (BATTLE_HOST, BATTLE_PORT))
                elif msg_id == 3003:
                    # match_quit_req -> res + quit ntf, cancel fake queue.
                    fields = _parse_varints(body)
                    ticket = _int_value(fields.get(1, 0), 0)
                    cancel_ev = ctx.get("queue_cancel")
                    if cancel_ev is not None:
                        try:
                            cancel_ev.set()
                        except Exception:
                            pass
                    ctx["queue_ticket"] = None
                    conn.sendall(build(3004, seq, f_varint(1, 0)))
                    conn.sendall(build(3008, seq,
                                       f_varint(1, 0)
                                       + f_varint(2, 0)
                                       + f_varint(3, ACCOUNT_ID)))
                    log("  tx 3004/3008 match_quit ticket=%d" % ticket)
                elif msg_id == 3010:
                    # ready_confirm_req -> res + ntf; enter local match soon.
                    conn.sendall(build(3011, seq, f_varint(1, 0)))
                    conn.sendall(build(3012, seq,
                                       f_varint(1, ACCOUNT_ID)))
                    log("  tx 3011/3012 ready_confirm")
                    if not ctx.get("match_entering"):
                        ctx["match_entering"] = True
                        mode = int(ROOM_STATE.get("mode", 1) or 1)
                        map_id = int(ROOM_STATE.get("map_id", 0) or 0)
                        valid_ids = set(getattr(unlocks, "MAP_IDS", []))
                        if map_id not in valid_ids or map_id <= 1:
                            map_id = _room_default_map(mode)
                        token = int(ctx.get("queue_ticket")
                                    or BATTLE_TOKEN or 1)

                        def send_enter():
                            time.sleep(max(0.0, FAKE_QUEUE_ENTER_DELAY))
                            try:
                                conn.sendall(build(
                                    3006, seq,
                                    fake_enter_battle_body(map_id, token)))
                                log("  tx 3006 enter_battle_ntf "
                                    "(offline local) map=%d room=%d" %
                                    (map_id,
                                     int(ROOM_STATE.get("team_id",
                                                        ROOM_TEAM_ID))))
                            except Exception as exc:
                                log("  enter battle push err %r" % (exc,))

                        threading.Thread(target=send_enter, daemon=True).start()
                elif msg_id == 4092:
                    # team_call_ready_req: leader taps Ready Up in the
                    # single-player room; broadcast call-ready and mark self
                    # ready so the Start button appears.
                    conn.sendall(build(4093, seq, b""))
                    ready = f_msg(1, f_varint(1, ACCOUNT_ID)
                                  + f_varint(2, 1))
                    conn.sendall(build(4021, seq, ready))
                    log("  tx 4093/4021 team_call_ready -> self ready")
                elif msg_id == 11901:
                    conn.sendall(build(11902, seq, lottery_info_res_body()))
                    log("  tx 11902 get_lottery_info_res")
                elif msg_id == 11903:
                    fields = _parse_varints(body)
                    lid = fields.get(1, 0)
                    count = fields.get(2, 0)
                    resp_body, tickets = lottery_do_draw(lid, count)
                    conn.sendall(build(11904, seq, resp_body))
                    log("  tx 11904 do_lottery_res id=%d count=%d tickets=%s" %
                        (lid, count, tickets))
                    if tickets is not None:
                        conn.sendall(build(
                            5052, seq, lottery_bag_part_body(tickets)))
                        log("  tx 5052 bag_part_items_sync_ntf lottery "
                            "tickets=%d" % tickets)
                elif msg_id == 11905:
                    lid = _parse_varints(body).get(1, 0)
                    conn.sendall(build(11906, seq, lottery_prob_res_body(lid)))
                    log("  tx 11906 get_lottery_prob_res id=%d" % lid)
                elif msg_id == 11908:
                    fields = _parse_varints(body)
                    lid = fields.get(3, 0)
                    start_pos = fields.get(1, 1)
                    end_pos = fields.get(2, 0)
                    conn.sendall(build(
                        11909, seq,
                        lottery_history_res_body(lid, start_pos, end_pos)))
                    log("  tx 11909 get_lottery_history_res id=%d %d..%d" %
                        (lid, start_pos, end_pos))
                elif msg_id == 11911:
                    fields = _parse_varints(body)
                    lid = fields.get(1, 0)
                    op_type = fields.get(2, 0)
                    up_id = fields.get(3, 0)
                    selected = player.lottery_set_selected_up(
                        up_id if op_type == 1 else 0)
                    resp = (f_varint(1, 0)
                            + f_varint(2, lid)
                            + f_varint(3, op_type)
                            + f_varint(4, selected))
                    conn.sendall(build(11912, seq, resp))
                    log("  tx 11912 lottery_select_up_res id=%d up=%d" %
                        (lid, selected))
                elif msg_id == 11913:
                    state = player.lottery_state()
                    selected_up = int(state.get("selected_up") or 0)
                    resp = f_varint(1, 0) + f_varint(3, selected_up)
                    conn.sendall(build(11914, seq, resp))
                    log("  tx 11914 lottery_up_lottery_list_res up=%d" %
                        selected_up)
                elif msg_id == 11915:
                    fields = _parse_varints(body)
                    lid = fields.get(1, 0)
                    item_id = fields.get(2, 0)
                    if lid:
                        player.lottery_set_choose(lid, item_id)
                    resp = (f_varint(1, 0)
                            + f_varint(2, lid)
                            + f_varint(3, item_id))
                    conn.sendall(build(11916, seq, resp))
                    log("  tx 11916 lottery_choose_direction_res id=%d item=%d"
                        % (lid, item_id))
                elif msg_id == 2067:
                    # setting_sync_req -> setting_sync_res
                    conn.sendall(build(2068, seq,
                                       setting_sync_res_body(body)))
                    log("  tx 2068 setting_sync_res")
                elif msg_id == 2069:
                    # setting_update_req -> persist client settings (birthday
                    # one-time flag key 495, privacy/gameplay switches...)
                    conn.sendall(build(2070, seq,
                                       setting_update_res_body(body)))
                    log("  tx 2070 setting_update_res")
                elif msg_id == 2302:
                    conn.sendall(build(2303, seq,
                                       set_player_setting_res_body(body)))
                    log("  tx 2303 set_player_setting_res")
                elif msg_id == 12883:
                    birthday = _int_value(
                        _parse_varints(body).get(1, 0), 0)
                    saved = set_player_birthday(birthday)
                    conn.sendall(build(
                        12884, seq,
                        f_varint(1, 0) + f_varint(2, saved)))
                    log("  tx 12884 birthday_record_res birthday=%d" % saved)
                elif msg_id == 12886:
                    rid = _int_value(
                        _parse_varints(body).get(1, 0), 0)
                    conn.sendall(build(
                        12887, seq, f_varint(1, 0) + f_varint(2, rid)))
                    log("  tx 12887 birthday_reward_res role=%d" % rid)
                elif msg_id == 11351:
                    conn.sendall(build(
                        11352, seq,
                        world_chat_modify_channel_res_body(body)))
                    log("  tx 11352 world_chat_modify_channel_res")
                elif msg_id == 11353:
                    conn.sendall(build(
                        11354, seq,
                        world_chat_all_channel_res_body(body)))
                    log("  tx 11354 world_chat_all_channel_res")
                elif msg_id == 11355:
                    channel, msg = _world_chat_send_req_fields(body)
                    if channel <= 0:
                        channel = CHAT_DEFAULT_WORLD
                    now = int(time.time())
                    item = _self_chat_message(msg, now)
                    hist_after_send = chat_append(channel, item)
                    # The sender receives this message immediately via the
                    # 11357 self echo; keep the per-connection poll cursor in
                    # sync so the next 11359 poll doesn't deliver it twice.
                    ctx.setdefault("chat_cursors", {})[str(channel)] = \
                        len(hist_after_send)
                    conn.sendall(build(11356, seq,
                                       world_chat_send_res_body()))
                    log("  tx 11356 world_chat_send_res channel=%d" % channel)
                    conn.sendall(build(
                        11357, seq,
                        world_chat_recv_ntf_body(channel, item)))
                    log("  tx 11357 world_chat_recv_ntf (self echo) "
                        "channel=%d" % channel)
                elif msg_id == 11359:
                    conn.sendall(build(
                        11360, seq,
                        world_chat_msgs_res_body(body, ctx)))
                    log("  tx 11360 world_chat_msgs_res")
                elif msg_id == 11201:
                    conn.sendall(build(11202, seq, mail_send_res_body()))
                    log("  tx 11202 mail_send_res")
                elif msg_id == 11203:
                    conn.sendall(build(11204, seq, mail_load_res_body()))
                    log("  tx 11204 mail_load_res")
                elif msg_id == 11205:
                    conn.sendall(build(11206, seq,
                                       mail_read_res_body(body)))
                    log("  tx 11206 mail_read_res")
                elif msg_id == 11207:
                    conn.sendall(build(11208, seq,
                                       mail_delete_res_body(body)))
                    log("  tx 11208 mail_delete_res")
                elif msg_id == 11209:
                    res_body, m_changed, m_attrs, m_obtained = \
                        mail_take_attach_result(body)
                    conn.sendall(build(11210, seq, res_body))
                    log("  tx 11210 mail_attach_take_res items=%r" %
                        (m_obtained,))
                    push_bag_updates(conn, seq, m_changed, m_obtained,
                                     m_attrs)
                elif msg_id == 11518:
                    conn.sendall(build(11519, seq,
                                       shop_cfg_data_res_body()))
                    log("  tx 11519 shop_cfg_data_res")
                elif msg_id == 11520:
                    conn.sendall(build(11521, seq,
                                       shop_limit_data_res_body()))
                    log("  tx 11521 shop_limit_data_res")
                elif msg_id == 11545:
                    conn.sendall(build(11546, seq,
                                       shop_daily_random_res_body()))
                    log("  tx 11546 shop_daily_random_res")
                elif msg_id == 11549:
                    conn.sendall(build(11550, seq,
                                       pay_directly_goods_cfgs_res_body()))
                    log("  tx 11550 pay_directly_goods_cfgs_res")
                elif msg_id == 11601:
                    conn.sendall(build(11602, seq,
                                       recharge_commodity_sync_res_body()))
                    log("  tx 11602 recharge_commodity_sync_res")
                elif msg_id == 11503:
                    req_fields = _parse_varints(body)
                    goods_id = _int_value(req_fields.get(1, 0), 0)
                    res_body, s_changed, s_attrs, _s_obt = \
                        shop_buy_commodity_result(body)
                    conn.sendall(build(11504, seq, res_body))
                    log("  tx 11504 shop_buy_commodity_res goods=%d" %
                        goods_id)
                    if _parse_varints(res_body).get(1, 0) == 0:
                        conn.sendall(build(11517, seq,
                                           shop_limit_buy_ntf_body(goods_id)))
                        log("  tx 11517 shop_limit_buy_ntf goods=%d" %
                            goods_id)
                        push_bag_updates(conn, seq, s_changed, None, s_attrs)
                elif msg_id == 12001:
                    conn.sendall(build(12002, seq,
                                       activity_preview_list_res_body()))
                    log("  tx 12002 activity_preview_list_res")
                elif msg_id == 7801:
                    res_body, updates, t_changed, t_attrs, t_obtained = \
                        task_prize_res_body(body)
                    conn.sendall(build(7802, seq, res_body))
                    log("  tx 7802 take_task_prize_res items=%r" %
                        (t_obtained,))
                    if updates:
                        conn.sendall(build(7406, seq,
                                           _task_update_ntf_body(updates)))
                        log("  tx 7406 task progress update (%d)" %
                            len(updates))
                        if any(u[1] == PROF_TASK_TYPE for u in updates):
                            conn.sendall(build(3102, seq,
                                               print_list_ntf_body()))
                            log("  tx 3102 print_list_ntf (badge update)")
                    push_bag_updates(conn, seq, t_changed, t_obtained,
                                     t_attrs)
                elif msg_id == 7803:
                    res_body, updates = task_pass_res_body(body)
                    conn.sendall(build(7804, seq, res_body))
                    log("  tx 7804 task_pass_res")
                    if updates:
                        conn.sendall(build(7406, seq,
                                           _task_update_ntf_body(updates)))
                        log("  tx 7406 task_progress_ntf from task_pass")
                elif msg_id == 7807:
                    conn.sendall(build(7808, seq,
                                       seven_day_task_stage_res_body()))
                    log("  tx 7808 seven_day_task_stage_res")
                elif msg_id == 7809:
                    res_body, sd_changed, sd_attrs, sd_obtained = \
                        seven_day_stage_reward_res_body(body)
                    conn.sendall(build(7810, seq, res_body))
                    log("  tx 7810 seven_day_stage_reward_res items=%r" %
                        (sd_obtained,))
                    push_bag_updates(conn, seq, sd_changed, sd_obtained,
                                     sd_attrs)
                elif msg_id == 3100:
                    conn.sendall(build(3101, seq, print_list_res_body()))
                    log("  tx 3101 print_list_res")
                elif msg_id == 11401:
                    conn.sendall(build(11402, seq,
                                       rank_data_res_body(body)))
                    log("  tx 11402 rank_data_res")
                elif msg_id == 11404:
                    conn.sendall(build(11405, seq,
                                       rank_city_code_res_body()))
                    log("  tx 11405 rank_get_cur_city_code_res")
                elif msg_id == 11406:
                    conn.sendall(build(11407, seq,
                                       rank_set_city_code_res_body(body)))
                    log("  tx 11407 rank_set_cur_city_code_res")
                elif msg_id == 11408:
                    conn.sendall(build(11409, seq,
                                       rank_friend_data_res_body(body)))
                    log("  tx 11409 rank_get_friend_data_res")
                elif msg_id == 11411:
                    conn.sendall(build(11412, seq,
                                       rank_block_hole_res_body()))
                    log("  tx 11412 rank_get_block_hole_rank_res")
                elif msg_id == 11413:
                    conn.sendall(build(11414, seq,
                                       rank_search_res_body(body)))
                    log("  tx 11414 rank_search_res")
                elif msg_id == 5053:
                    resp, iu_changed, iu_obt, iu_attrs = \
                        item_use_result(body)
                    iu_uuid = _int_value(_parse_varints(body).get(1, 0), 0)
                    iu_item = _int_value(_parse_varints(body).get(2, 0), 0)
                    iu_cnt = max(1, _int_value(
                        _parse_varints(body).get(3, 0), 1))
                    conn.sendall(build(5054, seq, resp))
                    log("  tx 5054 item_use_res item=%d count=%d code=%d" %
                        (iu_item or iu_uuid, iu_cnt,
                         _parse_varints(resp).get(1, 0)))
                    push_bag_updates(conn, seq, iu_changed, iu_obt,
                                     iu_attrs)
                elif msg_id == 5055:
                    resp, se_changed, se_obt, se_attrs = \
                        bag_item_sell_result(body)
                    conn.sendall(build(5066, seq, resp))
                    log("  tx 5066 bag_item_sell_res uuid=%d" %
                        _int_value(_parse_varints(body).get(1, 0), 0))
                    push_bag_updates(conn, seq, se_changed, se_obt,
                                     se_attrs)
                elif msg_id == 5071:
                    resp, og_changed, og_obt, og_attrs = \
                        optional_gift_use_result(body)
                    conn.sendall(build(5072, seq, resp))
                    log("  tx 5072 optional_gift_use_res code=%d" %
                        _parse_varints(resp).get(1, 0))
                    push_bag_updates(conn, seq, og_changed, og_obt,
                                     og_attrs)
                elif msg_id == 5076:
                    resp, rg_changed, _rg_obt, rg_attrs = \
                        item_use_ret_gift_result(body)
                    conn.sendall(build(5077, seq, resp))
                    log("  tx 5077 item_use_ret_gift_res code=%d" %
                        _parse_varints(resp).get(1, 0))
                    # Client TreasureBoxProxy shows the result from the 5077
                    # response itself; update bag counts silently here.
                    push_bag_updates(conn, seq, rg_changed, None, rg_attrs)
                elif response_id(msg_id) is not None:
                    # Generic lobby response. With the catalog available
                    # this is a type-correct body that fills exactly the
                    # fields the Lua handler reads; without it, code=0.
                    rid = response_id(msg_id)
                    body_out = schema_body(rid) if SCHEMA_ENABLED else f_varint(1, 0)
                    resp = build(rid, seq, body_out)
                    conn.sendall(resp)
                    log("  tx generic %d: %s" %
                        (rid, binascii.hexlify(resp).decode()))
                else:
                    log("  unhandled msg %d" % msg_id)
    except Exception as e:
        log("error %r" % (e,))
    finally:
        try:
            conn.close()
        except Exception:
            pass


def main():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((HOST, PORT))
    s.listen(16)
    log("listening on %s:%d (lobby -> %s:%d)" % (HOST, PORT, LOBBY_HOST, LOBBY_PORT))
    while True:
        conn, addr = s.accept()
        threading.Thread(target=handle, args=(conn, addr), daemon=True).start()


if __name__ == "__main__":
    main()
