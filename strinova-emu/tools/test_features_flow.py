#!/usr/bin/env python3
"""Regression test: birthday/settings, chat, mail, store, events, rank, badge."""
import os
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
tmp = tempfile.mkdtemp(prefix="features.")
os.environ["PLAYER_STATE"] = os.path.join(tmp, "player.json")
os.environ["TUTORIAL_STATE"] = os.path.join(tmp, "tutorial.json")

import dirsrv  # noqa: E402
import player_state  # noqa: E402
import unlocks_data as u  # noqa: E402


def frame(msg_id, seq, body=b""):
    total = 12 + len(body)
    return (total.to_bytes(2, "little") + seq.to_bytes(2, "big")
            + msg_id.to_bytes(4, "little") + (0).to_bytes(4, "little")
            + body)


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
                raise AssertionError(
                    "timeout waiting %d; got %r buf=%s" %
                    (mid, [m for m, _ in self.frames],
                     self.buf[:64].hex()))
            if not self._pump(deadline):
                raise AssertionError("closed waiting %d" % mid)

    def collect_login_push(self, wanted, timeout=10.0):
        deadline = time.time() + timeout
        found = {}
        while len(found) < len(wanted) and time.time() < deadline:
            if not self.frames:
                if not self._pump(min(deadline, time.time() + 0.3)):
                    break
                continue
            mid, body = self.frames.pop(0)
            if mid in wanted:
                found[mid] = body
            if len(found) == len(wanted):
                break
        return found


def submsgs(body, field):
    return [v for n, wt, v in dirsrv.pb_parse(body)
            if n == field and wt == 2]


def login(cli, seq=0):
    cli.send(2051, seq)
    cli.until(2052)


