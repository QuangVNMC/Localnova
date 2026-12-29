#!/usr/bin/env python3
"""Regression test for CUSTOM PERSONALIZATION persistence (Avatar / Player Chip)."""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
tmp = tempfile.mkdtemp(prefix="custtest.")
os.environ["PLAYER_STATE"] = os.path.join(tmp, "player.json")

import dirsrv  # noqa: E402


def main():
    # HeadSculpture avatar + frame (6804 -> 6805).
    req = dirsrv.f_varint(1, 3010006) + dirsrv.f_varint(2, 3020005)
    res = dirsrv.career_set_head_icon_res_body(req)
    vals = dirsrv._parse_varints(res)
    assert vals.get(1) == 0 and vals.get(2) == 3010006 and vals.get(5) == 3020005
    print("ok: career_set_head_icon stores icon/frame")

    # Player Chip avatar/frame + badge layout (6401 -> 6402).
    medal = (dirsrv.f_varint(1, 33004035)
             + dirsrv.f_msg(2, dirsrv.varint(10) + dirsrv.varint(20))
             + dirsrv.f_varint(3, 120) + dirsrv.f_varint(4, 15)
             + dirsrv.f_varint(5, 1) + dirsrv.f_varint(6, 1))
    req = (dirsrv.f_msg(1, dirsrv.varint(31001062) + dirsrv.varint(32000003))
           + dirsrv.f_msg(2, medal))
    res = dirsrv.career_vcard_update_res_body(req)
    assert dirsrv._parse_varints(res).get(1) == 0
    assert os.environ["PLAYER_STATE"]
    import player_state
    assert player_state.profile("avatar_id") == 31001062
    assert player_state.profile("border_id") == 32000003
    assert player_state.profile("icon") == 3010006
    assert player_state.profile("icon_frame") == 3020005
    assert player_state.profile("medals") == [medal.hex()]
    print("ok: self_vcard_update stores avatar/frame/medals")

    # career_info (6801) must return persisted fields.
    res = dirsrv.career_info_res_body()
    top = dirsrv.pb_parse(res)
    career = next(v for n, wt, v in top if n == 2 and wt == 2)
    cfields = dirsrv.pb_parse(career)
    player_raw = next(v for n, wt, v in cfields if n == 1)
    pfields = {}
    for n, wt, v in dirsrv.pb_parse(player_raw):
        pfields[n] = v
    assert pfields[3] == 3010006
    assert pfields[18] == 3020005
    assert pfields[9] == 31001062
    assert pfields[11] == 32000003
    medal_msgs = [v for n, wt, v in dirsrv.pb_parse(player_raw)
                  if n == 13 and wt == 2]
    assert medal_msgs == [medal]
    print("ok: career_info returns persisted avatar/frame/card/medals")

    # Skin showcase + privacy/sex/role/module/battle-field customizations.
    sreq = dirsrv.f_msg(1, dirsrv.varint(20146201) + dirsrv.varint(20101201))
    sres = dirsrv.career_change_skin_collect_res_body(sreq)
    assert dirsrv.parse_repeated_ints(sres, 2) == [20146201, 20101201]
    assert player_state.profile("skin_list") == [20146201, 20101201]
    assert dirsrv._parse_varints(
        dirsrv.career_change_privacy_res_body(dirsrv.f_varint(1, 2))).get(2) == 2
    assert dirsrv._parse_varints(
        dirsrv.career_change_sex_res_body(dirsrv.f_varint(1, 0))).get(2) == 0
    rres = dirsrv.career_change_role_show_res_body(
        dirsrv.f_varint(1, 101) + dirsrv.f_varint(2, 20101001)
        + dirsrv.f_varint(3, 10101001) + dirsrv.f_varint(4, 1))
    assert dirsrv._parse_varints(rres).get(2) == 101
    mreq = (dirsrv.f_msg(1, dirsrv.f_varint(1, 4) + dirsrv.f_varint(2, 1))
            + dirsrv.f_msg(1, dirsrv.f_varint(1, 1) + dirsrv.f_varint(2, 3)))
    mres = dirsrv.career_set_custom_module_res_body(mreq)
    assert len(dirsrv.parse_repeated_msgs(mres, 2)) == 2
    breq = dirsrv.f_msg(1, dirsrv.f_varint(1, 4) + dirsrv.f_varint(2, 1))
    bres = dirsrv.career_set_custom_battle_field_res_body(breq)
    assert len(dirsrv.parse_repeated_msgs(bres, 2)) == 1
    print("ok: showcase/layout/privacy/sex/role settings persist")

    # Head icon unlock notification separates heads and frames.
    heads = dirsrv.parse_repeated_ints(
        dirsrv._repeated(1, dirsrv.head_icon_ids()), 1)
    frames = dirsrv.parse_repeated_ints(
        dirsrv._repeated(2, dirsrv.unlocks.HEAD_FRAMES), 2)
    assert 3020001 not in heads and 3020001 in frames
    print("ok: header icon/skin unlock notifications include all customization items")
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
