#!/usr/bin/env python3
"""Parse Lua 5.4 bytecode, find a function proto by line range, and patch its code.

Usage:
  python3 lua54_patch.py inspect <file>
  python3 lua54_patch.py patch <src> <dst> <linedefined> <word_index> <word_hex> [...]
"""
import sys, struct

class R:
    def __init__(self, d):
        self.d = d
        self.p = 0
    def u8(self):
        b = self.d[self.p]; self.p += 1; return b
    def u(self):
        x = 0
        while True:
            b = self.u8()
            x = (x << 7) | (b & 0x7f)
            if b & 0x80:
                return x
    def string(self):
        n = self.u()
        if n == 0:
            return None
        s = self.d[self.p:self.p+n-1]
        self.p += n - 1
        return s
    def integer(self):
        v = int.from_bytes(self.d[self.p:self.p+8], 'little', signed=True)
        self.p += 8
        return v
    def number(self):
        v = struct.unpack('<d', self.d[self.p:self.p+8])[0]
        self.p += 8
        return v

class Proto:
    def __init__(self):
        self.source = None
        self.linedefined = 0
        self.lastlinedefined = 0
        self.numparams = 0
        self.is_vararg = 0
        self.maxstack = 0
        self.code_off = 0
        self.code = []
        self.protos = []

def parse_proto(r, psource=None, path='0'):
    p = Proto()
    p.source = r.string() or psource
    p.linedefined = r.u()
    p.lastlinedefined = r.u()
    p.numparams = r.u8()
    p.is_vararg = r.u8()
    p.maxstack = r.u8()
    n = r.u()
    p.code_off = r.p
    p.code = [int.from_bytes(r.d[r.p+4*i:r.p+4*i+4], 'little') for i in range(n)]
    r.p += 4*n
    nconst = r.u()
    for _ in range(nconst):
        t = r.u8()
        if t in (0, 1, 17):
            pass
        elif t == 3:
            r.integer()
        elif t == 19:
            r.number()
        elif t in (4, 20):
            r.string()
        else:
            raise RuntimeError('unknown const tag %d at %x' % (t, r.p))
    nup = r.u()
    for _ in range(nup):
        r.u8(); r.u8(); r.u8()
    nproto = r.u()
    for i in range(nproto):
        p.protos.append(parse_proto(r, p.source, path + '.' + str(i)))
    nline = r.u()
    r.p += nline
    nabs = r.u()
    for _ in range(nabs):
        r.u(); r.u()
    nloc = r.u()
    for _ in range(nloc):
        r.string(); r.u(); r.u()
    nupnames = r.u()
    for _ in range(nupnames):
        r.string()
    return p

def parse_file(data):
    r = R(data)
    assert data[0:4] == b'\x1bLua', 'not Lua bytecode'
    # header: sig 4, version 1, format 1, LUAC_DATA 6, sizes 3, int 8, num 8
    r.p = 4 + 1 + 1 + 6 + 3 + 8 + 8
    r.u8()  # nupvalues
    return parse_proto(r)

def walk(p, depth=0):
    yield p, depth
    for c in p.protos:
        yield from walk(c, depth + 1)

def inspect(path):
    data = open(path, 'rb').read()
    p = parse_file(data)
    for q, d in walk(p):
        words = ' '.join('%08x' % w for w in q.code[:8])
        print('%s%s lines %d-%d code@%x n=%d params=%d maxstack=%d first=%s' % (
            '  '*d, 'PROTO', q.linedefined, q.lastlinedefined, q.code_off, len(q.code),
            q.numparams, q.maxstack, words))

def patch(src, dst, line, word_index, word_hex):
    data = bytearray(open(src, 'rb').read())
    p = parse_file(data)
    target = None
    for q, _ in walk(p):
        if q.linedefined == line:
            target = q
            break
    if target is None:
        raise SystemExit('no proto with linedefined %d' % line)
    off = target.code_off + 4 * word_index
    old = int.from_bytes(data[off:off+4], 'little')
    new = int(word_hex, 16)
    data[off:off+4] = struct.pack('<I', new)
    open(dst, 'wb').write(data)
    print('proto lines %d-%d code@%x n=%d; word[%d] @%x: %08x -> %08x' % (
        target.linedefined, target.lastlinedefined, target.code_off,
        len(target.code), word_index, off, old, new))

if __name__ == '__main__':
    if sys.argv[1] == 'inspect':
        inspect(sys.argv[2])
    elif sys.argv[1] == 'patch':
        if len(sys.argv) < 6 or (len(sys.argv) - 5) % 2:
            raise SystemExit('usage: patch src dst line wordidx wordhex [wordidx wordhex ...]')
        src, dst, line = sys.argv[2], sys.argv[3], int(sys.argv[4])
        pairs = sys.argv[5:]
        # apply all patches in one pass
        data = bytearray(open(src, 'rb').read())
        p = parse_file(data)
        target = None
        for q, _ in walk(p):
            if q.linedefined == line:
                target = q
                break
        if target is None:
            raise SystemExit('no proto with linedefined %d' % line)
        for i in range(0, len(pairs), 2):
            wi = int(pairs[i]); wh = pairs[i+1]
            off = target.code_off + 4 * wi
            old = int.from_bytes(data[off:off+4], 'little')
            new = int(wh, 16)
            data[off:off+4] = struct.pack('<I', new)
            print('word[%d] @%x: %08x -> %08x' % (wi, off, old, new))
        open(dst, 'wb').write(data)
    else:
        raise SystemExit('usage: inspect|patch')
