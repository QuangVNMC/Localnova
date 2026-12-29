#!/usr/bin/env python3
"""Regression test: quick chat, spray/emote roulette, decals and salon settings."""
import os
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
tmp = tempfile.mkdtemp(prefix="prepstate.")
os.environ["PLAYER_STATE"] = os.path.join(tmp, "player.json")
os.environ["TUTORIAL_STATE"] = os.path.join(tmp, "tutorial.json")

import dirsrv  # noqa: E402
import player_state  # noqa: E402
import unlocks_data as u  # noqa: E402


def frame(msg_id, seq, body=b""):
    total = 12 + len(body)
    return (total.to_bytes(2, "little") + seq.to_bytes(2, "big")
            + msg_id.to_bytes(4, "little")
            + (0).to_bytes(4, "little") + body)


class Client:
    def __init__(self, sock):
        self.sock = sock
        self.buf = b""
        self.frames = []

    def send(self, msg_id, seq, body=b""):
        self.sock.sendall(frame(msg_id, seq, body))

    def _pump(self, deadline):
        self.sock.settimeout(max(0.05, deadline - time.time()))
        try:
            data = self.sock.recv(65536)
        except socket.timeout:
            return True
        if not data:
            return False
        self.buf += data
        while len(self.buf) >= 2:
            total = int.from_bytes(self.buf[:2], "little")
            if total < 12 or len(self.buf) < total:
                break
            mid = int.from_bytes(self.buf[4:8], "little")
            self.frames.append((mid, self.buf[12:total]))
            self.buf = self.buf[total:]
        return True

    def until(self, mid, timeout=6.0):
        deadline = time.time() + timeout
        while True:
            for i, (m, b) in enumerate(self.frames):
                if m == mid:
                    self.frames = self.frames[i + 1:]
                    return b
            if time.time() >= deadline:
                raise AssertionError("timeout waiting %d; got %r" %
                                     (mid, [m for m, _ in self.frames]))
            if not self._pump(deadline):
                raise AssertionError("closed waiting %d" % mid)


def submsgs(body, field):
    return [v for n, wt, v in dirsrv.pb_parse(body)
            if n == field and wt == 2]


def parse_role_prepare(roles_msg, rid):
    for raw in submsgs(roles_msg, 1):
        if dirsrv._parse_varints(raw).get(1) == rid:
            return raw
    raise AssertionError("role %d missing from role_prepare" % rid)


