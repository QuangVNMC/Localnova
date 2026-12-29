#!/usr/bin/env python3
"""Minimal UE4 .uasset header/name-table/import parser (read-only).

Usage: uasset_dump.py <file.uasset>

Importable helpers: parse_header(), read_names(), read_imports().
"""
import struct
import sys

MAGIC = 0x9E2A83C1


def i32(d, p):
    return struct.unpack_from("<i", d, p)[0]


def read_fstr(d, p):
    """Return (string, new_offset)."""
    n = i32(d, p)
    p += 4
    if n == 0:
        return "", p
    if n < 0:
        raw = d[p:p + (-n) * 2]
        return raw.decode("utf-16-le", "replace").rstrip("\x00"), p + (-n) * 2
    raw = d[p:p + n]
    return raw.decode("utf-8", "replace").rstrip("\x00"), p + n


def parse_header(d):
    """Return (ue4_version, name_count, name_offset)."""
    p = 4 + 4 + 4
    ue4 = i32(d, p)
    p += 4 + 4
    ncustom = i32(d, p)
    p += 4 + ncustom * 20
    p += 4                      # total header size
    _, p = read_fstr(d, p)      # folder name
    p += 4                      # package flags
    name_count = i32(d, p)
    p += 4
    name_offset = i32(d, p)
    return ue4, name_count, name_offset


def read_names(d, name_count, name_offset):
    """Return ([(name, 4-byte tail)], end_offset)."""
    names = []
    p = name_offset
    for _ in range(name_count):
        s, p = read_fstr(d, p)
        tail = d[p:p + 4]
        p += 4
        names.append((s, tail))
    return names, p


def import_table_pos(d, ue4):
    """Return (import_count, import_offset)."""
    p = 4 + 4 + 4 + 4 + 4
    ncustom = i32(d, p)
    p += 4 + ncustom * 20
    p += 4
    _, p = read_fstr(d, p)      # folder name
    p += 4                      # package flags
    p += 8                      # name count + offset
    if ue4 >= 516:
        _, p = read_fstr(d, p)  # localisation id
    p += 8                      # gatherable count + offset
    p += 8                      # export count + offset
    return i32(d, p), i32(d, p + 4)


def read_imports(d, ue4, count, offset, names):
    out = []
    p = offset
    for _ in range(count):
        cp = (i32(d, p), i32(d, p + 4))
        cn = (i32(d, p + 8), i32(d, p + 12))
        outer = i32(d, p + 16)
        on = (i32(d, p + 20), i32(d, p + 24))
        p += 28 + (8 if ue4 >= 508 else 0)
        out.append((names[cp[0]], names[cn[0]], outer, names[on[0]]))
    return out


def main(path):
    d = open(path, "rb").read()
    tag = struct.unpack_from("<I", d, 0)[0]
    if tag != MAGIC:
        sys.exit("not a UE4 package (tag=0x%08x)" % tag)
    ue4, name_count, name_offset = parse_header(d)
    import_count, import_offset = import_table_pos(d, ue4)

    names, names_end = read_names(d, name_count, name_offset)
    names_s = [n for n, _ in names]

    print("tag=0x%08x ue4=%d names=%d@%d imports=%d@%d (names end %d)"
          % (tag, ue4, name_count, name_offset, import_count, import_offset, names_end))
    print("\n--- names ---")
    for i, s in enumerate(names_s):
        print("%3d  %s" % (i, s))
    print("\n--- imports (offset %d) ---" % import_offset)
    for i, (cp, cn, outer, on) in enumerate(
            read_imports(d, ue4, import_count, import_offset, names_s)):
        print("import[%d] classPkg=%s class=%s outer=%d obj=%s"
              % (i, cp, cn, outer, on))


if __name__ == "__main__":
    main(sys.argv[1])
