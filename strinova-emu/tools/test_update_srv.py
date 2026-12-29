#!/usr/bin/env python3
"""Experimental local GCloud version-update TCP server (port 8085) for pristine 0.1.1.11.

Replays the captured server handshake (upd_s1.bin) and answers the version
request with the captured ResVersionUpdate protobuf where update_info.update_type
is cleared (0 = kUpdateTypeNot) so the client should not force an app update.
"""
import socket, sys, threading, time, os

TPL = sys.argv[1] if len(sys.argv) > 1 else '/data/local/tmp'
LOG = sys.argv[2] if len(sys.argv) > 2 else '/data/data/com.termux/files/home/strinova/upd.log'
log = open(LOG, 'a', buffering=1)
s1 = open(os.path.join(TPL, 'upd_s1.bin'), 'rb').read()
s3 = open(os.path.join(TPL, 'upd_s3.bin'), 'rb').read()
HDR = s3[:29]
TPL_PROTO = s3[29:]


def w(msg):
    log.write('%s %s\n' % (time.strftime('%H:%M:%S'), msg))


def rv(b, i):
    r = 0; s = 0
    while True:
        x = b[i]; i += 1
        r |= (x & 0x7f) << s
        if not (x & 0x80):
            return r, i
        s += 7


def enc_varint(v):
    out = bytearray()
    while True:
        b = v & 0x7f; v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b); return bytes(out)


def parse_fields(b):
    i = 0; out = []
    while i < len(b):
        start = i
        tag, i = rv(b, i); f = tag >> 3; wt = tag & 7
        if wt == 0:
            v, i = rv(b, i); val = v
        elif wt == 2:
            l, i = rv(b, i); val = b[i:i + l]; i += l
            if len(val) != l: raise ValueError('truncated')
        elif wt == 1:
            val = b[i:i + 8]; i += 8
        elif wt == 5:
            val = b[i:i + 4]; i += 4
        else:
            raise ValueError('wire %d' % wt)
        out.append((f, wt, val, b[start:i]))
    return out


def tag(f, wt):
    return enc_varint((f << 3) | wt)


def enc_field(f, wt, val):
    if wt == 0:
        return tag(f, wt) + enc_varint(val)
    if wt == 2:
        return tag(f, wt) + enc_varint(len(val)) + val
    return tag(f, wt) + val


def find_proto(pkt):
    """Locate the protobuf request inside a client packet."""
    # Candidate starts: scan; a valid request has field 1 wire 2 (comm) and 23-byte comm
    for off in range(16, min(len(pkt) - 2, 50)):
        try:
            fs = parse_fields(pkt[off:])
        except Exception:
            continue
        if not fs or fs[0][0] != 1 or fs[0][1] != 2:
            continue
        try:
            inner = parse_fields(fs[0][2])
        except Exception:
            continue
        vals = {f: v for f, wt, v, raw in inner if wt == 0}
        if len(inner) >= 3 and any(v == 26894530 for v in vals.values()):
            return off, fs
    return None, None


def build_puffer_response(req_pkt, off, fs):
    """Answer trpc.dmp.PufferUpdateService.PufferUpdateReq with PufferUpdateRsp."""
    comm = fs[0][2]
    cf = parse_fields(comm)
    vals = {f: v for f, wt, v, raw in cf if wt == 0}
    w('puffer req comm=%s' % {k: v for k, v in vals.items()})
    # UpdateInfo: url(1), md5(2), custom_str(3), desc(4), version(5), ...
    md5 = b'10482d4cf38739f9c59e823237340c4a'
    url = b'http://127.0.0.1:8086/puffer_res.eifs'
    ui = enc_field(1, 2, url) + enc_field(2, 2, md5) + enc_field(5, 0, 0x100010011)
    proto = enc_field(2, 2, comm) + enc_field(3, 2, ui) + enc_field(4, 2, b'download-7114-714-26894530-statefulset-1')
    hdr = bytearray(req_pkt[:29])
    hdr[3] = 0x01; hdr[4] = 0x40; hdr[5] = 0x02
    hdr[8:10] = (29).to_bytes(2, 'big')
    hdr[12:14] = len(proto).to_bytes(2, 'big')
    return bytes(hdr) + proto


