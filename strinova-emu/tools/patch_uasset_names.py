#!/usr/bin/env python3
"""Rewrite FName strings inside a cooked UE4 .uasset name table.

Why: some 0.1.2.x assets derive from native classes that do not exist in the
0.1.1.11 libUE4.so.  A .uasset only stores those class names as strings in its
name table, referenced by index, so replacing the string in place (with one
that is the same length or shorter) repoints the asset at an existing native
class without disturbing any offsets or name indices.

Usage:
  patch_uasset_names.py <in.uasset> <out.uasset> OldName=NewName [OldName=NewName ...]
"""
import struct
import sys


def read_i32(d, p):
    return struct.unpack_from("<i", d, p)[0]


def parse_header(d):
    p = 0
    p += 4          # tag
    p += 4          # legacy file version
    p += 4          # legacy UE3 version
    ue4 = read_i32(d, p)
    p += 4
    p += 4          # ue4 version license
    ncustom = read_i32(d, p)
    p += 4
    p += ncustom * 20
    p += 4          # total header size
    n = read_i32(d, p)
    p += 4
    p += (n if n >= 0 else -n * 2)   # folder name
    p += 4          # package flags
    name_count = read_i32(d, p)
    p += 4
    name_offset = read_i32(d, p)
    p += 4
    return ue4, name_count, name_offset


def read_names(d, name_count, name_offset):
    names = []
    p = name_offset
    for _ in range(name_count):
        n = read_i32(d, p)
        p += 4
        if n == 0:
            s = ""
        elif n < 0:
            s = d[p:p + (-n) * 2].decode("utf-16-le")
            p += (-n) * 2
        else:
            s = d[p:p + n].decode("utf-8")
            p += n
        tail = d[p:p + 4]
        p += 4
        names.append((s, tail))
    return names, p


def encode_name(s):
    body = s.encode("utf-8") + b"\x00"
    return struct.pack("<i", len(body)) + body


def main():
    src, dst = sys.argv[1], sys.argv[2]
    mapping = {}
    for arg in sys.argv[3:]:
        old, new = arg.split("=", 1)
        mapping[old] = new

    d = bytearray(open(src, "rb").read())
    ue4, name_count, name_offset = parse_header(d)
    names, end = read_names(d, name_count, name_offset)

    changed = 0
    blob = bytearray()
    for s, tail in names:
        key = s.rstrip("\x00")
        if key in mapping:
            blob += encode_name(mapping[key])
            changed += 1
        else:
            blob += encode_name(key)
        blob += tail

    if changed == 0:
        sys.exit("no names replaced (nothing matched)")
    if name_offset + len(blob) > end:
        sys.exit("patched name table does not fit (%d > %d free)"
                 % (name_offset + len(blob), end))

    d[name_offset:name_offset + len(blob)] = blob
    d[name_offset + len(blob):end] = b"\x00" * (end - (name_offset + len(blob)))
    open(dst, "wb").write(d)
    print("replaced %d name(s); name table %d -> %d bytes (%d spare)"
          % (changed, end - name_offset, len(blob), end - name_offset - len(blob)))


if __name__ == "__main__":
    main()
