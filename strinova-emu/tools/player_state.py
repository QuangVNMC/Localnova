#!/usr/bin/env python3
"""Persistent player profile (nickname) for the Strinova local server.

The client opens the ``PlayerNamePage`` guide step after the intro sequence.
With an existing profile it sends ``player_rename_req`` (2406) instead of
``player_create_req`` (2063); the reply must echo a profile or the naming page
never closes and the new-player guide never advances.  Keep the chosen name in
a small JSON file so every later login and sync message carries it.

Library use::

    import player_state
    player_state.nick()          # -> "Player" or the saved name
    player_state.set_nick("...") # persist and return the trimmed name

CLI::

    python3 tools/player_state.py status
    python3 tools/player_state.py name <nickname>
    python3 tools/player_state.py reset

Environment
-----------
PLAYER_STATE   path of the JSON state file
"""
import json
import os
import tempfile
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
_DEFAULT_DIR = os.path.normpath(os.path.join(_HERE, "..", "work", "tmp"))

DEFAULT_NICK = "Player"
MAX_NICK_LEN = 24

# Defaults for the profile "CUSTOM PERSONALIZATION" state.  These are stored
# in the same JSON file under a "profile" object so selections survive
# relogin/restart:
#   icon / icon_frame   HeadSculpture avatar + frame (6804)
#   avatar_id / border_id / medals  Business Card (Player Chip, 6401)
#   skin_list           Profile skin showcase (6828)
#   module_list / battle_fields  Profile home-page layout data
#   role_module         Profile showcase role (6820)
#   sex / privacy_type  Profile personal info toggles
PROFILE_DEFAULTS = {
    "icon": 3010001,
    "icon_frame": 3020001,
    "avatar_id": 0,
    "border_id": 0,
    "medals": [],
    "skin_list": [],
    "module_list": [],
    "battle_fields": [],
    "role_module": None,
    "sex": 1,
    "privacy_type": 0,
}

_lock = threading.RLock()


def state_path():
    return os.environ.get("PLAYER_STATE") or os.path.join(
        _DEFAULT_DIR, "player_state.json")


def _read():
    path = state_path()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def _write(data):
    path = state_path()
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".player_state.", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def sanitize(nick):
    """Return a client-safe nickname or the default."""
    if not isinstance(nick, str):
        return DEFAULT_NICK
    nick = nick.strip()
    # The client rejects control characters and whitespace-only names.
    nick = "".join(ch for ch in nick if ch.isprintable())
    nick = nick.strip()
    if not nick:
        return DEFAULT_NICK
    return nick[:MAX_NICK_LEN]


def nick():
    data = _read()
    return sanitize(data.get("nick"))


def set_nick(name):
    name = sanitize(name)
    with _lock:
        data = _read()
        data["nick"] = name
        data["updated"] = int(__import__("time").time())
        _write(data)
    return name


def profile(key, default=None):
    """Return one persisted customization field (deep-copied)."""
    import copy
    data = _read()
    prof = data.get("profile")
    if not isinstance(prof, dict):
        prof = {}
    if key in prof:
        return copy.deepcopy(prof[key])
    if default is not None:
        return copy.deepcopy(default)
    return copy.deepcopy(PROFILE_DEFAULTS.get(key))


def set_profile(**kwargs):
    """Persist one or more customization fields atomically."""
    with _lock:
        data = _read()
        prof = data.get("profile")
        if not isinstance(prof, dict):
            prof = {}
        prof.update(kwargs)
        data["profile"] = prof
        data["updated"] = int(__import__("time").time())
        _write(data)
    return dict(prof)


# ---- equipped Agents loadout / role-skin upgrade state --------------------
# These live next to "profile" in the same state file so skin/weapon/flutter
# selections survive both a relogin and a dirsrv restart.  Only explicit
# overrides are stored; dirsrv merges them over the generated defaults.
def _dict_field(key):
    raw = _read().get(key)
    return raw if isinstance(raw, dict) else {}


def _int_dict(key):
    out = {}
    for k, v in _dict_field(key).items():
        try:
            kk, vv = int(k), int(v)
        except (TypeError, ValueError):
            continue
        if kk > 0 and vv >= 0:
            out[kk] = vv
    return out