def main():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    log = os.path.join(tmp, "dirsrv.log")
    proc = subprocess.Popen(
        [sys.executable, os.path.join(HERE, "dirsrv.py"), str(port), log,
         "11002"], env=dict(os.environ),
        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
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

        # ---------- fresh login pushes ----------
        login(cli)
        pushes = cli.collect_login_push({2062, 11350, 11211, 11528, 12005,
                                         7406, 11910, 11907, 4051, 2315,
                                         2482}, timeout=8)
        assert set(pushes) >= {2062, 11350, 11211, 11528, 12005, 7406}, pushes
        print("ok: login pushes settings/chat/mail/store/activities/tasks")
        # Play menu tables: map_sync_ntf + default match modes.
        ms = pushes[4051]
        mode_datas = [dirsrv._parse_varints(x) for x in submsgs(ms, 2)]
        room_datas = [dirsrv._parse_varints(x) for x in submsgs(ms, 4)]
        room_sets = [dirsrv._parse_varints(x) for x in submsgs(ms, 5)]
        assert len(mode_datas) >= 4 and len(submsgs(ms, 3)) >= 1, mode_datas
        assert {r.get(3) for r in room_datas} >= {101, 102, 103}, room_datas
        assert {r.get(1) for r in room_sets} >= {101, 102, 103}, room_sets
        mm = pushes[2315]
        settings = {}
        for raw in submsgs(mm, 1):
            f = dirsrv._parse_varints(raw)
            settings[f.get(1)] = dirsrv.parse_repeated_ints(raw, 2)
        assert settings.get(102) and settings.get(103), settings
        cli.send(2313, 201, dirsrv.f_varint(1, 1))
        assert dirsrv._parse_varints(cli.until(2314)).get(1) == 0
        cli.send(2450, 202)
        gp = cli.until(2451)
        assert dirsrv._parse_varints(gp).get(1) == 0
        assert 6 in dirsrv.parse_repeated_ints(gp, 2)
        # Frontend guide battles are pre-finished so room Start goes to
        # matchmaking (not PushCar guidance).
        cli.send(2480, 205)
        gb = cli.until(2481)
        assert dirsrv._parse_varints(gb).get(1) == 0
        assert 6 in dirsrv.parse_repeated_ints(gb, 2)
        assert 6 in dirsrv.parse_repeated_ints(pushes[2482], 1)
        print("ok: play menu map sync + match mode selection")

        # 2062: InitFlag present, no birthday key yet -> prompt appears.
        sync_items = {}
        for raw in submsgs(pushes[2062], 1):
            f = dirsrv._parse_varints(raw)
            sync_items[f.get(1)] = f.get(2)
        assert sync_items.get(0) == 1 and 495 not in sync_items, sync_items
        # Client saves EnterRecordBirthDay via 2069 (plus InitFlag=1).
        req = (dirsrv.f_msg(1, dirsrv.f_varint(1, 495)
                            + dirsrv.f_varint(2, 1))
               + dirsrv.f_msg(1, dirsrv.f_varint(1, 0)
                              + dirsrv.f_varint(2, 1))
               + dirsrv.f_varint(2, 1))
        cli.send(2069, 1, req)
        assert dirsrv._parse_varints(cli.until(2070)).get(1) == 0
        assert player_state.section("settings")["495"] == 1
        # 2067/2068 and 2302/2304 settings.
        cli.send(2067, 2, dirsrv.f_varint(1, 495))
        sres = cli.until(2068)
        assert dirsrv._parse_varints(sres).get(1) == 0
        s_items = {dirsrv._parse_varints(x).get(1):
                   dirsrv._parse_varints(x).get(2)
                   for x in submsgs(sres, 2)}
        assert s_items.get(495) == 1, s_items
        req = (dirsrv.f_varint(1, 5) + dirsrv.f_varint(1, 7)
               + dirsrv.f_varint(2, 1) + dirsrv.f_varint(2, 2))
        cli.send(2302, 3, req)
        pres = cli.until(2303)
        pvals = dirsrv.parse_repeated_ints(pres, 2)
        assert dirsrv._parse_varints(pres).get(1) == 0
        assert pvals[5] == 1 and pvals[7] == 2, pvals
        cli.send(2304, 4, dirsrv.f_varint(1, dirsrv.ACCOUNT_ID))
        gres = cli.until(2305)
        assert dirsrv._parse_varints(gres).get(1) == 0
        assert dirsrv.parse_repeated_ints(gres, 3)[5] == 1
        # Birthday record (July 4 = 704).
        cli.send(12883, 5, dirsrv.f_varint(1, 704))
        bres = dirsrv._parse_varints(cli.until(12884))
        assert bres.get(1) == 0 and bres.get(2) == 704, bres
        print("ok: client settings, player settings and birthday persist")

        # ---------- world / area chat ----------
        c11350 = pushes[11350]
        chans = [(dirsrv._parse_varints(x).get(1),
                  dirsrv._parse_varints(x).get(2))
                 for x in submsgs(c11350, 1)]
        assert (dirsrv.CHAT_DEFAULT_WORLD, 1) in chans, chans
        assert (dirsrv.CHAT_DEFAULT_REGION, 7) in chans, chans
        cli.send(11353, 6, dirsrv.f_varint(1, 1))
        allw = cli.until(11354)
        items = [dirsrv._parse_varints(x) for x in submsgs(allw, 1)]
        assert any(f.get(1) == dirsrv.CHAT_DEFAULT_WORLD for f in items), items
        cli.send(11353, 7, dirsrv.f_varint(1, 7))
        allr = cli.until(11354)
        ritems = [dirsrv._parse_varints(x) for x in submsgs(allr, 1)]
        assert any(f.get(1) == dirsrv.CHAT_DEFAULT_REGION for f in ritems), \
            ritems
        cli.send(11351, 8, dirsrv.f_varint(1, dirsrv.CHAT_DEFAULT_REGION))
        mod = dirsrv._parse_varints(cli.until(11352))
        assert mod.get(1) == 0 and mod.get(2) == dirsrv.CHAT_DEFAULT_REGION
        # Send world chat -> res + self recv push.
        item = dirsrv.f_str(2, "hello world from test")
        cli.send(11355, 9, dirsrv.f_msg(1, item)
                 + dirsrv.f_varint(2, dirsrv.CHAT_DEFAULT_WORLD))
        assert dirsrv._parse_varints(cli.until(11356)).get(1) == 0
        rcv = cli.until(11357)
        rf = dirsrv._parse_varints(rcv)
        assert rf.get(2) == dirsrv.CHAT_DEFAULT_WORLD
        mitem = submsgs(rcv, 1)[0]
        assert dirsrv.pb_str(mitem, 2) == "hello world from test"
        assert dirsrv._parse_varints(mitem).get(1) == dirsrv.ACCOUNT_ID
        # The sender already received its own message through the 11357
        # echo; the poll cursor advances on send so the next poll is empty
        # (no duplicate). A fresh channel poll returns its seeded history once.
        cli.send(11359, 10, dirsrv.f_varint(1, dirsrv.CHAT_DEFAULT_WORLD))
        hist = cli.until(11360)
        assert len(submsgs(hist, 2)) == 0
        cli.send(11359, 11, dirsrv.f_varint(1, dirsrv.CHAT_DEFAULT_LANGUAGE))
        hist2 = cli.until(11360)
        lmsgs = [dirsrv.pb_str(x, 2) for x in submsgs(hist2, 2)]
        assert any("Welcome" in m for m in lmsgs), lmsgs
        cli.send(11359, 12, dirsrv.f_varint(1, dirsrv.CHAT_DEFAULT_LANGUAGE))
        hist3 = cli.until(11360)
        assert len(submsgs(hist3, 2)) == 0
        # Area chat send works too.
        cli.send(11355, 12,
                 dirsrv.f_msg(1, dirsrv.f_str(2, "hello area"))
                 + dirsrv.f_varint(2, dirsrv.CHAT_DEFAULT_REGION))
        assert dirsrv._parse_varints(cli.until(11356)).get(1) == 0
        rcv2 = cli.until(11357)
        assert dirsrv._parse_varints(rcv2).get(2) == dirsrv.CHAT_DEFAULT_REGION
        print("ok: world + area channel query/send/receive/poll")

        # ---------- inbox / character oath mail ----------
        mail_sync = pushes[11211]
        mails = [dirsrv._parse_varints(x) for x in submsgs(mail_sync, 1)]
        assert len(mails) == len(u.ROLES), len(mails)
        titles = [dirsrv.pb_str(x, 8) for x in submsgs(mail_sync, 1)]
        assert any("Oath Letter" in t for t in titles), titles[:2]
        assert dirsrv._parse_varints(mail_sync).get(2) == 1
        first_mid = mails[0].get(1)
        cli.send(11205, 13, dirsrv.f_varint(1, first_mid))
        rr = cli.until(11206)
        assert dirsrv._parse_varints(rr).get(1) == 0
        assert dirsrv.parse_repeated_ints(rr, 2) == [first_mid]
        crystal_before = dirsrv.currency_balance(5)
        cli.send(11209, 14, dirsrv.f_varint(1, first_mid))
        tr = cli.until(11210)
        assert dirsrv._parse_varints(tr).get(1) == 0
        att = submsgs(tr, 2)
        assert att and dirsrv._parse_varints(att[0]).get(1) == 3
        mail_bag = cli.until(5052)
        mail_obt = submsgs(submsgs(mail_bag, 5)[0], 1)
        assert any(dirsrv._parse_varints(x).get(1) == 3
                   and dirsrv._parse_varints(x).get(2) == 100
                   for x in mail_obt), mail_obt
        cli.until(6200)
        assert dirsrv.currency_balance(5) == crystal_before + 100
        second_mid = mails[1].get(1)
        cli.send(11207, 15, dirsrv.f_varint(1, second_mid))
        dr = cli.until(11208)
        assert dirsrv.parse_repeated_ints(dr, 2) == [second_mid]
        mstate = player_state.section("mail")["mails"][str(first_mid)]
        assert mstate["mail_state"] == 1 and mstate["attach_state"] == 1
        assert str(second_mid) not in player_state.section("mail")["mails"]
        print("ok: inbox has oath letters; read/take/delete persist")

        # ---------- store ----------
        cli.send(11518, 16)
        cfg = cli.until(11519)
        cf = dirsrv._parse_varints(cfg)
        assert cf.get(1) == 0 and cf.get(2) == 1
        shop_rows = [dirsrv._parse_varints(x) for x in submsgs(cfg, 3)]
        assert {r.get(1) for r in shop_rows} == {20001, 20002, 20003, 20004}
        # Every store good is priced in Bablo (currency type 3), not Dream
        # Tokens (2).
        for raw in submsgs(cfg, 3):
            price = submsgs(raw, 8)[0]
            assert dirsrv._parse_varints(price).get(1) == 3, price
        bablo_before = dirsrv.currency_balance(5)
        dream_before_buy = dirsrv.currency_balance(9)
        cli.send(11520, 17)
        limits = cli.until(11521)
        assert dirsrv._parse_varints(limits).get(1) == 0
        assert len(submsgs(limits, 2)) == 4
        # Hot list notification.
        disp = pushes[11528]
        hermes = [dirsrv._parse_varints(x) for x in submsgs(disp, 1)]
        assert len(hermes) == 4
        assert {h.get(7) for h in hermes} == {20001, 20002, 20003, 20004}
        assert all(h.get(10) == 1 and h.get(2) >= 1 for h in hermes)
        # Buy 20004 (page 1, limited once).
        cli.send(11503, 18, dirsrv.f_varint(1, 20004)
                 + dirsrv.f_varint(2, 1) + dirsrv.f_varint(3, 2))
        br = cli.until(11504)
        assert dirsrv._parse_varints(br).get(1) == 0, dirsrv._parse_varints(br)
        assert submsgs(br, 2)
        lim_ntf = cli.until(11517)
        assert dirsrv._parse_varints(submsgs(lim_ntf, 1)[0]).get(1) == 20004
        assert player_state.section("store")["bought"]["20004"] == 1
        buy_bag = cli.until(5052)
        buy_item = dirsrv._parse_varints(submsgs(buy_bag, 1)[0])
        assert buy_item.get(3) == 10001 and buy_item.get(4) == 10001, buy_item
        cli.until(6200)
        assert dirsrv.bag_item_count(10001) == 10001
        assert dirsrv.currency_balance(5) == bablo_before - 120
        assert dirsrv.currency_balance(9) == dream_before_buy
        cli.send(11503, 19, dirsrv.f_varint(1, 20004)
                 + dirsrv.f_varint(2, 1) + dirsrv.f_varint(3, 2))
        assert dirsrv._parse_varints(cli.until(11504)).get(1) == 2
        cli.send(11545, 20)
        assert dirsrv._parse_varints(cli.until(11546)).get(1) == 0
        cli.send(11549, 21)
        assert dirsrv._parse_varints(cli.until(11550)).get(1) == 0
        cli.send(11601, 22, dirsrv.f_str(1, ""))
        rc = cli.until(11602)
        assert dirsrv._parse_varints(rc).get(1) == 0 and submsgs(rc, 2)
        print("ok: store cfg/hotlist/limits/buy limited purchase")

        # ---------- events + tasks + season quests ----------
        cli.send(12001, 23)
        act = cli.until(12002)
        assert dirsrv._parse_varints(act).get(1) == 0
        alist = submsgs(act, 2)
        assert len(alist) == 2
        bps = []
        for raw in alist:
            cfgraw = submsgs(raw, 2)[0]
            bps.append(dirsrv.pb_str(cfgraw, 13))
        assert set(bps) == {"MainTaskPage", "SevenDaysTaskPage"}, bps
        # Login 7406 includes all task groups.
        task_msg = pushes[7406]
        tinfos = [dirsrv._parse_varints(x) for x in submsgs(task_msg, 2)]
        by_type = {}
        for f in tinfos:
            by_type.setdefault(f.get(2), []).append(f.get(1))
        assert len(by_type.get(7, [])) == len(u.MAIN_TASKS)
        assert len(by_type.get(8, [])) == len(u.SEVEN_DAY_TASKS)
        assert len(by_type.get(1, [])) == len(u.BP_DAY_TASKS)
        assert len(by_type.get(2, [])) == len(u.BP_WEEK_TASKS)
        assert len(by_type.get(10, [])) == len(u.ROLE_PROF_TASKS)
        # Claim first main task -> res + 7406 update.
        cli.send(7801, 24, dirsrv.f_varint(1, 70001))
        tres = cli.until(7802)
        tf = dirsrv._parse_varints(tres)
        assert tf.get(1) == 0 and tf.get(3) == 70001, tf
        assert submsgs(tres, 2)
        upd = cli.until(7406)
        uf = [dirsrv._parse_varints(x) for x in submsgs(upd, 2)]
        assert any(x.get(1) == 70001 and x.get(3) == 5 for x in uf), uf
        assert any(x.get(1) == 70002 and x.get(3) == 4 for x in uf), uf
        main_bag = cli.until(5052)
        main_obt = submsgs(submsgs(main_bag, 5)[0], 1)
        assert any(dirsrv._parse_varints(x).get(1) == 3
                   and dirsrv._parse_varints(x).get(2) == 100
                   for x in main_obt), main_obt
        cli.until(6200)
        # Seven-day task claim increments stage point count.
        cli.send(7807, 25)
        st0 = dirsrv._parse_varints(cli.until(7808))
        assert st0.get(1) == 0 and st0.get(3) == 0, st0
        for k, sid in enumerate((80101, 80102, 80103, 80104)):
            cli.send(7801, 26 + k, dirsrv.f_varint(1, sid))
            r = dirsrv._parse_varints(cli.until(7802))
            assert r.get(1) == 0 and r.get(3) == sid, r
            # consume the 7406 push + reward bag sync (6200 for currencies)
            cli.until(7406)
            cli.until(5052)
            if sid != 80103:
                cli.until(6200)
        cli.send(7807, 30)
        st1 = dirsrv._parse_varints(cli.until(7808))
        assert st1.get(3) == 4, st1
        tickets_before_stage = dirsrv.player.lottery_tickets()
        cli.send(7809, 31, dirsrv.f_varint(1, 1))
        sr = dirsrv._parse_varints(cli.until(7810))
        assert sr.get(1) == 0 and sr.get(2) == 1
        assert 1 in player_state.section("tasks")["seven_stages"]
        stage_bag = cli.until(5052)
        stage_item = dirsrv._parse_varints(submsgs(stage_bag, 1)[0])
        assert stage_item.get(3) == 40001
        assert stage_item.get(4) == tickets_before_stage + 1
        stage_obt = submsgs(submsgs(stage_bag, 5)[0], 1)
        assert any(dirsrv._parse_varints(x).get(1) == 40001
                   for x in stage_obt), stage_obt
        assert dirsrv.player.lottery_tickets() == tickets_before_stage + 1
        # Season day task pass response.
        cli.send(7803, 32, dirsrv.f_varint(1, 10001))
        assert dirsrv._parse_varints(cli.until(7804)).get(1) == 0
        cli.until(7406)
        # Battle-pass level reward claim (season 2 level 2 vip track = ticket).
        bp_before = dirsrv.player.lottery_tickets()
        cli.send(7403, 32, dirsrv.f_varint(1, 2)
                 + dirsrv.f_varint(2, 1))
        bpr = dirsrv._parse_varints(cli.until(7404))
        assert bpr.get(1) == 0 and bpr.get(2) == 2 and bpr.get(3) == 1, bpr
        bp_bag = cli.until(5052)
        bp_obt = submsgs(submsgs(bp_bag, 5)[0], 1)
        assert any(dirsrv._parse_varints(x).get(1) == 40001
                   for x in bp_obt), bp_obt
        assert dirsrv.player.lottery_tickets() == bp_before + 1
        # Replaying the same claim is idempotent (no extra ticket).
        cli.send(7403, 32, dirsrv.f_varint(1, 2)
                 + dirsrv.f_varint(2, 1))
        assert dirsrv._parse_varints(cli.until(7404)).get(1) == 0
        assert dirsrv.player.lottery_tickets() == bp_before + 1
        print("ok: events preview, novice tasks, seven-day stages, season pass/reward claim")

        # ---------- rankings ----------
        req = (dirsrv.f_varint(1, 1) + dirsrv.f_varint(2, 0)
               + dirsrv.f_varint(3, 1) + dirsrv.f_varint(4, 20)
               + dirsrv.f_varint(5, 2) + dirsrv.f_varint(6, 110100)
               + dirsrv.f_varint(7, 0))
        cli.send(11401, 33, req)
        rank = cli.until(11402)
        rkf = dirsrv._parse_varints(rank)
        assert rkf.get(1) == 0 and rkf.get(2) == 1
        assert rkf.get(9) == 100
        rows = submsgs(rank, 10)
        assert len(rows) == 20, len(rows)
        first_row = submsgs(rows[0], 11)
        assert first_row and dirsrv._parse_varints(first_row[0]).get(1) > 0
        assert submsgs(rank, 11), "self_rank missing"
        cli.send(11408, 34, dirsrv.f_varint(1, 1)
                 + dirsrv.f_varint(2, 0))
        fr = cli.until(11409)
        assert dirsrv._parse_varints(fr).get(1) == 0
        assert dirsrv._parse_varints(fr).get(2) == 1
        assert submsgs(fr, 3) and submsgs(fr, 4)
        cli.send(11413, 35, dirsrv.f_varint(1, 1)
                 + dirsrv.f_str(6, "Aster"))
        sr = cli.until(11414)
        assert dirsrv._parse_varints(sr).get(1) == 0 and submsgs(sr, 8)
        cli.send(11404, 36)
        cc = dirsrv._parse_varints(cli.until(11405))
        assert cc.get(1) == 0 and cc.get(2) == 110100
        cli.send(11406, 37, dirsrv.f_varint(1, 110100)
                 + dirsrv.f_str(2, "CN") + dirsrv.f_varint(3, 1))
        sc = dirsrv._parse_varints(cli.until(11407))
        assert sc.get(1) == 0 and sc.get(2) == 1
        print("ok: rankings rows/self/friend/search/city")

        # ---------- badge / role proficiency ----------
        cli.send(3100, 38)
        pl = cli.until(3101)
        assert dirsrv._parse_varints(pl).get(1) == 0
        nodes = [dirsrv._parse_varints(x) for x in submsgs(pl, 2)]
        assert len(nodes) == len(u.ROLE_PROF_TASKS) // 6, len(nodes)
        cel = next(x for x in nodes if x.get(1) == 146)
        assert cel.get(2) == 300 and cel.get(3) == 5, cel
        cli.send(7801, 39, dirsrv.f_varint(1, 914601))
        pr = cli.until(7802)
        pf = dirsrv._parse_varints(pr)
        assert pf.get(1) == 0 and pf.get(3) == 914601, pf
        cli.until(7406)
        pn = cli.until(3102)
        cel_after = next(dirsrv._parse_varints(x) for x in submsgs(pn, 1)
                         if dirsrv._parse_varints(x).get(1) == 146)
        assert cel_after.get(2) == 350, cel_after
        print("ok: badge print list + proficiency task claim/update")

        # ---------- inventory item actions ----------
        # 5,000 EXP Card use: consumes 2 cards, adds 10,000 account EXP.
        exp_before = dirsrv.player_exp_value()
        cli.send(5053, 40, dirsrv.f_varint(1, 10203)
                 + dirsrv.f_varint(2, 10203) + dirsrv.f_varint(3, 2))
        ir = dirsrv._parse_varints(cli.until(5054))
        assert ir.get(1) == 0 and ir.get(4) == 10203 and ir.get(5) == 2, ir
        exp_bag = cli.until(5052)
        exp_item = dirsrv._parse_varints(submsgs(exp_bag, 1)[0])
        assert exp_item.get(3) == 10203 and exp_item.get(4) == 9998, exp_item
        exp_attr = cli.until(6200)
        assert dirsrv.player_exp_value() == exp_before + 10000
        # Profile (career_info) uses the same dynamic level/exp as the lobby.
        cli.send(6800, 204)
        profile = cli.until(6801)
        pci = submsgs(profile, 2)[0]
        pcp = dirsrv._parse_varints(submsgs(pci, 1)[0])
        assert pcp.get(5) == dirsrv.player_exp_value(), pcp
        assert pcp.get(6) == dirsrv.player_level_value(), pcp
        # Dimension Gift Box use: consumes one box and grants reward items.
        cli.send(5053, 41, dirsrv.f_varint(1, 22001)
                 + dirsrv.f_varint(2, 22001) + dirsrv.f_varint(3, 1))
        box_res = dirsrv._parse_varints(cli.until(5054))
        assert box_res.get(1) == 0 and box_res.get(4) == 22001, box_res
        box_bag = cli.until(5052)
        box_items = {dirsrv._parse_varints(x).get(3):
                     dirsrv._parse_varints(x).get(4)
                     for x in submsgs(box_bag, 1)}
        # 80103 above granted +1 box (10000 -> 10001), using one -> 10000.
        assert box_items.get(22001) == 10000, box_items
        box_obt = submsgs(submsgs(box_bag, 5)[0], 1)
        assert box_obt, "gift box did not yield obtain_list rewards"
        # Gameplay items persist in player_state.
        assert dirsrv.bag_item_count(10203) == 9998
        assert dirsrv.bag_item_count(22001) == 10000
        # Sell one item -> Bablo Crystals (currency type 3 / attr 5)
        # credited, Dream Tokens unchanged, bag count decremented.
        sell_before = dirsrv.currency_balance(5)
        dream_before = dirsrv.currency_balance(9)
        cli.send(5055, 42, dirsrv.f_varint(1, 10204)
                 + dirsrv.f_varint(2, 1))
        sell = dirsrv._parse_varints(cli.until(5066))
        assert sell.get(1) == 0 and sell.get(4) == 3 and sell.get(5) > 0, sell
        sell_bag = cli.until(5052)
        sell_item = dirsrv._parse_varints(submsgs(sell_bag, 1)[0])
        assert sell_item.get(3) == 10204 and sell_item.get(4) == 9999, sell_item
        cli.until(6200)
        assert dirsrv.currency_balance(5) == sell_before + sell.get(5)
        assert dirsrv.currency_balance(9) == dream_before
        # Optional/self-select gift box consumes one box and grants pick.
        dirsrv.bag_set_count(25001, 2)
        cli.send(5071, 43, dirsrv.f_varint(1, 25001)
                 + dirsrv.f_varint(2, 1) + dirsrv.f_varint(3, 1))
        og_res = dirsrv._parse_varints(cli.until(5072))
        assert og_res.get(1) == 0 and og_res.get(2) == 25001, og_res
        og_bag = cli.until(5052)
        og_items = {dirsrv._parse_varints(x).get(3):
                    dirsrv._parse_varints(x).get(4)
                    for x in submsgs(og_bag, 1)}
        assert og_items.get(25001) == 1, og_items
        assert dirsrv.bag_item_count(25001) == 1
        print("ok: inventory item use/effects, sell and optional gift")

        # ---------- persistence across reconnect ----------
        sock.close()
        sock = socket.create_connection(("127.0.0.1", port), timeout=2.0)
        cli = Client(sock)
        login(cli, 0)
        pushes2 = cli.collect_login_push({2062, 11211, 11350, 7406, 11528},
                                         timeout=8)
        sync2 = {}
        for raw in submsgs(pushes2[2062], 1):
            f = dirsrv._parse_varints(raw)
            sync2[f.get(1)] = f.get(2)
        assert sync2.get(0) == 1 and sync2.get(495) == 1, sync2
        mails2 = [dirsrv._parse_varints(x) for x in submsgs(pushes2[11211], 1)]
        assert all(m.get(1) != second_mid for m in mails2)
        first_now = next(m for m in mails2 if m.get(1) == first_mid)
        assert first_now.get(12) == 1 and first_now.get(13) == 1
        # Birthday persisted into career profile.
        cli.send(6800, 1)
        career = cli.until(6801)
        ci = submsgs(career, 2)[0]
        cp = dirsrv._parse_varints(submsgs(ci, 1)[0])
        assert cp.get(14) == 704, cp
        assert cp.get(5) == dirsrv.player_exp_value(), cp
        assert cp.get(6) == dirsrv.player_level_value(), cp
        # Chat persisted across reconnect (history query sees own old msg).
        cli.send(11359, 2, dirsrv.f_varint(1, dirsrv.CHAT_DEFAULT_WORLD))
        hist = cli.until(11360)
        msgs = [dirsrv.pb_str(x, 2) for x in submsgs(hist, 2)]
        assert "hello world from test" in msgs, msgs
        # Store bought count persisted.
        assert player_state.section("store")["bought"]["20004"] == 1
        # Task/proficiency persisted.
        tstate = player_state.section("tasks")
        assert tstate["main"]["70001"]["state"] == 5
        pstate = player_state.section("proficiency")["roles"]["146"]
        assert pstate["exp"] == 350, pstate
        assert dirsrv.bag_item_count(10203) == 9998
        assert dirsrv.bag_item_count(22001) == 10000
        assert dirsrv.bag_item_count(10001) == 10001
        print("ok: all new state survives reconnect/restart")
        print("PASS")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
