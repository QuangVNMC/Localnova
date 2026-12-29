#!/usr/bin/env python3
"""Reader/inspector for CalabiYau/Strinova .locres files (custom game container).

File layout (empirically derived from global-mobile and PC builds):

  [0x00..0x10)  16-byte constant block (byte-identical across every build and
                culture, incl. PC zh-Hans/en and mobile en) — copied verbatim
                when building new files; never modified.
  [0x10..0x26)  22-byte prologue (values vary per build; purpose unknown,
                not needed for reading).
  [0x26..)      Records: [u32 a][u32 b][u32 c][i32 len][FString bytes]
                Two record families share this shape:
                  * key records   (identifiers, 32-hex hashes)
                  * string records (translation texts, appear later)
                The `b` field of key records references string records.
                The exact section boundary engine-side is not fully reverse
                engineered; this tool extracts records best-effort and classifies
                them by content heuristics.

Usage:
  locres_tool.py stats   FILE              # counts + classification
  locres_tool.py keys    FILE OUT.txt      # dump all key-record strings
  locres_tool.py strings FILE OUT.txt      # dump all string-record texts
  locres_tool.py check   FILE KEYS.txt     # coverage: how many KEYS lines exist
"""
import json
import re
import struct
import sys

HEX32 = re.compile(r"^[0-9A-F]{32}$")


def read_records(d):
    """Yield (offset, a, b, c, text) with 3-u32 records; backtrack to 2-u32
    shape when a 3-u32 record would produce an insane length."""
    pos = 0x26
    out = []
    n = len(d)
    while pos + 16 <= n:
        a, b, c = struct.unpack_from("<III", d, pos)
        ok = False
        for skip, fields in ((12, 3), (8, 2)):
            p = pos + skip
            if p + 4 > n:
                continue
            (ln,) = struct.unpack_from("<i", d, p)
            if ln < 0 or ln > 20_000_000 or p + 4 + ln > n:
                continue
            s = d[p + 4 : p + 4 + ln]
            if ln > 0 and not _plausible(s):
                continue
            if fields == 3:
                out.append((pos, a, b, c, s))
            else:
                out.append((pos, 0, a, b, s))
            pos = p + 4 + ln
            ok = True
            break
        if not ok:
            break
    return out, pos


def _plausible(s):
    """FString sanity: NUL-terminated-ish, mostly printable."""
    if not s:
        return True
    if s[-1:] != b"\x00":
        return False
    body = s[:-1]
    if not body:
        return True
    printable = sum(1 for c in body if 32 <= c < 127 or c >= 0x80)
    return printable / len(body) > 0.7


def classify(recs):
    keys, strings = [], []
    for off, a, b, c, s in recs:
        t = s[:-1] if s.endswith(b"\x00") else s
        try:
            txt = t.decode("utf-8")
        except UnicodeDecodeError:
            strings.append((off, a, b, c, t))
            continue
        if HEX32.match(txt) or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,64}", txt):
            keys.append((off, a, b, c, txt))
        else:
            strings.append((off, a, b, c, txt))
    return keys, strings


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 1
    cmd, path = sys.argv[1], sys.argv[2]
    d = open(path, "rb").read()
    recs, end = read_records(d)
    keys, strings = classify(recs)
    if cmd == "stats":
        print(f"file            : {path} ({len(d)} bytes)")
        print(f"records parsed  : {len(recs)} (stopped at {end:#x})")
        print(f"key records     : {len(keys)}")
        print(f"string records  : {len(strings)}")
    elif cmd == "keys":
        with open(sys.argv[3], "w") as f:
            for _, _, _, _, k in keys:
                f.write(k + "\n")
        print(f"{len(keys)} keys -> {sys.argv[3]}")
    elif cmd == "strings":
        with open(sys.argv[3], "w") as f:
            for _, _, _, _, s in strings:
                f.write(s + "\n")
        print(f"{len(strings)} strings -> {sys.argv[3]}")
    elif cmd == "check":
        want = [l.strip() for l in open(sys.argv[3]) if l.strip()]
        have = {k for _, _, _, _, k in keys}
        have |= {s for _, _, _, _, s in strings}
        hit = [w for w in want if w in have]
        print(f"{len(hit)}/{len(want)} ({100 * len(hit) / max(1, len(want)):.1f}%) present")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
