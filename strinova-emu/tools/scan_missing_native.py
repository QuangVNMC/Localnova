#!/usr/bin/env python3
"""Find cooked assets whose native parent class does not exist in libUE4.so.

A blueprint's parent class appears as an import of class `Class` from
`/Script/CoreUObject`, with the native class name as the object name and the
owning script package (`/Script/PMGame`, `/Script/Engine`, ...) as outer.
If that name is absent from the shipped binary, loading the asset aborts with
`Could not find SuperStruct ...`.

Usage: scan_missing_native.py <content-dir> <libUE4.so>
Prints one line per offending asset and a summary.
"""
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from uasset_dump import (import_table_pos, parse_header, read_imports,  # noqa: E402
                         read_names)


def build_native_set(so_path):
    """All identifier-like strings in the binary.

    The .so stores native class names as UTF-16LE, but a single stray byte
    desynchronises a whole-file decode, so decode at both alignments and also
    merge plain ASCII strings.
    """
    data = open(so_path, "rb").read()
    raw = set()
    for off in (0, 1):
        text = data[off:].decode("utf-16-le", "ignore")
        raw.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,60}", text))
    del data
    # The binary spells classes with their UE prefix (UCyCheckSupportUse);
    # a package import names the UObject, i.e. without it.
    names = set(raw)
    for n in raw:
        if len(n) > 2 and n[0] in "UAF":
            names.add(n[1:])
    return names


def scan(path, native):
    d = open(path, "rb").read()
    try:
        ue4, name_count, name_offset = parse_header(d)
        names, _ = read_names(d, name_count, name_offset)
        import_count, import_offset = import_table_pos(d, ue4)
    except Exception:
        return None
    if import_count <= 0:
        return None
    names = [n.rstrip("\x00") for n, _ in names]
    imports = read_imports(d, ue4, import_count, import_offset, names)

    for i, (cp, cn, outer, on) in enumerate(imports):
        if cn != "Class" or cp != "/Script/CoreUObject":
            continue
        if on.endswith("_C") or on.startswith("Default__"):
            continue
        if on not in native:
            return on
    return None


def main():
    root, so = sys.argv[1], sys.argv[2]
    native = build_native_set(so)
    print("native name pool: %d" % len(native))
    bad = 0
    total = 0
    for dirpath, _, files in os.walk(root):
        for f in files:
            if not f.endswith(".uasset"):
                continue
            total += 1
            p = os.path.join(dirpath, f)
            missing = scan(p, native)
            if missing:
                bad += 1
                print("MISSING %-40s %s" % (missing, os.path.relpath(p, root)))
    print("\nscanned %d uassets, %d with a missing native parent" % (total, bad))


if __name__ == "__main__":
    main()
