#!/usr/bin/env python3
"""UDP collector for PCAPdroid UDP exporter. Writes raw datagrams to a file."""
import socket
import sys
import os

port = int(sys.argv[1]) if len(sys.argv) > 1 else 5123
out = sys.argv[2] if len(sys.argv) > 2 else "/tmp/udpcap.bin"

s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("0.0.0.0", port))
f = open(out, "wb")
print("listening udp/%d -> %s" % (port, out), flush=True)
while True:
    data, addr = s.recvfrom(65535)
    f.write(data)
    f.flush()