def equipped_skins():
    """Persisted role_id -> equipped base role-skin overrides."""
    return {rid: sid for rid, sid in _int_dict("equipped_skins").items()
            if sid > 0}


def set_equipped_skin(role_id, skin_id):
    with _lock:
        data = _read()
        table = data.get("equipped_skins")
        if not isinstance(table, dict):
            table = {}
        table[str(int(role_id))] = int(skin_id)
        data["equipped_skins"] = table
        data["updated"] = int(__import__("time").time())
        _write(data)
    return int(skin_id)


def role_skin_extra():
    """Persisted skin_id -> {advanced_skin_id, flutter_id}."""
    out = {}
    for k, v in _dict_field("role_skin_extra").items():
        try:
            sid = int(k)
        except (TypeError, ValueError):
            continue
        if sid <= 0 or not isinstance(v, dict):
            continue
        entry = {}
        for field in ("advanced_skin_id", "flutter_id"):
            try:
                value = int(v.get(field, 0) or 0)
            except (TypeError, ValueError):
                value = 0
            entry[field] = max(0, value)
        out[sid] = entry
    return out


def set_role_skin_extra(skin_id, advanced_skin_id=None, flutter_id=None):
    """Update one or both extra fields for a base role skin."""
    with _lock:
        data = _read()
        table = data.get("role_skin_extra")
        if not isinstance(table, dict):
            table = {}
        key = str(int(skin_id))
        entry = table.get(key)
        if not isinstance(entry, dict):
            entry = {}
        if advanced_skin_id is not None:
            entry["advanced_skin_id"] = max(0, int(advanced_skin_id))
        if flutter_id is not None:
            entry["flutter_id"] = max(0, int(flutter_id))
        table[key] = entry
        data["role_skin_extra"] = table
        data["updated"] = int(__import__("time").time())
        _write(data)
    return dict(entry)


def equipped_weapons():
    """Persisted role_id -> {slot_pos: weapon_id} overrides."""
    out = {}
    for k, v in _dict_field("equipped_weapons").items():
        try:
            rid = int(k)
        except (TypeError, ValueError):
            continue
        if rid <= 0 or not isinstance(v, dict):
            continue
        slots = {}
        for sk, wv in v.items():
            try:
                slot, wid = int(sk), int(wv)
            except (TypeError, ValueError):
                continue
            if slot > 0 and wid > 0:
                slots[slot] = wid
        if slots:
            out[rid] = slots
    return out


def set_equipped_weapon(role_id, slot_pos, weapon_id):
    with _lock:
        data = _read()
        table = data.get("equipped_weapons")
        if not isinstance(table, dict):
            table = {}
        role_key = str(int(role_id))
        slots = table.get(role_key)
        if not isinstance(slots, dict):
            slots = {}
        slots[str(int(slot_pos))] = int(weapon_id)
        table[role_key] = slots
        data["equipped_weapons"] = table
        data["updated"] = int(__import__("time").time())
        _write(data)
    return int(weapon_id)


def weapon_advanced_skin():
    """Persisted base weapon_id -> equipped advanced skin id."""
    return _int_dict("weapon_advanced_skin")


def set_weapon_advanced_skin(weapon_id, advanced_skin_id):
    with _lock:
        data = _read()
        table = data.get("weapon_advanced_skin")
        if not isinstance(table, dict):
            table = {}
        table[str(int(weapon_id))] = max(0, int(advanced_skin_id))
        data["weapon_advanced_skin"] = table
        data["updated"] = int(__import__("time").time())
        _write(data)
    return int(advanced_skin_id)


# ---- Agents quick chat / spray / emote + apartment settings ---------------
def _put_role_entry(table_key, role_id, value):
    with _lock:
        data = _read()
        table = data.get(table_key)
        if not isinstance(table, dict):
            table = {}
        table[str(int(role_id))] = value
        data[table_key] = table
        data["updated"] = int(__import__("time").time())
        _write(data)
    return value


def role_communications():
    """Persisted role_id -> [{id, type}] voice/action communication slots."""
    out = {}
    for k, v in _dict_field("role_communications").items():
        try:
            rid = int(k)
        except (TypeError, ValueError):
            continue
        if rid <= 0 or not isinstance(v, list):
            continue
        entries = []
        for item in v:
            if not isinstance(item, dict):
                continue
            try:
                entry_id = max(0, int(item.get("id", 0) or 0))
                entry_type = max(0, int(item.get("type", 0) or 0))
            except (TypeError, ValueError):
                continue
            entries.append({"id": entry_id, "type": entry_type})
        if entries:
            out[rid] = entries
    return out


