#!/usr/bin/env python3
"""On-device DNS logger / sinkhole proxy (Termux python, run as root).

Listens on 0.0.0.0:5353. iptables redirects the GAME's (uid 10030) udp/53
here; everything else (netd etc.) resolves directly.

SINKHOLE_FILE format, one entry per line:
  domain              -> answered with 127.0.0.1 (A) / empty AAAA
  domain=1.2.3.4      -> answered with that IPv4
Unknown names are forwarded to UPSTREAM_DNS with SO_MARK=FWMARK so Android
routes them over wlan. ".lan" search-domain suffixes are stripped before
matching. Queries are logged to LOGFILE.

Usage: dns_proxy.py <upstream_dns> <sinkhole_file> <logfile> [fwmark_hex]
"""
import socket
import sys
import threading
import time

UP = sys.argv[1]
SINK_FILE = sys.argv[2]
LOG = sys.argv[3]
FWMARK = int(sys.argv[4], 0) if len(sys.argv) > 4 else 0
LPORT = 5353


def load_sink():
    m = {}
    try:
        for l in open(SINK_FILE):
            l = l.strip()
            if not l or l.startswith('#'):
                continue
            try:
                if '=' in l:
                    d, ip = l.split('=', 1)
                    m[d.strip().lower()] = socket.inet_aton(ip.split()[0].strip())
                else:
                    d = l.strip().lower()
                    m.setdefault(d, socket.inet_aton('127.0.0.1'))
            except Exception:
                continue
    except Exception:
        pass
    return m


log = open(LOG, 'a', buffering=1)


def qname_of(pkt):
    i = 12
    labels = []
    while True:
        n = pkt[i]
        if n == 0:
            i += 1
            break
        labels.append(pkt[i + 1:i + 1 + n].decode('latin1'))
        i += 1 + n
    return '.'.join(labels), i + 4  # name end + qtype/qclass


def build_answer(data, qname, qend, raddr):
    tid = data[:2]
    qd = int.from_bytes(data[4:6], 'big')
    q = data[12:qend]
    qtype = int.from_bytes(data[qend - 4:qend - 2], 'big')
    if qtype == 28:  # AAAA: empty NOERROR so clients fall back to the A record
        hdr = tid + (0x8180).to_bytes(2, 'big') + data[4:6] + b'\x00\x00' + b'\x00\x00\x00\x00'
        return hdr + q
    hdr = tid + (0x8180).to_bytes(2, 'big') + data[4:6] + b'\x00\x01' + b'\x00\x00\x00\x00'
    return hdr + q + b'\xc0\x0c' + b'\x00\x01' + b'\x00\x01' + b'\x00\x00\x00\x3c' + b'\x00\x04' + raddr


def handle(data, addr, s):
    try:
        qname, qend = qname_of(data)
    except Exception:
        return
    log.write('%s Q %s\n' % (time.strftime('%H:%M:%S'), qname))
    m = load_sink()
    look = qname[:-4] if qname.endswith('.lan') else qname
    raddr = None
    for d, ip in m.items():
        if look == d or look.endswith('.' + d):
            raddr = ip
            break
    if raddr is not None:
        log.write('%s ANS %s -> %s\n' % (time.strftime('%H:%M:%S'), look, socket.inet_ntoa(raddr)))
        try:
            s.sendto(build_answer(data, qname, qend, raddr), addr)
        except Exception as e:
            log.write('ans err %r\n' % (e,))
        return
    # unknown name: forward to the router DNS with the wlan fwmark
    up = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        up.settimeout(4)
        up.connect((UP, 53))
        if FWMARK:
            up.setsockopt(socket.SOL_SOCKET, 36, FWMARK)  # SO_MARK: netId route
        up.send(data)
        r, _ = up.recvfrom(4096)
        s.sendto(r, addr)
        log.write('%s FWD %s\n' % (time.strftime('%H:%M:%S'), look))
    except Exception as e:
        log.write('%s FWD_ERR %s %r\n' % (time.strftime('%H:%M:%S'), look, e))


def main():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(('0.0.0.0', LPORT))
    log.write('%s dns_proxy up (static map mode), entries=%d\n'
              % (time.strftime('%H:%M:%S'), len(load_sink())))
    while True:
        d, a = s.recvfrom(4096)
        threading.Thread(target=handle, args=(d, a, s), daemon=True).start()


main()
