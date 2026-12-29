#!/usr/bin/env python3
"""Regression test for the 'everything owned' login syncs."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dirsrv
import unlocks_data as u


def count_fields(body, field):
    """Number of length-delimited submessages for a top-level field."""
    tag = dirsrv.varint(field << 3 | 2)
    return body.count(tag)


def main():
    assert len(u.ROLES) >= 14
    assert len(u.ROLE_SKINS) > 100
    assert len(u.ROLE_VOICES) > 7000

    roles = dirsrv.role_unlock_body()
    assert count_fields(roles, 2) == len(u.ROLES), "not all roles owned"

    skins = dirsrv.role_skin_unlock_body()
    assert count_fields(skins, 2) == len(u.ROLE_SKINS), "skins missing"

    bag = dirsrv.bag_unlock_body()
    items = [v for n, wt, v in dirsrv.pb_parse(bag) if n == 1 and wt == 2]
    assert len(items) == len(u.INVENTORY_ITEMS), "inventory items missing"
    assert all(dirsrv._parse_varints(it).get(4) == 10000 for it in items), \
        "inventory item count is not 10000"
    assert count_fields(bag, 2) == len(u.WEAPONS), "weapon skins missing"
    assert count_fields(bag, 3) == len(u.DECALS)
    assert count_fields(bag, 4) == len(u.FLUTTERINGS)
    assert count_fields(bag, 5) == len(u.EMOTIONS)
    assert count_fields(bag, 6) == len(u.WEAPON_FX)
    assert count_fields(bag, 7) == len(u.BIGHEADS)

    oath = dirsrv.salon_roles_ntf_body()
    roles = [v for n, wt, v in dirsrv.pb_parse(oath) if n == 1 and wt == 2]
    assert len(roles) == 1, "salon_role missing"
    assert dirsrv._parse_varints(roles[0]).get(1) == 146, \
        "default dorm role is not Celestia (146)"
    assert dirsrv._parse_varints(roles[0]).get(3) == 10, \
        "oath level is not 10"
    task = dirsrv.battlepass_task_progress_ntf_body()
    tasks = [v for n, wt, v in dirsrv.pb_parse(task) if n == 2 and wt == 2]
    assert len(tasks) == len(u.OATH_TASKS), "not all oath missions completed"
    assert all(dirsrv._parse_varints(t).get(3) == 5 for t in tasks), \
        "an oath mission is not marked prize-taken"

    prepare = dirsrv.role_prepare_sync_body()
    roles = [v for n, wt, v in dirsrv.pb_parse(prepare) if n == 1 and wt == 2]
    assert len(roles) == len(u.ROLE_LOADOUTS), "loadouts missing"
    assert any(n == 4 and wt == 2
               for n, wt, _ in dirsrv.pb_parse(roles[0])), \
        "character-voice communications missing"
    assert count_fields(dirsrv.career_info_res_body(), 15) == 1, \
        "career role_module missing"
    assert dirsrv.SHOW_ROLE_ID == 146, "default SHOW_ROLE_ID is not 146"
    assert b"\x10\x92\x01" in dirsrv.salon_playerinfo_body(), \
        "apartment show_role_id (Celestia=146) missing"

    voices = b"".join(dirsrv.voice_unlock_bodies())
    assert dirsrv.varint(1 << 3) in voices
    assert count_fields(dirsrv.chat_bubble_body(), 1) == len(u.CHAT_BUBBLES)
    vcard = [v for n, wt, v in dirsrv.pb_parse(dirsrv.vcard_resource_body())
             if n == 1 and wt == 2]
    assert len(vcard) == len(u.VCARD_RESOURCES), "card chip parts missing"
    season = dirsrv.battlepass_season_ntf_body()
    assert dirsrv._parse_varints(season).get(1) == dirsrv.SEASON_ID
    bp = dirsrv._parse_varints(dirsrv.battlepass_info_ntf_body())
    assert bp.get(1) == 1 and bp.get(5) == 1, "premium battle pass locked"
    assert dirsrv._parse_varints(dirsrv.battlepass_vip_body()).get(2) == 1
    assert dirsrv.SEASON_LEVEL == max(u.SEASON_EXPLORE)
    assert u.SEASON_EXPLORE[dirsrv.SEASON_LEVEL] == 10900

    for mid, body in dirsrv.unlock_syncs():
        assert len(body) + 12 <= 0xFFFF, "message %d too large" % mid
    print("ok: all roles, skins, weapons and collectibles owned")
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
