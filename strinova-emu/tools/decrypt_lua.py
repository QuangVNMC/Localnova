#!/usr/bin/env python3
"""Decrypt Strinova's Lua 5.4 bytecode (XOR, 256-byte repeating key)."""
import glob, sys, os

KEY = bytes.fromhex(
    "5a742a2829313379336f732637745a5a773252715f7a5048596c5a2935554f3436556e71775339"
    "5830524a486967666f456c46642a356928625f444762433941516f5473305735372b71457a3138"
    "70665275235258786a6a7177794f51525a55472b5468766340522a297178584750372641325843"
    "624173514275266579364e72487a535876237e5f454166624a4f75532b48303532482b37624663"
    "497476325231635069666d482862414e7575472a3348387e576943763151713072626e34615247"
    "4e5a434d4f23254857294950592131756c256a784842527723715f497a456c696e465f4b4b3244"
    "7e492b73666b5e3830394f6a5a297a29383359764c73")

def decrypt(data: bytes) -> bytes:
    return bytes(b ^ KEY[i & 255] for i, b in enumerate(data))

def main(src, dst):
    files = glob.glob(os.path.join(src, "**", "*.lua"), recursive=True)
    for f in files:
        rel = os.path.relpath(f, src)
        out = os.path.join(dst, rel)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        open(out, "wb").write(decrypt(open(f, "rb").read()))
    print(f"decrypted {len(files)} files -> {dst}")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