def set_role_communications(role_id, entries):
    normalized = []
    for item in entries or []:
        if not isinstance(item, dict):
            continue
        normalized.append({
            "id": max(0, int(item.get("id", 0) or 0)),
            "type": max(0, int(item.get("type", 0) or 0)),
        })
    return _put_role_entry("role_communications", role_id, normalized)


def role_decals():
    """Persisted role_id -> {decal_pos: {uuid, id}} spray-slot state."""
    out = {}
    for k, v in _dict_field("role_decals").items():
        try:
            rid = int(k)
        except (TypeError, ValueError):
            continue
        if rid <= 0 or not isinstance(v, dict):
            continue
        slots = {}
        for sk, sv in v.items():
            try:
                pos = int(sk)
            except (TypeError, ValueError):
                continue
            if pos <= 0 or not isinstance(sv, dict):
                continue
            try:
                did = max(0, int(sv.get("id", sv.get("decal_id", 0)) or 0))
                uid = max(0, int(sv.get("uuid", sv.get("decal_uuid", did)) or 0))
            except (TypeError, ValueError):
                continue
            slots[pos] = {"uuid": uid, "id": did}
        if slots:
            out[rid] = slots
    return out


def set_role_decals(role_id, slots):
    normalized = {}
    for key, value in (slots or {}).items():
        try:
            pos = int(key)
        except (TypeError, ValueError):
            continue
        if pos <= 0 or not isinstance(value, dict):
            continue
        did = max(0, int(value.get("id", 0) or 0))
        uid = max(0, int(value.get("uuid", did) or 0))
        normalized[pos] = {"uuid": uid, "id": did}
    return _put_role_entry("role_decals", role_id, normalized)


def role_personalities():
    """Persisted role_id -> [{id, type}] 8-slot roulette state."""
    out = {}
    for k, v in _dict_field("role_personalities").items():
        try:
            rid = int(k)
        except (TypeError, ValueError):
            continue
        if rid <= 0 or not isinstance(v, list):
            continue
        slots = []
        for item in v:
            if not isinstance(item, dict):
                slots.append({"id": 0, "type": 0})
                continue
            try:
                item_id = max(0, int(item.get("id", 0) or 0))
                item_type = max(0, int(item.get("type", 0) or 0))
            except (TypeError, ValueError):
                item_id, item_type = 0, 0
            slots.append({"id": item_id, "type": item_type})
        if slots:
            out[rid] = slots
    return out


def set_role_personalities(role_id, slots):
    normalized = []
    for item in slots or []:
        if not isinstance(item, dict):
            normalized.append({"id": 0, "type": 0})
            continue
        normalized.append({
            "id": max(0, int(item.get("id", 0) or 0)),
            "type": max(0, int(item.get("type", 0) or 0)),
        })
    return _put_role_entry("role_personalities", role_id, normalized)


def role_mb_communications():
    """Persisted role_id -> {mode: [quick_voice_ids]}."""
    out = {}
    for k, v in _dict_field("role_mb_communications").items():
        try:
            rid = int(k)
        except (TypeError, ValueError):
            continue
        if rid <= 0 or not isinstance(v, dict):
            continue
        modes = {}
        for mk, mv in v.items():
            try:
                mode = int(mk)
            except (TypeError, ValueError):
                continue
            if mode <= 0 or not isinstance(mv, list):
                continue
            vals = []
            for item in mv:
                try:
                    value = int(item)
                except (TypeError, ValueError):
                    continue
                if value >= 0:
                    vals.append(value)
            modes[mode] = vals
        if modes:
            out[rid] = modes
    return out


def set_role_mb_communications(role_id, mode, values):
    with _lock:
        data = _read()
        table = data.get("role_mb_communications")
        if not isinstance(table, dict):
            table = {}
        role_key = str(int(role_id))
        modes = table.get(role_key)
        if not isinstance(modes, dict):
            modes = {}
        cleaned = []
        for item in values or []:
            try:
                value = int(item)
            except (TypeError, ValueError):
                continue
            if value >= 0:
                cleaned.append(value)
        modes[str(int(mode))] = cleaned
        table[role_key] = modes
        data["role_mb_communications"] = table
        data["updated"] = int(__import__("time").time())
        _write(data)
    return cleaned


