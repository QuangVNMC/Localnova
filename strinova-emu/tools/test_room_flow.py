#!/usr/bin/env python3
"""Regression test: custom room / training creation must push room state."""
import os
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dirsrv  # noqa: E402
import tutorial_state as tut  # noqa: E402


def frame(msg_id, seq, body=b""):
    total = 12 + len(body)
    return (total.to_bytes(2, "little") + seq.to_bytes(2, "big")
            + msg_id.to_bytes(4, "little")
            + (0).to_bytes(4, "little") + body)


def read_until(sock, wanted, timeout=6.0):
    seen, deadline = [], time.time() + timeout
    while time.time() < deadline:
        sock.settimeout(max(0.05, deadline - time.time()))
        try:
            data = sock.recv(65536)
        except socket.timeout:
            continue
        if not data:
            return None, seen
        i = 0
        while i + 12 <= len(data):
            total = int.from_bytes(data[i:i + 2], "little")
            if total < 12 or i + total > len(data):
                break
            mid = int.from_bytes(data[i + 4:i + 8], "little")
            seen.append((mid, data[i + 12:i + total]))
            i += total
        if any(mid == wanted for mid, _ in seen):
            return True, seen
    return None, seen


def submsgs(body, field):
    return [v for n, wt, v in dirsrv.pb_parse(body)
            if n == field and wt == 2]


def main():
    tmp = tempfile.mkdtemp(prefix="roomtest.")
    os.environ["PLAYER_STATE"] = os.path.join(tmp, "player.json")
    os.environ["TUTORIAL_STATE"] = os.path.join(tmp, "tutorial.json")
    tut.mark_completed("test")
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    log = os.path.join(tmp, "dirsrv.log")
    env = dict(os.environ)
    env["DIRSRV_FAKE_QUEUE_SECONDS"] = "1"
    env["DIRSRV_FAKE_QUEUE_ENTER_DELAY"] = "0.1"
    proc = subprocess.Popen(
        [sys.executable, os.path.join(HERE, "dirsrv.py"), str(port), log,
         "11002"], env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            try:
                sock = socket.create_connection(("127.0.0.1", port), timeout=0.5)
                break
            except OSError:
                time.sleep(0.05)
        else:
            raise SystemExit("dirsrv did not start")

        # mode=ROOM(3), version, rule
        req = (dirsrv.f_varint(1, 3)
               + dirsrv.f_str(3, "0.1.2.50")
               + dirsrv.f_msg(5, b""))
        sock.sendall(frame(4001, 1, req))
        got, seen = read_until(sock, 4017)
        ids = [mid for mid, _ in seen]
        assert got, "no team_info_ntf: %r" % ids
        assert 4002 in ids and 4051 in ids, \
            "missing create_res/map_sync_ntf: %r" % ids
        info = next(body for mid, body in seen if mid == 4017)
        fields = dirsrv._parse_varints(info)
        assert fields.get(1) > 0, "team_id must be positive"
        assert fields.get(2) == dirsrv.ACCOUNT_ID, "leader is not self"
        assert fields.get(3) == 3, "mode must be ROOM"
        assert any(n == 4 and wt == 2 for n, wt, _ in dirsrv.pb_parse(info)), \
            "no members in team_info_ntf"
        print("ok: 4001 -> 4002/4051/4017 room created")

        sock.sendall(frame(4043, 2, dirsrv.f_varint(1, 4)))
        got, seen = read_until(sock, 4045)
        ids = [mid for mid, _ in seen]
        assert got, "no team_enter_practice_ntf: %r" % ids
        assert 4044 in ids, "no practice res: %r" % ids
        print("ok: 4043 -> 4044/4045 training entered")

        # ---------- play menu combined room -> fake queue -> offline match ----------
        # team_create_req with comb_mode: Rank(103) bit 56+ | mode 5 (Bomb).
        comb = (103 << 56) | (1 << 4)
        sock.sendall(frame(4001, 3, dirsrv.f_varint(7, comb)))
        got, seen = read_until(sock, 4017)
        create_body = next(b for m, b in seen if m == 4002)
        cf = dirsrv._parse_varints(create_body)
        assert cf.get(1) == 0 and cf.get(2) == 5 and cf.get(3) == 201, cf
        info = next(b for m, b in seen if m == 4017)
        assert dirsrv._parse_varints(info).get(3) == 5
        print("ok: combined room decoded to mode=5 map=201")

        # Leader Ready Up -> 4092 -> team_call_ready_ntf + self ready ntf.
        sock.sendall(frame(4092, 4))
        got, seen = read_until(sock, 4021)
        ids = [m for m, _ in seen]
        assert 4093 in ids and 4021 in ids, ids
        ready = dirsrv._parse_varints(submsgs(
            next(b for m, b in seen if m == 4021), 1)[0])
        assert ready.get(1) == dirsrv.ACCOUNT_ID and ready.get(2) == 1, ready
        print("ok: 4092 call-ready marks self READY")

        # Start matchmaking -> 3002 res + 3007 join ntf -> 3005 match found.
        sock.sendall(frame(3001, 5, dirsrv.f_str(1, "0.1.1.11")))
        got, seen = read_until(sock, 3005, timeout=5.0)
        ids = [m for m, _ in seen]
        assert got and 3002 in ids and 3007 in ids, ids
        join_ntf = dirsrv._parse_varints(
            next(b for m, b in seen if m == 3007))
        assert join_ntf.get(1) == 0 and join_ntf.get(2) > 0, join_ntf
        assert join_ntf.get(3) == 1, join_ntf
        mc_body = next(b for m, b in seen if m == 3005)
        mc = dirsrv._parse_varints(mc_body)
        assert mc.get(1) == 0 and mc.get(2) == 5 and mc.get(3) == 201, mc
        assert mc.get(4) == 10, mc
        players = [dirsrv._parse_varints(x) for x in submsgs(mc_body, 7)]
        assert len(players) == 10, len(players)
        assert players[0].get(2) == dirsrv.ACCOUNT_ID
        assert players[0].get(1) == 1 and players[0].get(3) == 0, players[0]
        assert sum(1 for x in players if x.get(3) == 1) == 9
        assert any(x.get(1) == 2 for x in players)
        print("ok: fake queue -> 3005 match_complete with 10 players")

        # Confirm match -> 3011/3012 -> 3006 enter_battle_ntf ip=offline.
        sock.sendall(frame(3010, 6))
        got, seen = read_until(sock, 3006, timeout=4.0)
        ids = [m for m, _ in seen]
        assert got and 3011 in ids and 3012 in ids, ids
        assert dirsrv._parse_varints(
            next(b for m, b in seen if m == 3012)).get(1) == \
            dirsrv.ACCOUNT_ID
        enter_body = next(b for m, b in seen if m == 3006)
        assert dirsrv._parse_varints(enter_body).get(1) == 0
        assert dirsrv.pb_str(enter_body, 2) == "offline"
        assert dirsrv._parse_varints(enter_body).get(8) == 201
        print("ok: ready confirm -> 3006 enter_battle_ntf offline map=201")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
