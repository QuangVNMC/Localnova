#!/usr/bin/env python3
"""UDP 8700 probe: hexdump every datagram the game sends, log to file.
Run as root on the device (Termux python). With iptables redirecting
udp dpt:8700 -> 8700, the game's dir-server packets land here.
Usage: udp_probe.py <logfile> [--echo]
--echo: send the datagram back to the sender (test loopback).
"""
import socket
import sys
import time

LOG = sys.argv[1]
ECHO = '--echo' in sys.argv

log = open(LOG, 'a', buffering=1)
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(('0.0.0.0', 8700))
log.write('%s udp probe up\n' % time.strftime('%H:%M:%S'))
while True:
    d, a = s.recvfrom(65535)
    log.write('%s %s:%d len=%d\n%s\n' % (
        time.strftime('%H:%M:%S'), a[0], a[1], len(d), d.hex()))
    if ECHO:
        try:
            s.sendto(d, a)
        except Exception as e:
            log.write('echo err %r\n' % (e,))
