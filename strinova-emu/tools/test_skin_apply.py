#!/usr/bin/env python3
"""Regression test: skin/weapon APPLY responses must echo the selected ids."""
import os
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dirsrv  # noqa: E402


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
            body = data[i + 12:i + total]
            seen.append((mid, body))
            if mid == wanted:
                return (mid, body), seen
            i += total
    return None, seen


def main():
    tmp = tempfile.mkdtemp(prefix="skintest.")
    os.environ["PLAYER_STATE"] = os.path.join(tmp, "player.json")
    os.environ["TUTORIAL_STATE"] = os.path.join(tmp, "tutorial.json")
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

        # Outfit apply: role_skin_select_req -> res must echo role + skin.
        sock.sendall(frame(2090, 1, dirsrv.f_varint(1, 101)
                           + dirsrv.f_varint(2, 20101007)))
        got, seen = read_until(sock, 2091)
        assert got, "no 2091: %r" % ([m for m, _ in seen],)
        fields = dirsrv._parse_varints(got[1])
        assert fields.get(2) == 101 and fields.get(3) == 20101007, fields
        print("ok: 2090 echoes role/skin")

        # Weapon apply: res must echo ids and carry the full loadout.
        sock.sendall(frame(6103, 2, dirsrv.f_varint(1, 101)
                           + dirsrv.f_varint(3, 1)
                           + dirsrv.f_varint(4, 10101004)))
        got, seen = read_until(sock, 6104)
        assert got, "no 6104: %r" % ([m for m, _ in seen],)
        fields = dirsrv._parse_varints(got[1])
        assert fields.get(2) == 101 and fields.get(4) == 1, fields
        assert fields.get(5) == 10101004, fields
        slots = [v for n, wt, v in dirsrv.pb_parse(got[1])
                 if n == 6 and wt == 2]
        assert len(slots) == 5, "expected five weapon slots, got %d" % len(slots)
        slot_pos = sorted(dirsrv._parse_varints(v).get(2, 0) for v in slots)
        assert slot_pos == [1, 2, 3, 4, 5], slot_pos
        print("ok: 6104 echoes weapon + full 5-slot loadout (1..5)")

        # A fresh login must rebuild the changed loadout.
        sock2 = socket.create_connection(("127.0.0.1", port), timeout=2)
        sock2.sendall(frame(2051, 0))
        got, seen = read_until(sock2, 6101)
        assert got, "no 6101 after login: %r" % ([m for m, _ in seen],)
        found = False
        for n, wt, role in dirsrv.pb_parse(got[1]):
            if n != 1 or wt != 2:
                continue
            if dirsrv._parse_varints(role).get(1) != 101:
                continue
            for sn, sw, slot in dirsrv.pb_parse(role):
                if sn == 2 and sw == 2:
                    if dirsrv._parse_varints(slot).get(3) == 10101004:
                        found = True
        assert found, "6101 does not carry the newly equipped weapon"
        print("ok: 6101 rebuilds the applied loadout")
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
