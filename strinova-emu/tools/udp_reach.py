#!/usr/bin/env python3
"""Send a payload to host:port over UDP and print any reply (hex)."""
import socket, sys

host = sys.argv[1]
port = int(sys.argv[2])
hexpayload = sys.argv[3] if len(sys.argv) > 3 else '00'
timeout = float(sys.argv[4]) if len(sys.argv) > 4 else 4.0

p = bytes.fromhex(hexpayload)
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.settimeout(timeout)
print('TX %d bytes -> %s:%d' % (len(p), host, port))
s.sendto(p, (host, port))
try:
    d, a = s.recvfrom(65535)
    print('RX %d bytes from %s:%d' % (len(d), a[0], a[1]))
    print(d.hex())
except Exception as e:
    print('ERR', type(e).__name__, e)