def salon_settings():
    """Persisted role_id -> {setting_key: int value} for the apartment."""
    out = {}
    for k, v in _dict_field("salon_settings").items():
        try:
            rid = int(k)
        except (TypeError, ValueError):
            continue
        if rid <= 0 or not isinstance(v, dict):
            continue
        settings = {}
        for sk, sv in v.items():
            try:
                key = int(sk)
                value = int(sv)
            except (TypeError, ValueError):
                continue
            settings[key] = value
        if settings:
            out[rid] = settings
    return out


def merge_salon_settings(role_id, key_values):
    """Merge {key: value} into a role's apartment settings and persist."""
    with _lock:
        data = _read()
        table = data.get("salon_settings")
        if not isinstance(table, dict):
            table = {}
        role_key = str(int(role_id))
        current = table.get(role_key)
        if not isinstance(current, dict):
            current = {}
        for key, value in (key_values or {}).items():
            current[str(int(key))] = int(value)
        table[role_key] = current
        data["salon_settings"] = table
        data["updated"] = int(__import__("time").time())
        _write(data)
        return {int(k): int(v) for k, v in current.items()}


# ---- Lottery / "Consciousness Reconstruction" state ---------------------
LOTTERY_DEFAULT_TICKETS = 10000
LOTTERY_HISTORY_LIMIT = 500


def _lottery_pool_default():
    return {
        "count": 0,
        "bonuses": {},
        "choose": 0,
        "history": [],
        "since_rare": 0,
        "since_legendary": 0,
    }


def _normalize_lottery_state(raw):
    def as_int(value, default=0):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    lot = raw if isinstance(raw, dict) else {}
    pools_out = {}
    pools = lot.get("pools")
    if isinstance(pools, dict):
        for pool_key, pool_value in pools.items():
            try:
                pool_id = int(pool_key)
            except (TypeError, ValueError):
                continue
            if pool_id <= 0 or not isinstance(pool_value, dict):
                continue
            bonuses = {}
            raw_bonuses = pool_value.get("bonuses")
            if isinstance(raw_bonuses, dict):
                for quality_key, count_value in raw_bonuses.items():
                    try:
                        quality = int(quality_key)
                        count = max(0, int(count_value))
                    except (TypeError, ValueError):
                        continue
                    if count:
                        bonuses[quality] = count
            history = []
            raw_history = pool_value.get("history")
            if isinstance(raw_history, list):
                for entry in raw_history:
                    if not isinstance(entry, dict):
                        continue
                    if entry.get("item_id") is None:
                        continue
                    history.append({
                        "id": as_int(entry.get("id"), pool_id),
                        "item_id": as_int(entry.get("item_id")),
                        "his_time": as_int(entry.get("his_time")),
                    })
            pools_out[pool_id] = {
                "count": max(0, as_int(pool_value.get("count"), 0)),
                "bonuses": bonuses,
                "choose": max(0, as_int(pool_value.get("choose"), 0)),
                "history": history[:LOTTERY_HISTORY_LIMIT],
                "since_rare": max(0, as_int(pool_value.get("since_rare"), 0)),
                "since_legendary": max(
                    0, as_int(pool_value.get("since_legendary"), 0)),
            }
    return {
        "tickets": max(0, as_int(lot.get("tickets"),
                                 LOTTERY_DEFAULT_TICKETS)),
        "selected_up": max(0, as_int(lot.get("selected_up"), 0)),
        "pools": pools_out,
    }


def lottery_state():
    """Return normalized persisted lottery state (deep copy)."""
    data = _read()
    return _normalize_lottery_state(data.get("lottery"))


def _save_lottery_state_locked(state):
    data = _read()
    data["lottery"] = state
    data["updated"] = int(__import__("time").time())
    _write(data)


def lottery_tickets():
    return lottery_state()["tickets"]


def lottery_set_tickets(value):
    """Persist a new ticket balance (clamped >= 0) and return it."""
    with _lock:
        state = _normalize_lottery_state(_read().get("lottery"))
        state["tickets"] = max(0, int(value))
        _save_lottery_state_locked(state)
        return state["tickets"]


