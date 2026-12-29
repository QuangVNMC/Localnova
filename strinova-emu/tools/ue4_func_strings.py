#!/usr/bin/env python3
"""Dump string literals referenced by an aarch64 function in a stripped ELF.

Usage: ue4_func_strings.py libUE4.so START END
"""
import re
import struct
import subprocess
import sys

INSN = re.compile(r"^\s*([0-9a-f]+):\s+[0-9a-f]+\s+(\S+)\s*(.*)$")


def readable(blob, va, size):
    if va < 0 or va + 2 > size:
        return None
    # UTF-16LE (UE TCHAR on Android)
    out = []
    i = va
    while i + 1 < size and len(out) < 200:
        ch = struct.unpack_from("<H", blob, i)[0]
        if ch == 0:
            break
        if ch < 0x20 or ch > 0x7E:
            out = None
            break
        out.append(chr(ch))
        i += 2
    if out and len(out) >= 3:
        return "utf16:" + "".join(out)
    # ASCII
    out = []
    i = va
    while i < size and len(out) < 300:
        ch = blob[i]
        if ch == 0:
            break
        if ch < 0x20 or ch > 0x7E:
            return None
        out.append(chr(ch))
        i += 1
    if len(out) >= 4:
        return "ascii:" + "".join(out)
    return None


def main():
    path, start, end = sys.argv[1], int(sys.argv[2], 0), int(sys.argv[3], 0)
    out = subprocess.check_output(
        ["llvm-objdump", "-d", "--arch-name=aarch64",
         f"--start-address={start}", f"--stop-address={end}", path],
        text=True, errors="replace")
    blob = open(path, "rb").read()
    pages = {}
    found = []
    for line in out.splitlines():
        m = INSN.match(line)
        if not m:
            continue
        addr = int(m.group(1), 16)
        op = m.group(2)
        ops = m.group(3).split("#")[0].strip()
        if op == "adrp":
            mm = re.match(r"x(\d+),\s*(0x[0-9a-fA-F]+)", m.group(3))
            if mm:
                pages[int(mm.group(1))] = int(mm.group(2), 16)
        elif op == "add":
            mm = re.match(r"x(\d+),\s*x(\d+),\s*#?(0x[0-9a-fA-F]+|\d+)", m.group(3))
            if mm:
                dst, src = int(mm.group(1)), int(mm.group(2))
                imm = int(mm.group(3), 0)
                if src in pages:
                    va = pages[src] + imm
                    s = readable(blob, va, len(blob))
                    if s:
                        found.append((addr, va, s))
        elif op == "ldr":
            mm = re.match(r"x(\d+),\s*\[x(\d+),\s*#?(0x[0-9a-fA-F]+|\d+)\]", m.group(3))
            if mm and int(mm.group(2)) in pages:
                va = pages[int(mm.group(2))] + int(mm.group(3), 0)
                # global pointer: value stored at va
                if va + 8 <= len(blob):
                    ptr = struct.unpack_from("<Q", blob, va)[0]
                    s = readable(blob, ptr, len(blob))
                    if s:
                        found.append((addr, ptr, s + f"  [global {va:#x}]"))
    seen = set()
    for addr, va, s in found:
        key = (va, s)
        if key in seen:
            continue
        seen.add(key)
        print(f"{addr:#x} -> {va:#x}  {s}")


if __name__ == "__main__":
    main()
