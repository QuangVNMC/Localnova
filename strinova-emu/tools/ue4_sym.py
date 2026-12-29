#!/usr/bin/env python3
"""Locate function boundaries in a stripped aarch64 ELF via .eh_frame_hdr.

Usage:
  ue4_sym.py libUE4.so 0x63abe2c 0x6508578 ...

Prints, for each address, the containing FDE range [start,end) and the
nearest preceding exported dynamic symbol.
"""
import struct
import subprocess
import sys

def read_elf_sections(path):
    out = subprocess.check_output(["readelf", "-SW", path], text=True)
    secs = {}
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("["):
            continue
        try:
            rest = line.split("]", 1)[1].split()
        except IndexError:
            continue
        if len(rest) < 5:
            continue
        name = rest[0]
        try:
            addr = int(rest[2], 16)
            off = int(rest[3], 16)
            size = int(rest[4], 16)
        except ValueError:
            continue
        secs[name] = (addr, off, size)
    return secs

def cstr(data, off):
    end = data.find(b"\x00", off)
    if end < 0:
        end = off + 64
    return data[off:end]

def parse_eh_frame_hdr(path, secs):
    addr, off, size = secs[".eh_frame_hdr"]
    with open(path, "rb") as f:
        f.seek(off)
        data = f.read(size)
    if data[0] != 1:
        raise SystemExit("unexpected eh_frame_hdr version")
    ptr_enc, count_enc, table_enc = data[1], data[2], data[3]
    if count_enc != 0x03:
        raise SystemExit(f"unsupported count encoding {count_enc:#x}")
    count = struct.unpack_from("<I", data, 8)[0]
    # table entries are datarel sdata4 (0x3b) in practice
    entries = []
    p = 12  # 4-byte header + 4-byte eh_frame ptr + 4-byte count
    base = addr  # datarel base == eh_frame_hdr address
    for _ in range(count):
        start_rel, fde_rel = struct.unpack_from("<ii", data, p)
        p += 8
        entries.append((base + start_rel, base + fde_rel))
    return entries

def uleb(buf, i):
    r = 0
    s = 0
    while True:
        b = buf[i]
        i += 1
        r |= (b & 0x7f) << s
        if not (b & 0x80):
            return r, i
        s += 7


def read_encoded(buf, i, enc, base):
    fmt = enc & 0x0F
    if fmt == 0x00:      # absptr (8 on this target)
        val, ni = struct.unpack_from("<Q", buf, i)[0], i + 8
    elif fmt == 0x01:    # uleb128
        val, ni = uleb(buf, i)
    elif fmt == 0x02:
        val, ni = struct.unpack_from("<H", buf, i)[0], i + 2
    elif fmt == 0x03:
        val, ni = struct.unpack_from("<I", buf, i)[0], i + 4
    elif fmt == 0x04:
        val, ni = struct.unpack_from("<Q", buf, i)[0], i + 8
    elif fmt == 0x09:    # sleb128
        r = 0
        s = 0
        while True:
            b = buf[i]
            i += 1
            r |= (b & 0x7f) << s
            s += 7
            if not (b & 0x80):
                if b & 0x40:
                    r -= 1 << s
                break
        val, ni = r, i
    elif fmt == 0x0A:
        val, ni = struct.unpack_from("<h", buf, i)[0], i + 2
    elif fmt == 0x0B:
        val, ni = struct.unpack_from("<i", buf, i)[0], i + 4
    elif fmt == 0x0C:
        val, ni = struct.unpack_from("<q", buf, i)[0], i + 8
    else:
        raise ValueError(f"bad DW_EH_PE format {fmt:#x}")
    if enc & 0x10:       # pcrel: relative to address of the encoded field
        val += base
    return val, ni


def fde_ranges(path, secs, entries):
    """Decode each FDE's pc_begin/pc_range. FDE bodies live in .eh_frame."""
    eh_addr, off, size = secs[".eh_frame"]
    with open(path, "rb") as f:
        f.seek(off)
        eh = f.read(size)
    spans = []
    cie_cache = {}
    for _start, fde_addr in entries:
        # fde_addr is a VA; go to offset within .eh_frame
        o = fde_addr - eh_addr
        if o < 0 or o + 8 > len(eh):
            continue
        length = struct.unpack_from("<I", eh, o)[0]
        if length == 0:
            continue
        cie_ptr = struct.unpack_from("<i", eh, o + 4)[0]
        cie_off = o + 4 - cie_ptr  # pcrel to CIE
        if cie_off < 0 or cie_off + 8 > len(eh):
            continue
        if cie_off in cie_cache:
            enc = cie_cache[cie_off]
        else:
            cie_id = eh[cie_off + 4:cie_off + 8]
            if cie_id != b"\x00\x00\x00\x00":
                continue
            p = cie_off + 9
            aug = b""
            while eh[p] != 0:
                aug += eh[p:p + 1]
                p += 1
            p += 1
            _ca, p = uleb(eh, p)          # code alignment
            # data alignment is sleb128
            s = 0
            while True:
                b = eh[p]
                p += 1
                if not (b & 0x80):
                    break
            ret = eh[p]                    # version 1: ubyte
            p += 1
            if b"z" in aug:
                aug_len, p = uleb(eh, p)
                enc = 0x00
                if b"R" in aug:
                    enc = eh[p]
                p += aug_len
            else:
                enc = 0x00
            cie_cache[cie_off] = enc
        q = o + 8
        pc_begin, q = read_encoded(eh, q, enc, eh_addr + q)
        pc_range, q = read_encoded(eh, q, enc & 0x0F, 0)
        spans.append((pc_begin, pc_begin + pc_range))
    spans.sort()
    return spans

def main():
    path = sys.argv[1]
    pcs = [int(x, 16) for x in sys.argv[2:]]
    secs = read_elf_sections(path)
    entries = parse_eh_frame_hdr(path, secs)
    spans = fde_ranges(path, secs, entries)
    starts = [s for s, _ in spans]
    import bisect
    # dynamic symbol table for rough names
    dyn = subprocess.check_output(["nm", "-D", "--defined-only", "-n", path], text=True, errors="replace")
    dsyms = []
    for line in dyn.splitlines():
        parts = line.split()
        if len(parts) >= 3:
            try:
                dsyms.append((int(parts[0], 16), parts[2]))
            except ValueError:
                pass
    daddrs = [a for a, _ in dsyms]
    with open(path, "rb") as f:
        blob = f.read()
    for pc in pcs:
        i = bisect.bisect_right(starts, pc) - 1
        if i < 0:
            print(f"{pc:#x}: no FDE")
            continue
        s, e = spans[i]
        j = bisect.bisect_right(daddrs, pc) - 1
        near = dsyms[j] if j >= 0 else (0, "?")
        print(f"{pc:#x}: func {s:#x}..{e:#x} (size {e-s:#x}) nearest_export {near[1]}+{pc-near[0]:#x}")

if __name__ == "__main__":
    main()
