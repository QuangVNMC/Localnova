#!/usr/bin/env python3
"""Regression test: lobby clock heartbeat time + Reconstruction lottery."""
import os
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
tmp = tempfile.mkdtemp(prefix="lottery.")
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

    def until(self, mid, timeout=10.0):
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


def parse_info_items(body, field):
    out = {}
    for raw in submsgs(body, field):
        f = dirsrv._parse_varints(raw)
        lid = f.get(1)
        bonuses = {}
        for bonus in submsgs(raw, 2):
            bf = dirsrv._parse_varints(bonus)
            bonuses[bf.get(1)] = bf.get(2)
        out[lid] = {
            "bonuses": bonuses,
            "count": f.get(3, 0),
            "choose": f.get(4, 0),
        }
    return out


def valid_items(group_id):
    return {item_id for q, entries in u.LOTTERY_DROPS[group_id].items()
            for item_id, _amount in entries}


QUALITY_BY_ITEM = {}
for _groups in u.LOTTERY_DROPS.values():
    for _quality, _entries in _groups.items():
        for _item_id, _amount in _entries:
            QUALITY_BY_ITEM.setdefault(int(_item_id), int(_quality))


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

        # Heartbeat response carries server (= device) time for GetServerTime.
        now = int(time.time())
        cli.send(1001, 1, dirsrv.f_varint(2, now))
        hb = dirsrv._parse_varints(cli.until(1002))
        assert hb.get(1, 0) == 0, hb
        assert abs(int(hb.get(3, 0)) - now) <= 3, hb
        print("ok: heartbeat_res returns code=0 + current device/server time")

        # Login pushes lottery config and info after the warehouse sync.
        cli.send(2051, 2)
        cli.until(2052)
        cfg_body = None
        info_body = None
        for _ in range(400):
            if cli.frames:
                mid, body = cli.frames.pop(0)
            else:
                cli._pump(time.time() + 0.5)
                continue
            if mid == 11910:
                cfg_body = body
            elif mid == 11907:
                info_body = body
                break
        assert cfg_body is not None, "lottery_config_ntf not pushed"
        assert info_body is not None, "lottery_info_ntf not pushed"
        cfgs = {}
        for raw in submsgs(cfg_body, 1):
            f = dirsrv._parse_varints(raw)
            cfgs[f.get(1)] = f
        assert sorted(cfgs) == sorted(u.LOTTERY_ACTIVE_IDS) == [1002, 2002], cfgs
        now = int(time.time())
        for lid, cfg in cfgs.items():
            assert cfg.get(4) <= now < cfg.get(5), (lid, cfg)
            assert cfg.get(3) == 40001, (lid, cfg)
            assert cfg.get(6) == u.LOTTERY_CLIENT_CFG[lid]["normal_drop"]
        items = parse_info_items(info_body, 1)
        assert set(items) == {1002, 2002}, items
        assert items[1002]["count"] == 0 and items[2002]["count"] == 0
        assert items[1002]["bonuses"] == {} and items[2002]["bonuses"] == {}
        print("ok: login pushes active lottery config + initial info")

        # Up-pool list, info query, probability list.
        cli.send(11913, 3)
        up = dirsrv._parse_varints(cli.until(11914))
        assert up.get(1, 0) == 0 and up.get(3, 0) == 0, up
        cli.send(11901, 4)
        res = cli.until(11902)
        assert dirsrv._parse_varints(res).get(1, 0) == 0
        assert set(parse_info_items(res, 2)) == {1002, 2002}
        cli.send(11905, 5, dirsrv.f_varint(1, 2002))
        prob = cli.until(11906)
        assert dirsrv._parse_varints(prob).get(1, 0) == 0
        plist = submsgs(prob, 2)
        assert len(plist) == 1
        pf = dirsrv._parse_varints(plist[0])
        assert pf.get(1) == 2002
        cells = {dirsrv._parse_varints(c).get(1):
                 dirsrv._parse_varints(c).get(2) for c in submsgs(plist[0], 2)}
        assert sum(cells.values()) == 10000 and 5 in cells, cells
        print("ok: up-list/info/probability queries work")

        # Directional target and up-pool selection persist.
        cli.send(11915, 6, dirsrv.f_varint(1, 2002)
                 + dirsrv.f_varint(2, 20146206))
        ch = dirsrv._parse_varints(cli.until(11916))
        assert ch.get(1) == 0 and ch.get(2) == 2002 and ch.get(3) == 20146206
        cli.send(11911, 7, dirsrv.f_varint(1, 2002)
                 + dirsrv.f_varint(2, 1) + dirsrv.f_varint(3, 2002))
        su = dirsrv._parse_varints(cli.until(11912))
        assert su.get(1) == 0 and su.get(4) == 2002, su
        state = player_state.lottery_state()
        assert state["pools"][2002]["choose"] == 20146206
        assert state["selected_up"] == 2002
        print("ok: choose-direction and select-up requests persist")

        # Ten-pull on the RedMix pool (2002, drop group 21001).
        cli.send(11903, 8, dirsrv.f_varint(1, 2002) + dirsrv.f_varint(2, 10))
        draw = cli.until(11904)
        df = dirsrv._parse_varints(draw)
        assert df.get(1, 0) == 0 and df.get(5, 0) == 10, df
        req = dirsrv._parse_varints(submsgs(draw, 4)[0])
        assert req == {1: 2002, 2: 10}, req
        obtained = []
        for raw in submsgs(draw, 2):
            for item in submsgs(raw, 1):
                f = dirsrv._parse_varints(item)
                obtained.append((f.get(1), f.get(2)))
        assert len(obtained) == 10, obtained
        allowed = valid_items(21001)
        assert all(iid in allowed and cnt >= 1 for iid, cnt in obtained), obtained
        assert any(QUALITY_BY_ITEM.get(iid, 0) >= 3 for iid, _ in obtained), \
            "10-pull must contain at least one Rare+ item: %r" % obtained
        bonus_values = {}
        for raw in submsgs(draw, 3):
            f = dirsrv._parse_varints(raw)
            bonus_values[f.get(1)] = f.get(2)
        assert sum(bonus_values.values()) == 10, bonus_values

        # Ticket balance push (5052) and persistence.
        bag_part = cli.until(5052)
        item = dirsrv._parse_varints(submsgs(bag_part, 1)[0])
        assert item.get(1) == 401 and item.get(3) == 40001, item
        assert item.get(4) == 9990, item
        pool = player_state.lottery_state()["pools"][2002]
        assert pool["count"] == 10 and len(pool["history"]) == 10, pool
        assert all(h["id"] == 2002 for h in pool["history"])
        print("ok: 10-pull returns 10 items, bonuses, count and consumes 10 tickets")

        # History response uses lottery id + item id + timestamp.
        cli.send(11908, 9, dirsrv.f_varint(1, 1) + dirsrv.f_varint(2, 80)
                 + dirsrv.f_varint(3, 2002))
        hist = cli.until(11909)
        hf = dirsrv._parse_varints(hist)
        assert hf.get(1, 0) == 0 and hf.get(2) == 1 and hf.get(3) == 80, hf
        rows = [dirsrv._parse_varints(r) for r in submsgs(hist, 4)]
        assert len(rows) == 10
        assert all(r.get(1) == 2002 and r.get(2) in allowed
                   and abs(r.get(3, 0) - int(time.time())) < 10 for r in rows)
        print("ok: history returns 10 persisted entries")

        # Single pull on Newbie pool (1002) uses a separate drop group/count.
        cli.send(11903, 10, dirsrv.f_varint(1, 1002) + dirsrv.f_varint(2, 1))
        draw2 = cli.until(11904)
        df2 = dirsrv._parse_varints(draw2)
        assert df2.get(1, 0) == 0 and df2.get(5, 0) == 1, df2
        assert len(submsgs(draw2, 2)) == 1
        item2 = dirsrv._parse_varints(submsgs(submsgs(draw2, 2)[0], 1)[0])
        assert item2.get(1) in valid_items(20001), item2
        bag2 = dirsrv._parse_varints(submsgs(cli.until(5052), 1)[0])
        assert bag2.get(4) == 9989, bag2
        # Invalid lottery id rejected without spending tickets.
        cli.send(11903, 11, dirsrv.f_varint(1, 9999) + dirsrv.f_varint(2, 1))
        bad = dirsrv._parse_varints(cli.until(11904))
        assert bad.get(1, 0) != 0, bad
        assert player_state.lottery_state()["tickets"] == 9989
        print("ok: newbie pool single pull works; invalid pool rejected")

        # Bag sync uses persisted balance; other items remain 10000.
        bag = dirsrv.bag_unlock_body()
        counts = {}
        for raw in submsgs(bag, 1):
            f = dirsrv._parse_varints(raw)
            counts[f.get(3)] = f.get(4)
        assert counts[40001] == 9989 and counts[10001] == 10000, counts
        print("ok: bag sync reflects persisted lottery ticket balance")

        # Relogin restores counts, bonuses, directional target and tickets.
        cli2 = Client(socket.create_connection(("127.0.0.1", port), timeout=2.0))
        cli2.send(2051, 0)
        cli2.until(2052)
        for _ in range(120):
            if cli2.frames:
                mid, body = cli2.frames.pop(0)
            else:
                cli2._pump(time.time() + 1.0)
                continue
            if mid == 11907:
                restored = parse_info_items(body, 1)
                break
        else:
            raise AssertionError("no 11907 on relogin")
        assert restored[2002]["count"] == 10
        assert restored[2002]["choose"] == 20146206
        assert restored[2002]["bonuses"] == bonus_values
        assert restored[1002]["count"] == 1
        print("ok: relogin lottery_info restores counts/bonuses/choice")

        # Banner guarantees: every 10-pull has Rare+ (checked above) and
        # 80 pulls without a Legendary must yield one.
        for i in range(8):
            cli.send(11903, 20 + i, dirsrv.f_varint(1, 1002)
                     + dirsrv.f_varint(2, 10))
            d = cli.until(11904)
            assert dirsrv._parse_varints(d).get(1, 0) == 0
            cli.until(5052)
        final = player_state.lottery_state()
        qhist = [QUALITY_BY_ITEM.get(h["item_id"], 0)
                 for h in final["pools"][1002]["history"]]
        assert qhist.count(5) >= 1, "80-pull Legendary pity failed"
        assert final["pools"][1002]["count"] == 81
        assert final["tickets"] == 9909, final["tickets"]
        print("ok: 80-pull Legendary pity + ticket persistence")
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
