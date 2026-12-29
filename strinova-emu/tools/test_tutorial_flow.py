#!/usr/bin/env python3
"""Offline regression test for the tutorial save + confirmation gate.

Starts a private dirsrv on a free port with a temporary state file, then
speaks the real wire protocol:

  * 4046 (tutorial finished) must be parked;
  * writing `done` must persist completion and release 4047;
  * a later 2401 must return guide_steps[CREATE]=8 (DONE_STEP);
  * a later login must push player_guide_info_ntf (2403).

Usage: python3 tools/test_tutorial_flow.py
"""
import os
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tutorial_state as tut  # noqa: E402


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
        seq = int.from_bytes(buf[2:4], "big")
        mid = int.from_bytes(buf[4:8], "little")
        body = buf[12:total]
        out.append((mid, seq, body))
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
        got, _rest = parse(data)
        seen.extend(got)
        for item in got:
            if item[0] == wanted:
                return item, seen
    return None, seen


def main():
    tmp = tempfile.mkdtemp(prefix="tuttest.")
    os.environ["TUTORIAL_STATE"] = os.path.join(tmp, "state.json")
    os.environ["TUTORIAL_CONFIRM"] = os.path.join(tmp, "confirm")
    os.environ["TUTORIAL_GATE"] = "1"
    os.environ["TUTORIAL_GATE_LEAVE"] = "1"

    # pick a free port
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

        # login (minimal; the real client sends much more)
        sock.sendall(frame(2051, 0))
        got, seen = read_until(sock, 2052)
        assert got, "no login_res: %r" % (seen,)
        print("ok: login_res")

        # tutorial finished -> must be parked
        sock.sendall(frame(4046, 7))
        time.sleep(1.0)
        early, seen = read_until(sock, 4047, timeout=0.3)
        assert early is None, "4047 was not gated: %r" % (early,)
        state = tut.load()
        assert state.get("gate"), "gate not recorded: %r" % (state,)
        print("ok: 4046 parked (gate=%s)" % state["gate"]["kind"])

        # confirm -> state saved, held reply released, notification pushed
        tut.write_confirm("done")
        got, seen = read_until(sock, 4047, timeout=5.0)
        assert got, "gate did not release 4047: %r" % (seen,)
        assert tut.is_completed(), "completion was not persisted"
        ids = [m[0] for m in seen]
        assert 2403 in ids, "player_guide_info_ntf not pushed: %r" % (ids,)
        print("ok: done -> 4047 released, state saved, 2403 pushed")

        # guide info request reflects the saved state
        sock.sendall(frame(2401, 8))
        got, seen = read_until(sock, 2402)
        assert got, "no 2402"
        body = got[2]
        # info is field 2; guide_steps field 1 repeated varint:
        # CREATE=8 (DONE_STEP), BOMB=1, END=1.
        assert b"\x08\x08\x08\x01\x08\x01" in body, (
            "unexpected guide_steps: %r" % (body,))
        print("ok: 2402 guide_steps CREATE=8 BOMB=1 END=1")

        # a fresh login pushes the saved state without asking
        sock.close()
        sock = socket.create_connection(("127.0.0.1", port), timeout=2)
        sock.sendall(frame(2051, 0))
        got, seen = read_until(sock, 2403, timeout=5.0)
        assert got, "login did not push 2403: %r" % ([m[0] for m in seen],)
        print("ok: login pushes 2403 when already complete")
        sock.close()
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
