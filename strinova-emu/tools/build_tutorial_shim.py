#!/usr/bin/env python3
"""Build pakchunk1020 with the persistent-tutorial Lua shim (r6).

The base tree is the deployed r5 shim (official assets + working Lua
overrides).  This script only replaces two files:

    .../NewPlayerGuide/Proxies/NewPlayerGuideProxy.lua       (our wrapper)
    .../NewPlayerGuide/Proxies/NewPlayerGuideProxy_orig.lua  (pristine original)

Both are Lua 5.4 bytecode XOR-obfuscated with the game's 256-byte key, the
same way every other shim module is shipped.

Usage:
    python3 tools/build_tutorial_shim.py [--base DIR] [--out PAK]

Requirements: luac5.4 and tools/repak/repak.
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
EMU = os.path.normpath(os.path.join(HERE, ".."))
REPO = os.path.normpath(os.path.join(EMU, ".."))

KEY = bytes.fromhex(
    "5a742a2829313379336f732637745a5a773252715f7a5048596c5a2935554f3436556e71775339"
    "5830524a486967666f456c46642a356928625f444762433941516f5473305735372b71457a3138"
    "70665275235258786a6a7177794f51525a55472b5468766340522a297178584750372641325843"
    "624173514275266579364e72487a535876237e5f454166624a4f75532b48303532482b37624663"
    "497476325231635069666d482862414e7575472a3348387e576943763151713072626e34615247"
    "4e5a434d4f23254857294950592131756c256a784842527723715f497a456c696e465f4b4b3244"
    "7e492b73666b5e3830394f6a5a297a29383359764c73")

REL = "PM/Content/Script/Business/NewPlayerGuide/Proxies"
SHIM_SRC = os.path.join(EMU, "work", "tutorial_src", "NewPlayerGuideProxy.lua")
ORIG_ENC = os.path.join(EMU, "work", "obb_script", "pakchunk1-Android_ASTC",
                        REL, "NewPlayerGuideProxy.lua")
DEFAULT_BASE = os.path.join(EMU, "work", "sessions", "shim1020_r5")
DEFAULT_OUT = os.path.join(EMU, "work", "sessions",
                           "merged_pakchunk1020_r6.pak")
REPAK = os.path.join(REPO, "tools", "repak", "repak")


def xor(data):
    return bytes(b ^ KEY[i & 255] for i, b in enumerate(data))


def find_luac():
    for name in ("luac5.4", "luac"):
        path = shutil.which(name)
        if path:
            out = subprocess.run([path, "-v"], capture_output=True, text=True)
            text = (out.stdout or "") + (out.stderr or "")
            if "5.4" in text:
                return path
    raise SystemExit("luac 5.4 not found")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE,
                    help="shim tree to start from (default: shim1020_r5)")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--keep-tree", action="store_true")
    args = ap.parse_args()

    if not os.path.isdir(args.base):
        raise SystemExit("base shim tree missing: %s" % args.base)
    if not os.path.isfile(ORIG_ENC):
        raise SystemExit("pristine original missing: %s" % ORIG_ENC)

    tree = args.out[:-4] + "_tree"
    if os.path.isdir(tree):
        shutil.rmtree(tree)
    shutil.copytree(args.base, tree)

    luac = find_luac()
    with tempfile.TemporaryDirectory() as tmp:
        compiled = os.path.join(tmp, "NewPlayerGuideProxy.luac")
        subprocess.run([luac, "-o", compiled, SHIM_SRC], check=True)
        wrapper = open(compiled, "rb").read()
    if wrapper[:4] != b"\x1bLua":
        raise SystemExit("luac did not produce Lua bytecode")

    dest_dir = os.path.join(tree, REL)
    os.makedirs(dest_dir, exist_ok=True)
    with open(os.path.join(dest_dir, "NewPlayerGuideProxy.lua"), "wb") as fh:
        fh.write(xor(wrapper))
    shutil.copyfile(ORIG_ENC,
                    os.path.join(dest_dir, "NewPlayerGuideProxy_orig.lua"))

    files = []
    for root, _dirs, names in os.walk(tree):
        for name in names:
            files.append(os.path.relpath(os.path.join(root, name), tree))
    print("tree: %s (%d files)" % (tree, len(files)))
    print("wrapper bytecode: %d bytes" % len(wrapper))

    subprocess.run([REPAK, "pack", tree, args.out,
                    "--version", "V8B", "--compression", "Zlib"],
                   check=True)
    digest = hashlib.md5(open(args.out, "rb").read()).hexdigest()
    size = os.path.getsize(args.out)
    print("pak: %s" % args.out)
    print("  size: %d" % size)
    print("  md5 : %s" % digest)
    if not args.keep_tree:
        print("  tree kept for inspection; pass --keep-tree to silence")
    return 0


if __name__ == "__main__":
    sys.exit(main())
