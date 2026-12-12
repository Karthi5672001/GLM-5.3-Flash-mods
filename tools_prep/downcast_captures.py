#!/usr/bin/env python3
"""Downcast capture activations: attn_norm-*.f32 -> attn_norm-*.f16 (raw fp16).

Keeps row counts/layout identical (4096 values/row). Does NOT delete originals —
run verify step separately before deleting f32 files and non-attn seams.
Usage: downcast_captures.py K:\\LM Studio\\peasantsmith\\glm-captures
"""
import sys
from pathlib import Path

import numpy as np


def main(root):
    root = Path(root)
    total_in = total_out = 0
    for cap in sorted(p for p in root.iterdir() if p.is_dir()):
        cb = cap / "cb"
        files = sorted(cb.glob("attn_norm-*.f32"))
        cap_in = cap_out = 0
        for f in files:
            x = np.fromfile(f, dtype="<f4")
            stem = f.name[: -len(".f32")]
            out = cb / (stem + ".f16")
            x.astype("<f2").tofile(out)
            rows_in = x.size // 4096
            rows_out = out.stat().st_size // (4096 * 2)
            assert rows_in == rows_out and x.size % 4096 == 0, (f, rows_in, rows_out)
            assert np.isfinite(x).all(), f"non-finite in {f}"
            cap_in += f.stat().st_size
            cap_out += out.stat().st_size
        print(f"{cap.name}: {len(files)} attn files, {cap_in/1e6:.0f} MB f32 -> {cap_out/1e6:.0f} MB f16")
        total_in += cap_in
        total_out += cap_out
    print(f"TOTAL: {total_in/1e9:.2f} GB -> {total_out/1e9:.2f} GB (fp16 attn_norm only)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
