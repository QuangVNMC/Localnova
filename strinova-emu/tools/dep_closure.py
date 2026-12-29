#!/usr/bin/env python3
"""Resolve which packages an asset needs, restricted to ones the device lacks.

Walks /Game/... package paths found in an asset's name table (uasset and uexp
share the table), maps them to PM/Content/..., and recurses into any that are
missing from the installed content but available in a donor tree.

Usage: dep_closure.py <device-content-dir> <donor-dir> <seed-asset>...
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from uasset_dump import parse_header, read_names  # noqa: E402


def pkg_refs(path):
    d = open(path, "rb").read()
    try:
        ue4, count, off = parse_header(d)
        names, _ = read_names(d, count, off)
    except Exception:
        return []
    out = []
    for s, _ in names:
        s = s.rstrip("\x00")
        if not s.startswith("/Game/"):
            continue
        # object paths like /Game/X/Y.Y_C also start with /Game/; keep packages only
        if "." in s:
            continue
        out.append(s)
    return out


def to_rel(game_path):
    return "PM/Content/" + game_path[len("/Game/"):]


def find_in(root, rel):
    for ext in (".uasset",):
        p = os.path.join(root, rel + ext)
        if os.path.exists(p):
            return p
    # donor dirs are per-pak: search one level down
    for d in sorted(os.listdir(root)):
        p = os.path.join(root, d, rel + ".uasset")
        if os.path.exists(p):
            return p
    return None


def main():
    device, donor, seeds = sys.argv[1], sys.argv[2], sys.argv[3:]
    ship = {}
    seen = set()
    queue = list(seeds)

    while queue:
        p = queue.pop()
        if p in seen:
            continue
        seen.add(p)
        for g in pkg_refs(p):
            rel = to_rel(g)
            if rel in ship or rel in seen:
                continue
            if find_in(device, rel):
                continue
            dp = find_in(donor, rel)
            if dp:
                ship[rel] = dp
                queue.append(dp)
            else:
                print("UNRESOLVED %s (in %s)" % (rel, os.path.relpath(p, donor)))

    for rel, p in sorted(ship.items()):
        print("SHIP %s  <- %s" % (rel, os.path.relpath(p, donor)))
    print("\n%d package(s) to ship" % len(ship))


if __name__ == "__main__":
    main()
