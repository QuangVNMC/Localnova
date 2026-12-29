#!/usr/bin/env python3
"""Rebuild an APK zip, replacing one entry, copying all other entries raw.

Usage: repack_raw.py <src.apk> <dst.apk> <entry-name> <replacement-file>

- Unchanged entries are copied byte-for-byte from their local header through
  their compressed data, so huge stored assets are never recompressed.
- The replacement entry is deflated fresh (method 8).
- Old v1 signature entries (META-INF/*.SF, *.RSA, *.DSA, *.EC, MANIFEST.MF)
  are dropped so the APK can be re-signed.
"""
import sys
import os
import struct
import zlib
import time

SRC, DST, REPL_NAME, REPL_PATH = sys.argv[1:5]


def dos_datetime(dt):
    y, mo, d, h, mi, s = dt
    if y < 1980:
        y = 1980
    dosdate = ((y - 1980) << 9) | (mo << 5) | d
    dostime = (h << 11) | (mi << 5) | (s // 2)
    return dostime, dosdate


def is_old_signature(name):
    up = name.upper()
    if up == "META-INF/MANIFEST.MF":
        return True
    if up.startswith("META-INF/") and up.rsplit(".", 1)[-1] in ("SF", "RSA", "DSA", "EC"):
        return True
    return False


def compress_to(path, out_path, chunk=1 << 20):
    crc = 0
    usize = 0
    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    with open(path, "rb") as f, open(out_path, "wb") as out:
        while True:
            b = f.read(chunk)
            if not b:
                break
            crc = zlib.crc32(b, crc) & 0xFFFFFFFF
            usize += len(b)
            out.write(co.compress(b))
        out.write(co.flush())
    csize = os.path.getsize(out_path)
    return crc, csize, usize


def store_copy(path, out_path, chunk=1 << 20):
    crc = 0
    usize = 0
    with open(path, "rb") as f, open(out_path, "wb") as out:
        while True:
            b = f.read(chunk)
            if not b:
                break
            crc = zlib.crc32(b, crc) & 0xFFFFFFFF
            usize += len(b)
            out.write(b)
    return crc, usize, usize


def main():
    import zipfile
    z = zipfile.ZipFile(SRC)
    infos = z.infolist()
    print("entries:", len(infos), flush=True)

    # Preserve the original entry's compression method for the replacement.
    rep_info = next(i for i in infos if i.filename == REPL_NAME)
    repl_method = rep_info.compress_type
    tmp = os.environ.get("PS_REPL_TMP", "/tmp/_repl.out")
    t0 = time.time()
    if repl_method == 0:
        crc, csize, usize = store_copy(REPL_PATH, tmp)
        print("stored replacement: %d bytes (crc %08x) in %.1fs" % (usize, crc, time.time() - t0), flush=True)
    else:
        crc, csize, usize = compress_to(REPL_PATH, tmp)
        print("compressed replacement: %d -> %d (crc %08x) in %.1fs" % (usize, csize, crc, time.time() - t0), flush=True)

    offsets = {}
    entry_count = 0
    with open(SRC, "rb") as fin, open(DST, "wb") as fout:
        copied = 0
        last_print = 0
        for info in infos:
            name = info.filename
            if is_old_signature(name):
                print("skip old signature entry:", name, flush=True)
                continue
            offsets[name] = fout.tell()
            entry_count += 1
            if name == REPL_NAME:
                dostime, dosdate = dos_datetime(info.date_time)
                nb = name.encode("utf-8")
                lh = struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, info.flag_bits & 0x800, repl_method,
                                 dostime, dosdate, crc, csize, usize, len(nb), 0) + nb
                fout.write(lh)
                with open(tmp, "rb") as t:
                    while True:
                        b = t.read(1 << 20)
                        if not b:
                            break
                        fout.write(b)
                print("replaced %s at offset %d" % (name, offsets[name]), flush=True)
                continue
            # raw copy local header + compressed data
            fin.seek(info.header_offset)
            lh = fin.read(30)
            if lh[:4] != b"PK\x03\x04":
                raise RuntimeError("bad local header for %s at %d" % (name, info.header_offset))
            fnlen, extralen = struct.unpack("<HH", lh[26:30])
            fout.write(lh)
            hdr_rest = fin.read(fnlen + extralen)
            fout.write(hdr_rest)
            remaining = info.compress_size
            while remaining > 0:
                b = fin.read(min(1 << 20, remaining))
                if not b:
                    raise RuntimeError("short read for %s" % name)
                fout.write(b)
                remaining -= len(b)
            copied += info.compress_size
            if copied - last_print > (128 << 20):
                last_print = copied
                print("copied %.0f MB" % (copied / (1 << 20)), flush=True)

        # Central directory
        cd_start = fout.tell()
        for info in infos:
            name = info.filename
            if is_old_signature(name):
                continue
            is_repl = name == REPL_NAME
            e_crc = crc if is_repl else info.CRC
            e_csize = csize if is_repl else info.compress_size
            e_usize = usize if is_repl else info.file_size
            method = info.compress_type
            flags = (info.flag_bits & 0x800) if is_repl else info.flag_bits
            nb = name.encode("utf-8")
            extra = b"" if is_repl else info.extra
            comment = info.comment or b""
            dostime, dosdate = dos_datetime(info.date_time)
            made_by = (info.create_system << 8) | info.create_version
            ch = struct.pack("<IHHHHHHIIIHHHHHII",
                             0x02014B50,
                             made_by,
                             info.extract_version,
                             flags,
                             method,
                             dostime, dosdate,
                             e_crc, e_csize, e_usize,
                             len(nb), len(extra), len(comment),
                             info.volume,
                             info.internal_attr,
                             info.external_attr,
                             offsets[name])
            fout.write(ch)
            fout.write(nb)
            fout.write(extra)
            fout.write(comment)
        cd_size = fout.tell() - cd_start
        eocd = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, entry_count, entry_count, cd_size, cd_start, 0)
        fout.write(eocd)
        print("central dir at %d size %d, entries %d, total %d" % (cd_start, cd_size, entry_count, fout.tell()), flush=True)


if __name__ == "__main__":
    main()