def build_response(req_pkt, mode='nout'):
    off, fs = find_proto(req_pkt)
    if not fs:
        return None
    comm = fs[0][2]
    cf = parse_fields(comm)
    vals = {f: v for f, wt, v, raw in cf if wt == 0}
    if vals.get(6) is not None and vals.get(3) == 1002376:
        return build_puffer_response(req_pkt, off, fs)
    product_type = vals.get(3, 0)
    if product_type == 1:
        ver_str = b'0.1.1.11'
        ver_int = (1 << 32) | (1 << 16) | 11
    elif product_type == 2:
        ver_str = b'0.1.1.17'
        ver_int = (1 << 32) | (1 << 16) | 17
    else:
        ver_str = b'0.1.1.11'
        ver_int = (1 << 32) | (1 << 16) | 11
    w('build_response product_type=%d ver_str=%s' % (product_type, ver_str.decode()))
    tf = parse_fields(TPL_PROTO)
    new_fields = []
    for f, wt, val, raw in tf:
        if f == 2:
            new_fields.append((2, 2, comm))
        elif f == 3:
            ui = parse_fields(val)
            out_ui = []
            for f2, wt2, v2, raw2 in ui:
                if f2 == 2:
                    continue  # drop update_type -> default 0 (kUpdateTypeNot)
                if f2 == 1:
                    pi = parse_fields(v2)
                    out_pi = []
                    for p, pwt, pv, praw in pi:
                        if p == 1 and pwt == 0:
                            out_pi.append((p, pwt, ver_int))
                        elif pwt == 2:
                            out_pi.append((p, pwt, pv.replace(b'0.1.2.50', ver_str)))
                        else:
                            out_pi.append((p, pwt, pv))
                    v2 = b''.join(enc_field(a, b_, c) for a, b_, c in out_pi)
                out_ui.append((f2, wt2, v2))
            new_ui = b''.join(enc_field(a, b_, c) for a, b_, c in out_ui)
            new_fields.append((3, 2, new_ui))
        else:
            new_fields.append((f, wt, val))
    # The real no-update response carries src_attr (field 6: VersionAttr{normal=1})
    if not any(f == 6 for f, wt, val in new_fields):
        new_fields.append((6, 2, b'\x18\x01'))
    proto = b''.join(enc_field(a, b_, c) for a, b_, c in new_fields)
    # Header must correlate with this request (the second request flips byte 25).
    hdr = bytearray(req_pkt[:29])
    hdr[3] = 0x01
    hdr[4] = 0x40
    hdr[5] = 0x02
    hdr[8:10] = (29).to_bytes(2, 'big')
    hdr[12:14] = len(proto).to_bytes(2, 'big')
    return bytes(hdr) + proto


def fmt_addr(a):
    return '%s:%s' % (a[0], a[1])


def handle(c, a):
    w('CONN %s' % fmt_addr(a))
    buf = b''
    try:
        while True:
            d = c.recv(65536)
            if not d:
                break
            buf += d
            while len(buf) >= 14:
                total = int.from_bytes(buf[8:10], 'big') + int.from_bytes(buf[12:14], 'big')
                if total < 14:
                    w('BAD total %d hdr %s' % (total, buf[:16].hex()))
                    return
                if len(buf) < total:
                    break
                pkt = buf[:total]; buf = buf[total:]
                b3 = pkt[3]; b4 = pkt[4]; b5 = pkt[5]
                w('RX len=%d b3=%02x b4=%02x b5=%02x %s' % (len(pkt), b3, b4, b5, pkt.hex()))
                try: open('/data/local/tmp/upd_rx_frames.txt','a').write(pkt.hex()+'\n')
                except Exception: pass
                if b4 == 0x10:  # handshake
                    # optionally patch session id bytes? first try fixed replay
                    c.sendall(s1)
                    w('TX handshake replay %d' % len(s1))
                elif b4 == 0x40:  # version request
                    resp = build_response(pkt)
                    if resp is None:
                        w('cannot parse version request')
                    else:
                        c.sendall(resp)
                        w('TX version response len=%d %s' % (len(resp), resp.hex()))
                        try: open('/data/local/tmp/upd_tx_frames.txt','a').write(resp.hex()+'\n')
                        except Exception: pass
                elif b4 == 0x90:  # ping
                    resp = bytes([pkt[0], pkt[1], pkt[2], 1]) + pkt[4:]
                    c.sendall(resp)
                    w('TX pong %d' % len(resp))
                elif b4 == 0x50:
                    w('close-ish packet b4=50')
                else:
                    w('unknown cmd %02x' % b4)
    except Exception as e:
        w('ERR %r' % (e,))
    finally:
        try: c.close()
        except Exception: pass
        w('CLOSE %s' % fmt_addr(a))


s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
s.bind(('::', 8085))
s.listen(16)
w('update_srv up 8085')
while True:
    c, a = s.accept()
    threading.Thread(target=handle, args=(c, a), daemon=True).start()
