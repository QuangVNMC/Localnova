import socket, sys, time, os

LOG = sys.argv[1] if len(sys.argv) > 1 else '/data/data/com.termux/files/home/strinova/t_fwd.log'
UP = (sys.argv[2], int(sys.argv[3])) if len(sys.argv) > 3 else ('101.32.162.200', 8700)
FALLBACK = '/data/local/tmp/reply.bin'
CAPTURE = '/data/local/tmp/reply_captured.bin'
log = open(LOG, 'a', buffering=1)

def w(msg):
    log.write('%s %s\n' % (time.strftime('%H:%M:%S'), msg))

s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(('0.0.0.0', 8700))
u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
u.bind(('0.0.0.0', 0))
u.settimeout(2.0)
w('tconnd_fwd up -> %s:%d' % UP)

while True:
    d, a = s.recvfrom(65535)
    w('RX %s:%d len=%d %s' % (a[0], a[1], len(d), d[:48].hex()))
    if d[:2] == b'uu' and len(d) > 100:
        req_nonce = d[110:114]
        resp = None
        try:
            u.sendto(d, UP)
            r, rs = u.recvfrom(65535)
            w('REAL %s:%d len=%d %s' % (rs[0], rs[1], len(r), r[:48].hex()))
            try:
                open(CAPTURE, 'wb').write(r)
                w('saved capture %s' % CAPTURE)
            except Exception as e:
                w('capture save failed: %r' % (e,))
            resp = bytearray(r)
        except Exception as e:
            w('no real reply: %r' % (e,))
        if resp is None and os.path.exists(FALLBACK):
            try:
                resp = bytearray(open(FALLBACK, 'rb').read())
                w('using fallback %d bytes' % len(resp))
            except Exception as e:
                w('fallback read failed: %r' % (e,))
        if resp is not None:
            if len(resp) >= 543:
                resp[539:543] = req_nonce
            s.sendto(bytes(resp), a)
            w('TX %d bytes nonce=%s' % (len(resp), req_nonce.hex()))
        else:
            w('no reply available')
    elif d[:2] == b'uu':
        s.sendto(bytes(d), a)
        w('TX echo %d' % len(d))
    else:
        w('unknown packet, ignored')
