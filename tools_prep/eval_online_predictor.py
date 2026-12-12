#!/usr/bin/env python3
"""Streaming (online) default-vector predictor evaluation on M2 captures.

For each capture + target layer: maintain per-expert centroid activations from
rows seen so far (feature = attn_norm of feature layer, default same layer),
predict next row's experts by cosine similarity. This mimics deployment where
the predictor adapts within a session — no cross-prompt generalisation needed.

Alignment: capture rows pair with last-n routing records of the target layer
(same convention as eval_pooled.py).
"""
import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_predictor import load_capture_rows, load_labels  # noqa: E402

CAP_ROOT = Path(r"K:\LM Studio\peasantsmith\glm-captures")


def stream_eval(X, labels, n_expert=288, warmup=32, topk=8, topk_extra=12):
    cents = np.zeros((n_expert, X.shape[1]), dtype=np.float64)
    counts = np.zeros(n_expert)
    rec = recx = exact = 0.0
    cnt = 0
    for t in range(len(X)):
        if t >= warmup:
            x = X[t].astype(np.float64)
            xn = x / max(1e-12, np.linalg.norm(x))
            cn = cents / np.maximum(np.linalg.norm(cents, axis=1, keepdims=True), 1e-12)
            scores = cn @ xn
            order = np.argsort(-scores)
            tgt = set(labels[t])
            rec += len(tgt & set(order[:topk].tolist())) / max(1, len(tgt))
            recx += len(tgt & set(order[:topk_extra].tolist())) / max(1, len(tgt))
            exact += 1.0 if set(order[:topk].tolist()) == tgt else 0.0
            cnt += 1
        # update centroids with row t (online mean)
        for e in labels[t]:
            counts[e] += 1
            cents[e] += (X[t].astype(np.float64) - cents[e]) / counts[e]
    if cnt == 0:
        return {"note": "no evaluated rows"}
    return {"recall@8": round(rec / cnt, 4), f"recall@{topk_extra}": round(recx / cnt, 4),
            "exact@8": round(exact / cnt, 4), "eval_rows": cnt}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seam", default="attn_norm")
    ap.add_argument("--layers", default="3,22,44")
    ap.add_argument("--feat-shift", type=int, default=0, help="feature layer = target - shift")
    ap.add_argument("--root", default=str(CAP_ROOT))
    ap.add_argument("--warmup", type=int, default=32)
    a = ap.parse_args(argv)

    caps = sorted(p for p in Path(a.root).iterdir() if p.is_dir())
    for layer in [int(x) for x in a.layers.split(",") if x.strip()]:
        feat_layer = layer - a.feat_shift
        agg = []
        for cap in caps:
            X = load_capture_rows(cap / "cb", a.seam, feat_layer).astype(np.float64)
            labels_all = load_labels(cap / "routing.bin", layer)
            n = min(len(X), len(labels_all))
            labels = labels_all[-n:]
            r = stream_eval(X[:n], labels, warmup=a.warmup)
            agg.append(r)
            print(f"L{layer} feat=a{feat_layer} {cap.name[:28]:28s} {r}")
        def mean(k):
            vals = [d[k] for d in agg if k in d]
            return round(sum(vals) / max(1, len(vals)), 4)
        print(f"LAYER {layer} MEAN recall@8={mean('recall@8')} recall@12={mean('recall@12')} exact@8={mean('exact@8')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
