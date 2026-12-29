#!/usr/bin/env python3
"""Tconnd UDP 8700 server — responds to the game's handshake with the
captured real-server reply, updating the timestamp field. Then logs whatever
the client sends next (the data-channel protocol).

Usage: tconnd_server.py <logfile> [reply_bin]
"""
import socket
import sys
import struct
import time

LOG = sys.argv[1]
REPLY_FILE = sys.argv[2] if len(sys.argv) > 2 else '/data/local/tmp/reply.bin'

log = open(LOG, 'a', buffering=1)

# Load the captured real-server reply (602 bytes)
reply_template = open(REPLY_FILE, 'rb').read()
log.write('%s tconnd_server up, reply template %d bytes\n'
          % (time.strftime('%H:%M:%S'), len(reply_template)))

s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(('0.0.0.0', 8700))

# Track client addr for the data channel
client_addr = None

while True:
    d, a = s.recvfrom(65535)
    ts = time.strftime('%H:%M:%S')
    log.write('%s RX %s:%d len=%d\n%s\n' % (ts, a[0], a[1], len(d), d.hex()))

    if d[0:2] == b'uu' and len(d) > 100:
        # Handshake request: parse the nonce from [110:114]
        nonce = d[110:114]
        log.write('%s HANDSHAKE nonce=%s\n' % (ts, nonce.hex()))

        # Build the response: use the template, update the nonce
        resp = bytearray(reply_template)
        # The reply's nonce is at [539:543] — update it to the request's nonce + 1
        # (the real server's nonce = request nonce + delta, both timestamps)
        req_nonce = struct.unpack('>I', nonce)[0]
        resp_nonce = req_nonce + 100  # arbitrary delta like the real server
        resp[539:543] = struct.pack('>I', resp_nonce)

        s.sendto(bytes(resp), a)
        log.write('%s TX handshake reply %d bytes (nonce %08x -> %08x)\n'
                  % (ts, len(resp), req_nonce, resp_nonce))
        client_addr = a
    else:
        # Post-handshake data channel packets
        log.write('%s DATA-CHANNEL packet (unknown protocol)\n' % ts)
        client_addr = a
