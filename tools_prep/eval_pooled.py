#!/usr/bin/env python3
"""Pooled leave-one-prompt-out predictor evaluation across M2 captures.

For each MoE layer: concatenates aligned (activation, label) pairs from all
captures; each fold trains on 5 prompts and tests on the held-out prompt
(the deployment generalisation condition). Predictors: default-vector cosine
and linear logistic (both from eval_predictor.py).

Usage: eval_pooled.py [--seam attn_norm] [--layers 3,22,44] [--epochs 15]
"""
import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_predictor import (  # noqa: E402
    default_vector_scores,
    load_capture_rows,
    load_labels,
    metrics,
    train_linear_logistic,
)

CAP_ROOT = Path(r"K:\LM Studio\peasantsmith\glm-captures")


def aligned_pairs(cap_dir, seam, layer, feat_layer=None):
    X = load_capture_rows(Path(cap_dir) / "cb", seam, layer if feat_layer is None else feat_layer)
    labels = load_labels(Path(cap_dir) / "routing.bin", layer)
    n = min(len(X), len(labels))
    if n == 0:
        return X[:0], []
    return X[:n], labels[-n:]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seam", default="attn_norm")
    ap.add_argument("--layers", default="3,22,44")
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--feat-shift", type=int, default=0,
                    help="feature layer = target layer - shift (1 = cross-layer Fate-style)")
    ap.add_argument("--root", default=str(CAP_ROOT))
    a = ap.parse_args(argv)

    caps = sorted(p for p in Path(a.root).iterdir() if p.is_dir())
    print(f"captures: {[c.name for c in caps]}")
    for layer in [int(x) for x in a.layers.split(",") if x.strip()]:
        data = []
        for cap in caps:
            X, y = aligned_pairs(cap, a.seam, layer, feat_layer=layer - a.feat_shift)
            data.append((cap.name, X, y))
            print(f"  L{layer} {cap.name}: rows={len(X)}")
        dv_all, lin_all = [], []
        for i, (name, Xte, yte) in enumerate(data):
            Xtr = np.concatenate([d[1] for j, d in enumerate(data) if j != i])
            ytr = [lab for j, d in enumerate(data) if j != i for lab in d[2]]
            dv = metrics(default_vector_scores(Xtr, ytr, Xte, 288), yte)
            lin = metrics(train_linear_logistic(Xtr, ytr, Xte, 288, epochs=a.epochs), yte)
            dv_all.append(dv); lin_all.append(lin)
            print(f"  fold holdout={name}: DV r@8={dv['recall@8']} exact={dv['exact@8']} | "
                  f"LIN r@8={lin['recall@8']} r@12={lin['recall@12']} exact={lin['exact@8']}")
        def mean(lst, k):
            return round(sum(d[k] for d in lst) / len(lst), 4)
        print(f"LAYER {layer} MEAN: DV recall@8={mean(dv_all,'recall@8')} exact={mean(dv_all,'exact@8')} | "
              f"LIN recall@8={mean(lin_all,'recall@8')} recall@12={mean(lin_all,'recall@12')} exact={mean(lin_all,'exact@8')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
