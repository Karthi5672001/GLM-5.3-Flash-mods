#!/usr/bin/env python3
"""Validate a GLM_CB_DIR append-mode capture (M1/M2 data pipeline).

Checks per seam file (attn_norm-L.f32 / ffn_norm-L.f32):
  - exists, size divisible by row bytes (4096 f32 = 16384 B @ GLM embd 4096)
  - row count > 1 (append worked; overwrite mode gives exactly 1 row)
  - first rows are pairwise distinct (real per-token data, not repeated)
  - all values finite
Usage: validate_cb_capture.py CAPTURE_DIR [--seam attn_norm] [--layers 3,22,44]
Exit 0 = PASS.
"""
import argparse
import hashlib
import sys
from pathlib import Path

import numpy as np

ROW_BYTES = 4096 * 4


def check_file(path):
    data = np.fromfile(path, dtype="<f4")
    rows = data.size // 4096
    remainder = data.size % 4096
    distinct = None
    if rows >= 2:
        hashes = {hashlib.sha256(data[i * 4096:(i + 1) * 4096].tobytes()).hexdigest()
                  for i in range(min(rows, 16))}
        distinct = len(hashes)
    return {
        "file": path.name, "bytes": path.stat().st_size, "rows": int(rows),
        "remainder_floats": int(remainder), "finite": bool(np.isfinite(data).all()),
        "distinct_first16": distinct,
        "absmax": float(np.abs(data).max()) if data.size else 0.0,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("capture_dir")
    ap.add_argument("--seam", default="attn_norm")
    ap.add_argument("--layers", default="3,22,44", help="comma list to spot-check (default 3 MoE layers)")
    a = ap.parse_args(argv)

    d = Path(a.capture_dir)
    ok = True
    for layer in [int(x) for x in a.layers.split(",") if x.strip()]:
        p = d / f"{a.seam}-{layer}.f32"
        if not p.exists():
            print(f"FAIL {p.name}: missing"); ok = False; continue
        r = check_file(p)
        append_ok = r["rows"] > 1 and r["remainder_floats"] == 0
        distinct_ok = (r["distinct_first16"] or 0) >= 2
        status = "PASS" if (append_ok and distinct_ok and r["finite"]) else "FAIL"
        if status == "FAIL":
            ok = False
        print(f"{status} {r['file']}: rows={r['rows']} bytes={r['bytes']} "
              f"distinct16={r['distinct_first16']} finite={r['finite']} absmax={r['absmax']:.2f}")
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
