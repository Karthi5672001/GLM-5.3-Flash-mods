#!/usr/bin/env python3
"""Parse Maya --dump-layers output into per-layer mean-over-streams activations.

Format (src/program/generate.cpp): raw float32 stream, per position:
  (n_layers + 1) blocks [input, after layer0, after layer1, ...],
  each block = HC(4) streams x EMBD(4096) floats.
Predictor input for MoE layer L at position t = mean over HC streams of the
block BEFORE layer L (i.e. dump index L), shape (4096,).

Usage:
  parse_layers.py DUMP.bin --positions N --layers L --out baseline/acts.npy
Prints inferred layout checks (file size must divide exactly).
"""
import argparse
import sys
from pathlib import Path

import numpy as np

HC, EMBD = 4, 4096


def load_dump(path, positions, n_layers):
    raw = np.fromfile(path, dtype="<f4")
    per_pos = (n_layers + 1) * HC * EMBD
    expect = positions * per_pos
    if raw.size != expect:
        raise ValueError(
            f"{path}: {raw.size} floats, expected {expect} for positions={positions} "
            f"layers={n_layers} (per_pos={per_pos}). Wrong --positions/--layers?")
    return raw.reshape(positions, n_layers + 1, HC, EMBD)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dump")
    ap.add_argument("--positions", type=int, required=True)
    ap.add_argument("--layers", type=int, required=True, help="trunk layer count in dump (e.g. 45)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    x = load_dump(a.dump, a.positions, a.layers)
    mean_streams = x.mean(axis=2)  # (positions, layers+1, embd)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.save(out, mean_streams.astype(np.float32))
    print(f"{a.dump}: positions={a.positions} layers+input={a.layers + 1} "
          f"-> mean-over-HC activations {mean_streams.shape} saved to {out}")
    print(f"stats: mean={mean_streams.mean():.4f} std={mean_streams.std():.4f} "
          f"absmax={np.abs(mean_streams).max():.2f} nan={np.isnan(mean_streams).sum()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
