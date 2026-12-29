#!/usr/bin/env python3
"""Generate tools/unlocks_data.py from the decompiled game CSVs.

The local dir server runs on the device, where the game data files are not
available as plain JSON.  This script turns the relevant tables into a small
Python module that dirsrv.py imports to build the "everything owned" sync
notifications.

Usage:  python3 tools/gen_unlocks.py
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CSV = os.path.join(ROOT, "re", "ue", "json", "PaperMan", "CSV")


def load(name):
    for base in (CSV, os.path.dirname(CSV)):
        path = os.path.join(base, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)["rows"]
    raise FileNotFoundError(name)


def ids(name, field="Id", available_only=False):
    out = []
    for row in load(name):
        if available_only and not row.get("Available"):
            continue
        value = row.get(field)
        if value is not None:
            out.append(int(value))
    return sorted(set(out))


def children(rows, id_field, parent_field, available_only=False):
    """Return [(id, [advanced ids])] for rows that are not upgrades."""
    by_parent = {}
    base = []
    for row in rows:
        if available_only and not row.get("Available"):
            continue
        item_id = int(row[id_field])
        parent = int(row.get(parent_field) or 0)
        (by_parent.setdefault(parent, [])).append(item_id)
        if not parent:
            base.append(item_id)
    return [(item_id, sorted(by_parent.get(item_id, []))) for item_id in sorted(base)]


def main():
    role_rows = load("RoleProfile.json")
    roles = sorted({int(r["RoleId"]) for r in role_rows})

    skin_rows = [r for r in load("RoleSkin.json") if r.get("Available", True)]
    skins = children(skin_rows, "RoleSkinId", "BasicSkinId")
    # Default skin for each role = lowest numbered base skin.
    default_skin = {}
    for skin_id, adv in skins:
        row = next(r for r in skin_rows if int(r["RoleSkinId"]) == skin_id)
        rid = int(row["RoleId"])
        if rid not in default_skin or skin_id < default_skin[rid]:
            default_skin[rid] = skin_id
    roles = [(rid, default_skin[rid]) for rid in roles if rid in default_skin]

    weapon_rows = [r for r in load("Weapon.json") if r.get("Available")]
    weapons = children(weapon_rows, "Id", "BasicSkinId", available_only=True)

    # Default loadouts (primary, secondary, fist/melee, grenade 1/2) used by
    # role_prepare_sync_ntf.  CyRoleTableRow lives in the AirdropJiaRen
    # character BP JSON rather than a CSV.  DefaultWeapon3 (the fist slot,
    # EWeaponSlotTypes::WeaponSlot_Fist = 3) must be included: the client
    # stores `weapons` as a dense Lua array and uses the array index as the
    # slot type (Primary=1, Secondary=2, Fist=3, Grenade_1=4, Grenade_2=5).
    role_rows_full = load("Characters/AirdropJiaRen/BP_Character_AirdropJiaRen.json")
    loadouts = []
    for row in role_rows_full:
        if not row.get("Available") or not row.get("RoleId"):
            continue
        loadouts.append((int(row["RoleId"]),
                         [int(row[k]) for k in ("DefaultWeapon1",
                                                "DefaultWeapon2",
                                                "DefaultWeapon3",
                                                "DefaultWeapon4",
                                                "DefaultWeapon5")
                          if row.get(k)]))
    loadouts.sort()

    # Apartment "worn skin" per role: KaNavigationProxy:GetIsFirstEnterRoom
    # checks salon settings with key = roleRow.ApartmentRoleSkin.
    role_apartment_skins = {}
    for row in role_rows_full:
        rid = int(row.get("RoleId") or 0)
        skin = int(row.get("ApartmentRoleSkin") or 0)
        if row.get("Available") and rid and skin:
            role_apartment_skins[rid] = skin

    # Quick-chat wheel defaults per mode (QuickVoiceModelControl.Equiplist,
    # first Defultequipnum entries) and default roulette items.
    quick_voice_modes = {}
    for row in load("QuickVoiceModelControl.json"):
        mode = int(row["Id"])
        voice_ids = [int(v) for v in (row.get("Equiplist") or [])]
        count = int(row.get("Defultequipnum") or 0)
        quick_voice_modes[mode] = (voice_ids[:count] if count > 0
                                   else voice_ids)
    default_decals = sorted({int(r["Id"]) for r in load("Decal.json")
                             if r.get("DefaultEquip")})
    default_emotes = sorted({int(r["Id"]) for r in load("Emote.json")
                             if r.get("DefaultEquip")})

    # Default in-game communication voices per role (VoiceType==1,
    # DefaultGet, available). Used for role_prepare_sync_ntf.communications so
    # the character-voice loadout is populated.
    comm_voices = {}
    for row in load("RoleVoice.json"):
        if (int(row.get("VoiceType") or -1) != 1
                or not row.get("DefaultGet")
                or int(row.get("AvailableState") or 0) not in (1, 2)):
            continue
        rid = int(row["RoleId"])
        comm_voices.setdefault(rid, []).append(
            (int(row.get("RoleVoiceIndex") or 0), int(row["RoleVoiceId"])))
    comm_voices = {
        rid: [vid for _, vid in sorted(entries)]
        for rid, entries in sorted(comm_voices.items())
    }

    # Battle-pass season progression: cumulative explore needed per level.
    prize_rows = sorted(
        (int(r["Id"]), int(r.get("Explore") or 0))
        for r in load("BattlePassPrize.json")
        if int(r.get("Season") or 0) == 2)
    season_explore = {}
    total = 0
    for level, explore in prize_rows:
        total += explore
        season_explore[level] = total
    season_rewards = [level for level, _ in prize_rows]

    # Business-card "chip" resources (avatar/frame parts) from IdCard.json.
    vcard_resources = sorted({
        int(r["Id"]) for r in load("IdCard.json")
        if r.get("Available", False)
    } | {
        int(r["Id"]) for r in load("Badge.json")
        if int(r.get("AvailableState") or 0) > 0
    })

    # Inventory items from Item.json.  ItemType there is a shop category, so
    # map the item id through ItemIdInterval.json to the wire EItemType.
    intervals = [(int(r["IdLower"]), int(r["IdUpper"]), int(r["ItemType"]))
                 for r in load("ItemIdInterval.json")]
    inventory = []
    for row in load("Item.json"):
        iid = int(row["Id"])
        for lo, hi, itype in intervals:
            if lo <= iid <= hi:
                inventory.append((itype, iid))
                break
    inventory.sort()
    item_types = {}
    for row in load("Item.json"):
        iid = int(row["Id"])
        for lo, hi, itype in intervals:
            if lo <= iid <= hi:
                item_types[iid] = itype
                break

    # Optional/self-select gift boxes (ItemIdInterval type 202).
    optional_gifts = {}
    for row in load("OptionalGift.json"):
        gid = int(row["Id"])
        if gid not in item_types:
            for lo, hi, itype in intervals:
                if lo <= gid <= hi:
                    item_types[gid] = itype
                    break
        params = []
        for entry in row.get("Parameter") or []:
            try:
                params.append((int(entry.get("ItemId") or 0),
                               int(entry.get("ItemAmount") or 0)))
            except (TypeError, ValueError):
                continue
        optional_gifts[gid] = {
            "choose": int(row.get("ChooseLimit") or 0),
            "open": int(row.get("OpenLimit") or 0),
            "items": params,
        }

    # Battle-pass level reward tracks (7403/7404 and 7421/7422).
    bp_prizes = {}
    for row in load("BattlePassPrize.json"):
        season = int(row.get("Season") or 0)
        level = int(row.get("Id") or 0)
        p1 = [(int(x.get("ItemId") or 0), int(x.get("ItemAmount") or 0))
              for x in (row.get("Prize1") or [])]
        p2 = [(int(x.get("ItemId") or 0), int(x.get("ItemAmount") or 0))
              for x in (row.get("Prize2") or [])]
        if season and level:
            bp_prizes.setdefault(season, {})[level] = {
                "p1": p1, "p2": p2,
            }

    # Account level thresholds: cumulative sum of PlayerLevel.Exp.
    player_levels = []
    running = 0
    for row in sorted(load("PlayerLevel.json"), key=lambda r: int(r["Lv"])):
        running += int(row.get("Exp") or 0)
        player_levels.append((int(row["Lv"]), running))

    # Room / matchmaking mode tables for map_sync_ntf (4051).
    play_modes = []
    for row in load("PlayModeControl.json"):
        pm = int(row.get("PlayMode") or 0)
        if pm <= 0:
            continue
        play_modes.append({
            "play_mode": pm,
            "match_open": bool(row.get("MatchOpen")),
            "rank_open": bool(row.get("RankOpen")),
            "contest_open": bool(row.get("ContestOpen")),
            "time_limit": bool(row.get("TimeLimit")),
            "match_sort": int(row.get("MatchSort") or 0),
            "contest_sort": int(row.get("ContestSort") or 0),
        })
    play_modes.sort(key=lambda x: x["play_mode"])
    room_modes = []
    for row in load("RoomModeControl.json"):
        mode = int(row.get("Mode") or 0)
        mtype = int(row.get("ModeType") or 0)
        if mode <= 0 or mtype not in (101, 102, 103):
            continue
        room_modes.append({
            "game_mode": mode,
            "level": int(row.get("Level") or 1),
            "mode_type": mtype,
            "play_mode": int(row.get("PlayMode") or 0),
            "team_capacity": int(row.get("TeamCapacity") or 0),
            "difficulty": int(row.get("Difficulty") or 0),
            "new_map": int(row.get("NewMap") or 0),
            "sort": int(row.get("Sort") or 0),
            "number_people": str(row.get("NumberPeople") or ""),
        })
    room_modes.sort(key=lambda x: x["game_mode"])
    room_mode_sets = []
    for row in load("Mobile/RoomModeSet.json"):
        room_mode_sets.append({
            "mode_type": int(row.get("ModeType") or 0),
            "open_level": int(row.get("OpenLevel") or 0),
            "options": int(row.get("Options") or 0),
        })
    room_mode_sets.sort(key=lambda x: x["mode_type"])
    map_cfg = []
    for row in load("MapCfg.json"):
        mid = int(row.get("Id") or 0)
        if mid <= 0:
            continue
        map_cfg.append({
            "id": mid,
            "type": int(row.get("Type") or 0),
            "order": int(row.get("Order") or 999),
        })
    map_cfg.sort(key=lambda x: x["id"])
    map_ids = sorted({m["id"] for m in map_cfg})

    # Oath (apartment promise) missions: id -> (role_id, level, target)
    oath_tasks = {}
    for row in load("RoleFavorabilityMission.json"):
        try:
            target = int(row["TaskConditions"][0]["MainCondition"]["Num"])
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        oath_tasks[int(row["Id"])] = (int(row["RoleId"]),
                                      int(row["RoleLevel"]), target)

    # Lottery / "Consciousness Reconstruction" configuration.
    # Client Lottery.json contains the UI pages/display blueprints and local
    # start/finish dates (stale for an offline build); the server sends
    # lottery_config_ntf to make rows active and lottery_info_ntf for counts.
    # Only the two newest rows (one per type: Newbie=4, RedMix=3) are active,
    # matching the live rotation at the time of this game build.
    lottery_client_cfg = {}
    for row in load("Lottery.json"):
        lid = int(row["Id"])
        start_field = row.get("Start") or {}
        if isinstance(start_field, dict):
            start_field = start_field.get("Start") or ""
        lottery_client_cfg[lid] = {
            "type": int(row.get("Type") or 0),
            "item_id": int(row.get("ItemId") or 0),
            "normal_drop": int(row.get("NormalDrop") or 0),
            "start": str(start_field),
        }
    latest_by_type = {}
    for lid, cfg in lottery_client_cfg.items():
        t = cfg["type"]
        if (t not in latest_by_type
                or cfg["start"] >= lottery_client_cfg[latest_by_type[t]]["start"]):
            latest_by_type[t] = lid
    lottery_active_ids = sorted(latest_by_type.values())
    lottery_drops = {}
    for row in load("LotteryDrop.json"):
        gid = int(row["GroupId"])
        quality = int(row.get("Quality") or 0)
        for item in row.get("Items") or []:
            lottery_drops.setdefault(gid, {}).setdefault(quality, []).append(
                (int(item["ItemId"]), int(item.get("ItemAmount") or 1)))

    head_rows = load("Mobile/HeadSculpture.json")
    heads = sorted({int(r["ItemId"]) for r in head_rows
                    if "Head" in str(r.get("Type"))})
    frames = sorted({int(r["ItemId"]) for r in head_rows
                     if "Frame" in str(r.get("Type"))})

    # ---- task tables used by Events / Season / Badge ---------------------
    def _prize_list(row):
        out = []
        for p in row.get("Prize") or []:
            try:
                iid = int(p.get("ItemId") or 0)
                cnt = int(p.get("ItemAmount") or 0)
            except (TypeError, ValueError):
                continue
            if iid > 0 and cnt > 0:
                out.append((iid, cnt))
        return out

    def _task_target(row):
        try:
            return max(1, int(row["TaskConditions"][0]["MainCondition"]["Num"]))
        except (KeyError, IndexError, TypeError, ValueError):
            return 1

    main_tasks = []
    for row in load("Mobile/NoviceMainTask.json"):
        main_tasks.append({
            "id": int(row["Id"]),
            "next": int(row.get("NextId") or 0),
            "target": _task_target(row),
            "prize": _prize_list(row),
        })
    main_tasks.sort(key=lambda x: x["id"])

    seven_tasks = []
    for row in load("Mobile/NoviceSevenDayTask.json"):
        seven_tasks.append({
            "id": int(row["Id"]),
            "day": int(row.get("Day") or 1),
            "sort": int(row.get("SortId") or 0),
            "target": _task_target(row),
            "prize": _prize_list(row),
        })
    seven_tasks.sort(key=lambda x: (x["day"], -x["sort"], x["id"]))

    seven_stages = []
    for row in load("Mobile/NoviceSevenDayStage.json"):
        seven_stages.append({
            "id": int(row["Id"]),
            "number": int(row.get("Number") or 0),
            "prize": _prize_list(row),
        })
    seven_stages.sort(key=lambda x: x["id"])

    role_prof_tasks = []
    for row in load("Mobile/RoleProficiencyTask.json"):
        role_prof_tasks.append({
            "id": int(row["Id"]),
            "role": int(row["RoleId"]),
            "kind": int(row.get("ProficiencyTask") or 1),
            "target": _task_target(row),
            "prize": _prize_list(row),
        })
    role_prof_tasks.sort(key=lambda x: x["id"])

    role_prof_levels = []
    for row in load("Mobile/RoleProficiencyLevel.json"):
        role_prof_levels.append((int(row["Level"]), int(row.get("Exp") or 0)))
    role_prof_levels.sort()

    def _bp_tasks(name):
        out = []
        for row in load(name):
            tid = int(row.get("Id") or 0)
            if tid <= 0:
                continue
            out.append({
                "id": tid,
                "week": int(row.get("Week") or 0),
                "target": _task_target(row),
                "prize": _prize_list(row),
            })
        out.sort(key=lambda x: x["id"])
        return out

    bp_day_tasks = _bp_tasks("BattlePassDayTask.json")
    bp_week_tasks = _bp_tasks("BattlePassWeekTask.json")
    bp_loop_tasks = _bp_tasks("BattlePassLoopTask.json")

    role_names = {}
    for row in role_rows:
        rid = int(row["RoleId"])
        role_names[rid] = str(row.get("NameCn") or ("Agent %d" % rid))

    data = {
        "ROLE_NAMES": role_names,
        "MAIN_TASKS": main_tasks,
        "SEVEN_DAY_TASKS": seven_tasks,
        "SEVEN_DAY_STAGES": seven_stages,
        "ROLE_PROF_TASKS": role_prof_tasks,
        "ROLE_PROF_LEVELS": role_prof_levels,
        "BP_DAY_TASKS": bp_day_tasks,
        "BP_WEEK_TASKS": bp_week_tasks,
        "BP_LOOP_TASKS": bp_loop_tasks,
        "LOTTERY_CLIENT_CFG": lottery_client_cfg,
        "LOTTERY_ACTIVE_IDS": lottery_active_ids,
        "LOTTERY_DROPS": lottery_drops,
        "ROLES": roles,
        "ROLE_LOADOUTS": loadouts,
        "ROLE_SKINS": skins,
        "ROLE_VOICES": ids("RoleVoice.json", "RoleVoiceId"),
        "OATH_TASKS": oath_tasks,
        "INVENTORY_ITEMS": inventory,
        "ITEM_TYPES": item_types,
        "OPTIONAL_GIFTS": optional_gifts,
        "BATTLEPASS_PRIZES": bp_prizes,
        "PLAYER_LEVELS": player_levels,
        "PLAY_MODES": play_modes,
        "ROOM_MODES": room_modes,
        "ROOM_MODE_SETS": room_mode_sets,
        "MAP_IDS": map_ids,
        "MAP_CFG": map_cfg,
        "COMM_VOICES": comm_voices,
        "ROLE_APARTMENT_SKINS": role_apartment_skins,
        "QUICK_VOICE_MODES": quick_voice_modes,
        "DEFAULT_DECALS": default_decals,
        "DEFAULT_EMOTES": default_emotes,
        "VCARD_RESOURCES": vcard_resources,
        "SEASON_EXPLORE": season_explore,
        "SEASON_REWARDS": season_rewards,
        "WEAPONS": weapons,
        "DECALS": ids("Decal.json"),
        "FLUTTERINGS": ids("FxFlying.json"),
        "EMOTIONS": ids("Emote.json"),
        "WEAPON_FX": ids("FxWeapon.json"),
        "BIGHEADS": [i for i in ids("RoleMascotHeads.json") if i],
        "CHAT_BUBBLES": ids("ChatBubbles.json"),
        "HEAD_ICONS": heads,
        "HEAD_FRAMES": frames,
    }

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "unlocks_data.py")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write('"""Generated by gen_unlocks.py -- do not edit by hand."""\n\n')
        for key, value in data.items():
            fh.write("%s = %r\n" % (key, value))
    print("wrote %s" % out)
    for key, value in data.items():
        print("  %-14s %d" % (key, len(value)))


if __name__ == "__main__":
    main()