def main():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    log = os.path.join(tmp, "dirsrv.log")
    proc = subprocess.Popen(
        [sys.executable, os.path.join(HERE, "dirsrv.py"), str(port), log,
         "11002"], env=dict(os.environ),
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
        cli = Client(sock)

        # Fresh login: 6101 must carry all role_prepare_data sections.
        cli.send(2051, 0)
        cli.until(2052)
        prepare = cli.until(6101)
        role146 = parse_role_prepare(prepare, 146)
        assert len(submsgs(role146, 2)) == 5, "weapon slots"
        assert len(submsgs(role146, 3)) == 3, "decal slots"
        assert len(submsgs(role146, 4)) == 6, "communication slots"
        pers = submsgs(role146, 5)
        assert len(pers) == 8, "personality slots: %d" % len(pers)
        mb = submsgs(role146, 7)
        mb_modes = [dirsrv._parse_varints(m).get(1) for m in mb]
        assert mb_modes == [1, 2, 3, 4], mb_modes
        mode1 = dirsrv.parse_repeated_ints(mb[0], 2)
        assert len(mode1) == 12 and mode1[0] == 80000018, mode1[:3]
        print("ok: 6101 carries weapons/decals/communications/personalities/quickchat")

        # Fresh account has no salon settings yet -> one-time sequences can play.
        fresh8002 = dirsrv.salon_roles_ntf_body(146)
        role_top = submsgs(fresh8002, 1)[0]
        assert len([1 for n, wt, v in dirsrv.pb_parse(role_top)
                    if n == 8 and wt == 2]) == 0
        print("ok: fresh 8002 has no first-enter/oath settings (plays once)")

        # 8003 persists salon settings; next 8002 returns them.
        req = dirsrv.f_varint(1, 146)
        for key, value in ((20146201, 999), (1, 10), (5, 10)):
            req += dirsrv.f_msg(2, dirsrv.f_varint(1, key)
                                + dirsrv.f_varint(2, value))
        req += dirsrv.f_varint(3, 1)
        cli.send(8003, 1, req)
        got = cli.until(8004)
        assert dirsrv._parse_varints(got).get(1) == 0
        assert player_state.salon_settings()[146][20146201] == 999
        role_top = submsgs(dirsrv.salon_roles_ntf_body(146), 1)[0]
        saved = {}
        for n, wt, v in dirsrv.pb_parse(role_top):
            if n == 8 and wt == 2:
                sf = dirsrv._parse_varints(v)
                saved[sf.get(1)] = sf.get(2)
        assert saved == {1: 10, 5: 10, 20146201: 999}, saved
        print("ok: 8003 saves salon first-enter/oath settings and 8002 replays them")

        # Quick chat (2107 -> 2108) persists mode list.
        qc_ids = [80000015, 80000018, 80000020]
        cli.send(2107, 2, dirsrv.f_varint(1, 146)
                 + dirsrv.f_varint(2, 1)
                 + dirsrv.f_msg(3, b"".join(dirsrv.varint(v) for v in qc_ids)))
        got = cli.until(2108)
        f = dirsrv._parse_varints(got)
        assert f.get(1) == 0 and f.get(2) == 146 and f.get(3) == 1, f
        assert dirsrv.parse_repeated_ints(got, 4) == qc_ids
        print("ok: 2107 -> 2108 quick chat list saved")

        # Spray/emote roulette: 2103 set, 2105 swap, 2152 bulk clear/set.
        cli.send(2103, 3, dirsrv.f_varint(1, 146)
                 + dirsrv.f_varint(2, 1) + dirsrv.f_varint(4, 60000100))
        got = cli.until(2104)
        f = dirsrv._parse_varints(got)
        assert f.get(1) == 0 and f.get(2) == 146 and f.get(4) == 1 \
            and f.get(5) == 60000100, f
        assert len(submsgs(got, 3)) == 8
        cli.send(2103, 4, dirsrv.f_varint(1, 146)
                 + dirsrv.f_varint(2, 2) + dirsrv.f_varint(4, 30002039))
        got = cli.until(2104)
        f = dirsrv._parse_varints(got)
        assert f.get(4) == 2 and f.get(5) == 30002039
        slots = player_state.role_personalities()[146]
        assert slots[0]["id"] == 60000100 and slots[1]["id"] == 30002039
        assert slots[0]["type"] == 1 and slots[1]["type"] == 3
        print("ok: 2103 saves emote + spray into roulette slots")

        cli.send(2105, 5, dirsrv.f_varint(1, 146)
                 + dirsrv.f_varint(2, 1) + dirsrv.f_varint(3, 2))
        got = cli.until(2106)
        f = dirsrv._parse_varints(got)
        assert (f.get(1), f.get(2), f.get(3), f.get(4)) == (0, 146, 1, 2)
        slots = player_state.role_personalities()[146]
        assert slots[0]["id"] == 30002039 and slots[1]["id"] == 60000100
        print("ok: 2105 swaps roulette slots and persists")

        cli.send(2152, 6, dirsrv.f_varint(1, 146)
                 + dirsrv.f_msg(2, dirsrv.f_varint(1, 1) + dirsrv.f_varint(2, 60000002))
                 + dirsrv.f_msg(2, dirsrv.f_varint(1, 8) + dirsrv.f_varint(2, 30000002)))
        got = cli.until(2153)
        f = dirsrv._parse_varints(got)
        assert f.get(1) == 0 and f.get(2) == 146, f
        mbp = submsgs(got, 3)
        assert len(mbp) == 8
        pf = [dirsrv._parse_varints(x) for x in mbp]
        assert pf[0].get(2) == 60000002 and pf[7].get(2) == 30000002, pf
        assert player_state.role_personalities()[146][0]["id"] == 60000002
        assert player_state.role_personalities()[146][7]["id"] == 30000002
        print("ok: 2152 bulk personality update persists")

        # Decal slots (6105 -> 6106) and copy-all (6140/6142/2150).
        cli.send(6105, 7, dirsrv.f_varint(1, 2) + dirsrv.f_varint(2, 30002039)
                 + dirsrv.f_varint(3, 146) + dirsrv.f_varint(4, 30002039))
        got = cli.until(6106)
        f = dirsrv._parse_varints(got)
        assert (f.get(1), f.get(2), f.get(3), f.get(4), f.get(5)) == \
            (0, 2, 30002039, 146, 30002039), f
        assert player_state.role_decals()[146][2]["id"] == 30002039
        cli.send(6140, 8, dirsrv.f_varint(1, 146))
        got = cli.until(6141)
        assert dirsrv._parse_varints(got).get(2) == 146
        assert player_state.role_personalities()[101][0]["id"] == 60000002
        cli.send(6142, 9, dirsrv.f_varint(1, 146))
        got = cli.until(6143)
        assert dirsrv._parse_varints(got).get(2) == 146
        assert player_state.role_decals()[101][2]["id"] == 30002039
        cli.send(2150, 10, dirsrv.f_varint(1, 146) + dirsrv.f_varint(2, 1))
        got = cli.until(2151)
        f = dirsrv._parse_varints(got)
        assert f.get(1) == 0 and f.get(2) == 146 and f.get(3) == 1
        assert player_state.role_mb_communications()[101][1] == qc_ids
        print("ok: decal + copy-all handlers persist")

        # 2101 voice communication update.
        cli.send(2101, 11, dirsrv.f_varint(1, 146) + dirsrv.f_varint(2, 1)
                 + dirsrv.f_varint(3, 2) + dirsrv.f_varint(4, 22146020))
        got = cli.until(2102)
        f = dirsrv._parse_varints(got)
        assert f.get(1) == 0 and f.get(2) == 146
        assert player_state.role_communications()[146][0]["id"] == 22146020
        print("ok: 2101 voice slot persists")

        # Fresh login restores everything via 6101 and 8002.
        cli2 = Client(socket.create_connection(("127.0.0.1", port), timeout=2.0))
        cli2.send(2051, 0)
        cli2.until(2052)
        prepare = cli2.until(6101)
        role146 = parse_role_prepare(prepare, 146)
        pers = [dirsrv._parse_varints(x) for x in submsgs(role146, 5)]
        assert pers[0].get(1) == 60000002 and pers[7].get(1) == 30000002, pers
        mb = submsgs(role146, 7)
        mode1 = dirsrv.parse_repeated_ints(mb[0], 2)
        assert mode1 == qc_ids, mode1
        decals = {dirsrv._parse_varints(x).get(1): dirsrv._parse_varints(x).get(3)
                  for x in submsgs(role146, 3)}
        assert decals[2] == 30002039, decals
        comms = submsgs(role146, 4)
        assert dirsrv._parse_varints(comms[0]).get(1) == 22146020
        r8002 = submsgs(cli2.until(8002), 1)[0]
        keys = {dirsrv._parse_varints(v).get(1)
                for n, wt, v in dirsrv.pb_parse(r8002) if n == 8 and wt == 2}
        assert 20146201 in keys and 1 in keys and 5 in keys, keys
        # 6102 must also carry the complete data for the role.
        ntf = dirsrv.role_prepare_ntf_body(146)
        ntf_role = submsgs(ntf, 3)[0]
        assert len(submsgs(ntf_role, 3)) == 3
        assert len(submsgs(ntf_role, 4)) == 6
        assert len(submsgs(ntf_role, 5)) == 8
        assert len(submsgs(ntf_role, 7)) == 4
        print("ok: relogin 6101/6102/8002 restore quick chat, spray, emote, settings")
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