def lottery_record_draw(lottery_id, cost, drawn, now):
    """Apply one draw batch atomically.

    ``drawn`` is a list of ``(quality, item_id)`` tuples.  Tickets are
    reduced by ``cost``; pool count, cumulative quality bonuses and history
    (newest first) are updated and persisted.  Returns ``(pool, tickets)``
    or ``None`` when there are not enough tickets.
    """
    lottery_id = int(lottery_id)
    cost = max(0, int(cost))
    with _lock:
        state = _normalize_lottery_state(_read().get("lottery"))
        if state["tickets"] < cost:
            return None
        state["tickets"] -= cost
        pool = state["pools"].setdefault(lottery_id, _lottery_pool_default())
        pool["count"] += len(drawn)
        since_rare = int(pool.get("since_rare") or 0)
        since_legendary = int(pool.get("since_legendary") or 0)
        new_history = []
        for quality, item_id in drawn:
            quality = int(quality)
            pool["bonuses"][quality] = pool["bonuses"].get(quality, 0) + 1
            new_history.append({
                "id": lottery_id,
                "item_id": int(item_id),
                "his_time": int(now),
            })
            since_rare += 1
            since_legendary += 1
            if quality >= 3:
                since_rare = 0
            if quality == 5:
                since_legendary = 0
        pool["since_rare"] = since_rare
        pool["since_legendary"] = since_legendary
        pool["history"] = (new_history + pool["history"])[:LOTTERY_HISTORY_LIMIT]
        _save_lottery_state_locked(state)
        return pool, state["tickets"]


def lottery_set_choose(lottery_id, item_id):
    """Persist the directional (RedMix) target item; 0 clears it."""
    lottery_id = int(lottery_id)
    with _lock:
        state = _normalize_lottery_state(_read().get("lottery"))
        pool = state["pools"].setdefault(lottery_id, _lottery_pool_default())
        pool["choose"] = max(0, int(item_id))
        _save_lottery_state_locked(state)
        return pool


def lottery_set_selected_up(lottery_id):
    """Persist the selected up-pool id (0 clears it) and return it."""
    with _lock:
        state = _normalize_lottery_state(_read().get("lottery"))
        state["selected_up"] = max(0, int(lottery_id))
        _save_lottery_state_locked(state)
        return state["selected_up"]


# ---- generic persisted sections used by newer lobby features ---------------
# Each feature keeps its own JSON section (settings, birthday, mail, chat,
# shop, tasks, proficiency...) under the same state file.  These helpers take a
# lock and deep-copy values so callers can freely mutate a returned structure.
import copy as _copy


def section(key, default=None):
    data = _read()
    if key in data:
        return _copy.deepcopy(data[key])
    if default is None:
        return {}
    return _copy.deepcopy(default)


def set_section(key, value):
    with _lock:
        data = _read()
        data[key] = _copy.deepcopy(value)
        data["updated"] = int(__import__("time").time())
        _write(data)
    return _copy.deepcopy(value)


def update_section(key, func, default=None):
    """Atomically read-modify-write JSON section ``key``.

    ``func`` receives the current section (or ``default``) and should mutate
    it in place or return a replacement.  Returning ``None`` keeps the mutated
    object.  The updated section is written and returned.
    """
    with _lock:
        data = _read()
        current = data.get(key)
        if current is None:
            current = _copy.deepcopy({} if default is None else default)
        result = func(current)
        if result is not None:
            current = result
        data[key] = current
        data["updated"] = int(__import__("time").time())
        _write(data)
        return _copy.deepcopy(current)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("status")
    p_name = sub.add_parser("name")
    p_name.add_argument("nickname")
    sub.add_parser("reset")
    args = ap.parse_args(argv)

    if args.cmd == "name":
        print("PLAYER NICK: %s" % set_nick(args.nickname))
    elif args.cmd == "reset":
        with _lock:
            _write({"nick": DEFAULT_NICK})
        print("PLAYER NICK: reset to %s" % DEFAULT_NICK)
    else:
        print("PLAYER NICK: %s" % nick())
        print("  state file : %s" % state_path())
        data = _read()
        prof = data.get("profile")
        if isinstance(prof, dict):
            print("  profile    : %r" % (prof,))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
