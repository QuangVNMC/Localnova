#!/usr/bin/env python3
"""Offline regression test for the post-intro player naming step.

The client opens PlayerNamePage after the intro sequence.  When a profile
already exists it sends player_rename_req (2406); a fresh account uses
player_create_req (2063).  Both must be answered and the chosen nickname must
survive into later login/sync messages, or the naming page never closes and
the new-player guide cannot advance.

Usage: python3 tools/test_naming_flow.py
"""
import os
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import player_state  # noqa: E402


def frame(msg_id, seq, body=b""):
    total = 12 + len(body)
    return (total.to_bytes(2, "little")
            + seq.to_bytes(2, "big")
            + msg_id.to_bytes(4, "little")
            + (0).to_bytes(4, "little")
            + body)


def parse(buf):
    out = []
    while len(buf) >= 12:
        total = int.from_bytes(buf[:2], "little")
        if total < 12 or len(buf) < total:
            break
        out.append((int.from_bytes(buf[4:8], "little"),
                    int.from_bytes(buf[2:4], "big"),
                    buf[12:total]))
        buf = buf[total:]
    return out, buf


def read_until(sock, wanted, timeout=5.0):
    seen = []
    deadline = time.time() + timeout
    while time.time() < deadline:
        sock.settimeout(max(0.05, deadline - time.time()))
        try:
            data = sock.recv(65536)
        except socket.timeout:
            continue
        if not data:
            return None, seen
        got, _ = parse(data)
        seen.extend(got)
        for item in got:
            if item[0] == wanted:
                return item, seen
    return None, seen


def pb_str(body, field):
    i = 0
    while i < len(body):
        key = body[i]
        i += 1
        num, wt = key >> 3, key & 7
        if wt == 0:
            while body[i] & 0x80:
                i += 1
            i += 1
        elif wt == 2:
            ln = 0
            shift = 0
            while True:
                b = body[i]
                i += 1
                ln |= (b & 0x7f) << shift
                shift += 7
                if not b & 0x80:
                    break
            val = body[i:i + ln]
            i += ln
            if num == field:
                return val.decode("utf-8", "replace")
        else:
            raise AssertionError("unsupported wire type %d" % wt)
    return ""


def main():
    tmp = tempfile.mkdtemp(prefix="nametest.")
    os.environ["PLAYER_STATE"] = os.path.join(tmp, "player.json")
    os.environ["TUTORIAL_STATE"] = os.path.join(tmp, "tutorial.json")
    os.environ["TUTORIAL_CONFIRM"] = os.path.join(tmp, "confirm")

    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()

    log = os.path.join(tmp, "dirsrv.log")
    proc = subprocess.Popen(
        [sys.executable, os.path.join(HERE, "dirsrv.py"), str(port), log, "11002"],
        env=dict(os.environ), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        deadline = time.time() + 5
        while time.time() < deadline:
            try:
                sock = socket.create_connection(("127.0.0.1", port), timeout=0.5)
                break
            except OSError:
                time.sleep(0.05)
        else:
            raise SystemExit("dirsrv did not start")

        # Fresh account: player_create_req must echo the requested nickname.
        body = b"\x0a" + bytes([len("Rin")]) + b"Rin"
        sock.sendall(frame(2063, 1, body))
        got, _ = read_until(sock, 2064)
        assert got, "no player_create_res"
        assert b"Rin" in got[2], "create_res did not carry the nickname: %r" % got[2]
        assert player_state.nick() == "Rin"
        print("ok: player_create_req 2063 -> 2064 with nick")

        # Existing profile: the naming page sends player_rename_req (2406).
        body = b"\x0a" + bytes([len("Nova")]) + b"Nova"
        sock.sendall(frame(2406, 2, body))
        got, seen = read_until(sock, 2407)
        assert got, "no player_rename_res: %r" % ([m[0] for m in seen],)
        assert got[2] == b"\x08\x00", "rename_res code != 0: %r" % got[2]
        assert player_state.nick() == "Nova"
        print("ok: player_rename_req 2406 -> 2407 code 0, nick saved")

        # The client must immediately receive the updated nickname (6200
        # attribute_sync and/or 2060 player_sync), not only on next login.
        immediate = b""
        for mid, _seq, body in seen:
            if mid in (2060, 6200):
                immediate += body
        if b"Nova" not in immediate:
            more, _seen2 = read_until(sock, 6200, timeout=3.0)
            if more:
                immediate += more[2]
        assert b"Nova" in immediate, "no immediate nick push after rename"
        print("ok: rename pushes updated nickname immediately")

        # Next login must advertise the saved nickname.
        sock2 = socket.create_connection(("127.0.0.1", port), timeout=2.0)
        sock2.sendall(frame(2051, 0))
        got, seen = read_until(sock2, 2052)
        assert got, "no login_res"
        assert b"Nova" in got[2], "login_res did not use saved nick"
        print("ok: login_res carries saved nick")

        # Level/currency are pushed as attribute_sync_ntf (6200), not carried
        # in login_res.player, so the lobby can render them.
        got, seen = read_until(sock2, 6200, timeout=5.0)
        assert got, "no attribute_sync_ntf: %r" % ([m[0] for m in seen],)
        attr = got[2]
        assert b"67" in attr, "level 67 missing: %r" % attr
        assert b"69420" in attr, "currency 69420 missing: %r" % attr
        print("ok: 6200 attribute_sync_ntf carries level 67 + 69420")
        sock2.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
    print("PASS")


if __name__ == "__main__":
    main()
