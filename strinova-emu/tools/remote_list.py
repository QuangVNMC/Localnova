#!/usr/bin/env python3
"""List a pak that lives on the Android device without pulling the whole file.

UE4 pak files keep the index at the tail, so we fetch only the footer + index
and rebuild a sparse local file of the original size.  `repak list` only reads
the index, so it works on the sparse copy.

Usage: remote_list.py <device-pak-path> [<local-out.pak>]
Prints the entry list on stdout.
"""
import os
import struct
import subprocess
import sys
import tempfile

MAGIC = b"\xe1\x12\x6f\x5a"


def adb(args, **kw):
    return subprocess.run(["adb"] + args, **kw)


def dev_size(path):
    out = adb(["shell", "su -c 'stat -c %%s %s'" % path], capture_output=True, text=True).stdout
    return int(out.strip().splitlines()[-1])


def dev_read(path, offset, length):
    cmd = "su -c 'dd if=%s bs=1 skip=%d count=%d 2>/dev/null'" % (path, offset, length)
    return adb(["exec-out", "sh", "-c", cmd], capture_output=True).stdout


def main():
    path = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else None
    size = dev_size(path)

    tail_len = min(4096, size)
    tail = dev_read(path, size - tail_len, tail_len)
    pos = tail.rfind(MAGIC)
    if pos < 0:
        sys.exit("magic not found in tail")
    version = struct.unpack_from("<i", tail, pos + 4)[0]
    index_offset = struct.unpack_from("<q", tail, pos + 8)[0]
    index_size = struct.unpack_from("<q", tail, pos + 16)[0]
    print("version=%d index_offset=%d index_size=%d file_size=%d" % (version, index_offset, index_size, size),
          file=sys.stderr)

    need = size - index_offset
    region = dev_read(path, index_offset, need)
    if len(region) != need:
        sys.exit("short read: got %d want %d" % (len(region), need))

    if out is None:
        fd, out = tempfile.mkstemp(suffix=".pak")
        os.close(fd)
        tmp = True
    else:
        tmp = False

    with open(out, "wb") as f:
        f.truncate(size)
        f.seek(index_offset)
        f.write(region)

    r = subprocess.run(["/home/quang/Documents/PS/bin/repak", "-a",
                        "0x7456667CCC6BF87AAD3DAA2DDAC3B02564C5B9D74565BB36645C46AC210CDE40",
                        "list", out], capture_output=True, text=True)
    if r.returncode != 0:
        sys.stderr.write(r.stderr)
    sys.stdout.write(r.stdout)
    if tmp:
        os.unlink(out)


if __name__ == "__main__":
    main()
