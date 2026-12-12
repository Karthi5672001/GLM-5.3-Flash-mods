#!/usr/bin/env python3
"""Verify Maya-S-v2 shard sizes (fail fast) and SHA-256 against locked hashes.

Usage:
  python verify_shards.py [--dir DIR] [--quick] [--only SUBSTR]
Defaults to the LM Studio model folder. Exit 0 = all checks pass.
"""
import argparse
import hashlib
import sys
from pathlib import Path

EXPECTED = {
    "GLM-5.3-Flash-Maya-S-v2-IQ2_XXS-00001-of-00003.gguf": (
        47835993056, "e56ef50efd71d81ddf6249e08bd2ef5af96ed348c2b7a004491d46168d0ecaa7"),
    "GLM-5.3-Flash-Maya-S-v2-IQ2_XXS-00002-of-00003.gguf": (
        47797478080, "2d65d88a69f8dc124c8d24bd33b33161ddab218918b4253ad4f500aeede84df5"),
    "GLM-5.3-Flash-Maya-S-v2-IQ2_XXS-00003-of-00003.gguf": (
        835121120, "a6a981c4fee7a53d78bdbd97d8f465d48ddf439cf938ff90617f395e0351b5a6"),
}
CHUNK = 8 * 1024 * 1024


def sha256_of(path):
    h = hashlib.sha256()
    done = 0
    with open(path, "rb") as f:
        while True:
            data = f.read(CHUNK)
            if not data:
                break
            h.update(data)
            done += len(data)
            if done % (8 * 1024**3) < CHUNK:
                print(f"  ... {done / 1024**3:.1f} GiB hashed", flush=True)
    return h.hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", default=r"K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF")
    ap.add_argument("--quick", action="store_true", help="sizes only, skip hashing")
    ap.add_argument("--only", default="", help="substring filter on filename")
    args = ap.parse_args(argv)

    d = Path(args.dir)
    items = [(n, s, h) for n, (s, h) in EXPECTED.items() if args.only in n]
    ok = True
    for name, size, sha in items:
        p = d / name
        if not p.exists():
            print(f"MISSING  {name}"); ok = False; continue
        actual = p.stat().st_size
        status = "SIZE OK" if actual == size else f"SIZE MISMATCH got={actual} want={size}"
        print(f"{status}  {name} ({actual} B)")
        if actual != size:
            ok = False
    if not ok:
        print("RESULT: FAIL (size stage) — not hashing")
        return 1
    if args.quick:
        print("RESULT: PASS (sizes only, --quick)")
        return 0
    for name, size, sha in items:
        print(f"hashing {name} ...", flush=True)
        got = sha256_of(d / name)
        if got == sha:
            print(f"SHA256 OK  {name}")
        else:
            print(f"SHA256 MISMATCH {name}\n  got  {got}\n  want {sha}")
            ok = False
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
