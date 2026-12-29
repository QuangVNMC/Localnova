#!/usr/bin/env python3
"""Local Tconnd UDP-8700 responder for offline Strinova.

Replays the captured 602-byte gcloud handshake reply (tools/tconnd_reply.bin),
echoing the client's request nonce (request bytes 110:114 -> reply 539:543)
and echoes 79-byte keepalive packets.

Usage: tconnd_srv.py [listener_port] [reply_template] [logfile]
"""
import os
import socket
import sys
import time

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8700
HERE = os.path.dirname(os.path.abspath(__file__))
TPL_PATH = sys.argv[2] if len(sys.argv) > 2 else '/data/local/tmp/tconnd_reply.bin'
LOG = sys.argv[3] if len(sys.argv) > 3 else '/data/data/com.termux/files/home/strinova/tconnd.log'

logf = open(LOG, 'a', buffering=1)


def log(msg):
    logf.write('%s %s\n' % (time.strftime('%H:%M:%S'), msg))


def main():
    tpl = bytearray(open(TPL_PATH, 'rb').read())
    log('tconnd_srv up %d template=%d bytes' % (PORT, len(tpl)))
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(('0.0.0.0', PORT))
    while True:
        d, a = s.recvfrom(65535)
        log('RX %s:%d len=%d %s' % (a[0], a[1], len(d), d[:32].hex()))
        if d[:2] == b'uu' and len(d) > 120:
            resp = bytearray(tpl)
            if len(resp) >= 543 and len(d) >= 114:
                resp[539:543] = d[110:114]
            s.sendto(bytes(resp), a)
            log('TX handshake reply %d bytes nonce=%s' %
                (len(resp), resp[539:543].hex()))
        elif d[:2] == b'uu':
            # keepalive / ping: echo
            s.sendto(d, a)
            log('TX echo %d bytes' % len(d))
        else:
            log('RX unknown ignored')


if __name__ == '__main__':
    main()
