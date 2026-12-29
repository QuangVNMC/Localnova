#!/usr/bin/env python3
"""Regression test: Change Nickname + skin fly effect + weapon slot layout."""
import os
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
tmp = tempfile.mkdtemp(prefix="renameglide.")
os.environ["PLAYER_STATE"] = os.path.join(tmp, "player.json")
os.environ["TUTORIAL_STATE"] = os.path.join(tmp, "tutorial.json")

import dirsrv  # noqa: E402
import player_state  # noqa: E402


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
                    consumed = self.frames[:i + 1]
                    self.frames = self.frames[i + 1:]
                    return (m, b), consumed
            if time.time() >= deadline:
                raise AssertionError("timeout waiting for %d; seen=%r" %
                                     (mid, [m for m, _ in self.frames]))
            if not self._pump(deadline):
                raise AssertionError("closed waiting for %d" % mid)


def submsgs(body, field):
    return [v for n, wt, v in dirsrv.pb_parse(body)
            if n == field and wt == 2]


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
                sock = socket.create_connection(("127.0.0.1", port),
                                                timeout=0.5)
                break
            except OSError:
                time.sleep(0.05)
        else:
            raise SystemExit("dirsrv did not start")
        cli = Client(sock)

        # 1. Change Nickname card: bag_mod_name_req (5067) -> res (5068).
        cli.send(5067, 1, dirsrv.f_varint(1, 10001)
                 + dirsrv.f_str(2, "Nova2"))
        got, _ = cli.until(5068)
        fields = dirsrv._parse_varints(got[1])
        assert fields.get(1) == 0, "rename code != 0: %r" % fields
        assert player_state.nick() == "Nova2", player_state.nick()
        print("ok: 5067 -> 5068 code 0 and nickname persisted")

        # The refreshed identity must arrive immediately.
        push = b""
        deadline = time.time() + 2.0
        while time.time() < deadline and b"Nova2" not in push:
            try:
                f, consumed = cli.until(2060, timeout=0.4)
                push += f[1]
            except AssertionError:
                try:
                    f, consumed = cli.until(6801, timeout=0.4)
                    push += f[1]
                except AssertionError:
                    break
            for mid, body in consumed:
                if mid in (2060, 6200, 6801):
                    push += body
        assert b"Nova2" in push, "no immediate nick push after rename"
        print("ok: rename pushes updated player/career identity")

        # 2. Skin advanced variant + fly effect persistence.
        cli.send(2090, 2, dirsrv.f_varint(1, 146)
                 + dirsrv.f_varint(2, 20146206)
                 + dirsrv.f_varint(3, 20146208))
        got, _ = cli.until(2091)
        fields = dirsrv._parse_varints(got[1])
        assert (fields.get(1), fields.get(2), fields.get(3), fields.get(4)) == \
            (0, 146, 20146206, 20146208), fields
        assert player_state.role_skin_extra()[20146206][
            "advanced_skin_id"] == 20146208
        print("ok: 2090 -> 2091 persists role skin + advanced skin")

        cli.send(2122, 3, dirsrv.f_varint(1, 20146206)
                 + dirsrv.f_varint(2, 40146206))
        got, _ = cli.until(2123)
        fields = dirsrv._parse_varints(got[1])
        assert (fields.get(1), fields.get(2), fields.get(3)) == \
            (0, 20146206, 40146206), fields
        assert player_state.role_skin_extra()[20146206][
            "flutter_id"] == 40146206
        print("ok: 2122 -> 2123 echoes skin/flutter and persists it")

        # 3. Weapon loadout uses real EWeaponSlotTypes values 1,2,4,5.
        cli.send(6103, 4, dirsrv.f_varint(1, 146)
                 + dirsrv.f_varint(3, 1)
                 + dirsrv.f_varint(4, 10106102)
                 + dirsrv.f_varint(5, 10106202))
        got, _ = cli.until(6104)
        fields = dirsrv._parse_varints(got[1])
        assert fields.get(1) == 0 and fields.get(5) == 10106102, fields
        slot_nums = sorted(dirsrv._parse_varints(s).get(2, 0)
                           for s in submsgs(got[1], 6))
        assert slot_nums == [1, 2, 3, 4, 5], slot_nums
        print("ok: 6104 carries the dense 5-slot loadout (slots 1..5)")

        # 4. Fresh login rebuilds all persisted selections.
        cli2 = Client(socket.create_connection(("127.0.0.1", port),
                                               timeout=2.0))
        cli2.send(2051, 0)
        got, _ = cli2.until(2052)
        assert b"Nova2" in got[1], "login_res lost nick"

        got, _ = cli2.until(2084)
        skin_infos = submsgs(got[1], 2)
        assert len(skin_infos) == len(dirsrv.unlocks.ROLE_SKINS)
        for info in skin_infos:
            raw = dirsrv.pb_parse(info)
            names = {n for n, wt, v in raw}
            assert 5 in names and 6 in names, \
                "role_skin_info missing explicit adv/flutter fields"
            f = dirsrv._parse_varints(info)
            if f.get(1) == 20146206:
                assert f.get(5) == 20146208 and f.get(6) == 40146206, f
            else:
                assert f.get(5) == 0 and f.get(6) == 0, f
        print("ok: 2084 restores advanced_skin_id + flutter_id for all skins")

        got, _ = cli2.until(6101)
        role146 = None
        for role in submsgs(got[1], 1):
            f = dirsrv._parse_varints(role)
            if f.get(1) == 146:
                role146 = role
        assert role146 is not None
        slots = {}
        for ws in submsgs(role146, 2):
            f = dirsrv._parse_varints(ws)
            slots[f.get(2)] = f.get(3)
        assert sorted(slots) == [1, 2, 3, 4, 5], slots
        assert slots[1] == 10106102 and slots[3] == 15101001 \
            and slots[4] == 18101001 and slots[5] == 18601001, slots
        print("ok: 6101 restores the persisted 1..5 loadout")

        bag = dirsrv.bag_unlock_body()
        weapons = submsgs(bag, 2)
        found = False
        for w in weapons:
            wf = list(dirsrv.pb_parse(w))
            base = next(v for n, wt, v in wf if n == 1 and wt == 2)
            if dirsrv._parse_varints(base).get(3) != 10106102:
                continue
            f = dirsrv._parse_varints(w)
            assert f.get(7) == 10106202, f
            found = True
        assert found, "weapon 10106102 missing from bag sync (%d weapons)" % len(weapons)
        print("ok: bag_all_items restores equipped weapon advanced skin")

        # 5. Unequip fly effect (flutter_id=0) also round-trips.
        cli.send(2122, 5, dirsrv.f_varint(1, 20146206)
                 + dirsrv.f_varint(2, 0))
        got, _ = cli.until(2123)
        assert dirsrv._parse_varints(got[1]).get(3) == 0
        assert player_state.role_skin_extra()[20146206]["flutter_id"] == 0
        print("ok: flutter_id=0 unequip persists")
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
