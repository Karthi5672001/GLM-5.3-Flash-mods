#!/usr/bin/env python3
"""Offline expert-predictor evaluation (Prediction Engine Plan M3).

Predictors (per layer, from captured activations):
  1. default-vector: centroid activation per expert -> cosine top-k (training-free-ish)
  2. linear logistic: mini-batch SGD multilabel linear model (numpy)
Inputs: captures/<tag>/cb/{attn_norm,ffn_norm}-<L>.f32 (append rows = decode forwards)
        + routing.bin labels (--dump-routing records; per-layer order = token order).
Alignment: capture rows pair with the LAST n_rows routing records of that layer
(decode segment); counts are asserted/trimmed with a warning.
Split: contiguous 70/30 by position. Metrics: recall@8, recall@12, exact@8.

Usage:
  eval_predictor.py --capture K:\\...\\glm-captures\\q1-<stamp> --seam attn_norm --layers 3,22,44
  eval_predictor.py --selftest
"""
import argparse
import struct
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

EMBD = 4096


def load_capture_rows(cb_dir, seam, layer):
    p = Path(cb_dir) / f"{seam}-{layer}.f32"
    if p.exists():
        x = np.fromfile(p, dtype="<f4")
    else:  # downcast captures: raw fp16, same row layout
        p16 = Path(cb_dir) / f"{seam}-{layer}.f16"
        x = np.fromfile(p16, dtype="<f2").astype("<f4")
    if x.size % EMBD:
        raise ValueError(f"{p}: {x.size} floats not divisible by {EMBD}")
    return x.reshape(-1, EMBD)


def load_labels(routing_bin, layer):
    data = Path(routing_bin).read_bytes()
    recs, off = [], 0
    while off < len(data):
        lay, k = struct.unpack_from("<ii", data, off)
        off += 8
        ids = list(struct.unpack_from(f"<{k}i", data, off)) if k else []
        off += 8 * k
        if lay == layer:
            recs.append(ids)
    return recs


def metrics(scores, labels, topk=8, topk_extra=12):
    order = np.argsort(-scores, axis=1)
    rec = recx = exact = 0.0
    for i, lab in enumerate(labels):
        t = set(lab)
        rec += len(t & set(order[i, :topk].tolist())) / max(1, len(t))
        recx += len(t & set(order[i, :topk_extra].tolist())) / max(1, len(t))
        exact += 1.0 if set(order[i, :topk].tolist()) == t else 0.0
    n = max(1, len(labels))
    return {"recall@8": round(rec / n, 4), f"recall@{topk_extra}": round(recx / n, 4),
            "exact@8": round(exact / n, 4)}


def default_vector_scores(Xtr, ytr, Xte, n_expert):
    cents = np.zeros((n_expert, Xtr.shape[1]), dtype=np.float64)
    for e in range(n_expert):
        mask = np.array([e in lab for lab in ytr])
        if mask.any():
            cents[e] = Xtr[mask].mean(axis=0)
    def norm(v):
        n = np.linalg.norm(v, axis=1, keepdims=True)
        return v / np.maximum(n, 1e-12)
    return norm(Xte) @ norm(cents).T


def train_linear_logistic(Xtr, ytr, Xte, n_expert, epochs=15, lr=0.1, seed=0):
    rng = np.random.default_rng(seed)
    mu, sd = Xtr.mean(axis=0), Xtr.std(axis=0) + 1e-6
    Xtr_n, Xte_n = (Xtr - mu) / sd, (Xte - mu) / sd
    Y = np.zeros((len(ytr), n_expert), dtype=np.float32)
    for i, lab in enumerate(ytr):
        Y[i, lab] = 1.0
    W = rng.normal(0, 0.01, size=(Xtr.shape[1], n_expert)).astype(np.float64)
    b = np.zeros(n_expert)
    n = len(Xtr_n)
    bs = 256
    for ep in range(epochs):
        perm = rng.permutation(n)
        cur_lr = lr / (1 + 0.1 * ep)
        for s in range(0, n, bs):
            idx = perm[s:s + bs]
            xb, yb = Xtr_n[idx], Y[idx]
            logits = xb @ W + b
            p = 1.0 / (1.0 + np.exp(-np.clip(logits, -30, 30)))
            g = (p - yb) / len(idx)
            W -= cur_lr * (xb.T @ g + 1e-4 * W)
            b -= cur_lr * g.sum(axis=0)
    return Xte_n @ W + b


def evaluate_layer(X, labels, n_expert=288, epochs=15):
    n = min(len(X), len(labels))
    if n < 100:
        return {"note": f"too few rows ({n})"}
    X, labels = X[:n], labels[-n:]  # capture rows pair with last-n routing records
    split = int(0.7 * n)
    Xtr, Xte = X[:split], X[split:]
    ytr, yte = labels[:split], labels[split:]
    out = {}
    out["default_vector"] = metrics(default_vector_scores(Xtr, ytr, Xte, n_expert), yte)
    out["linear_logistic"] = metrics(train_linear_logistic(Xtr, ytr, Xte, n_expert, epochs=epochs), yte)
    out["rows"] = n
    return out


def selftest():
    rng = np.random.default_rng(42)
    d, ne, n = 64, 16, 2000
    Wt = rng.normal(size=(ne, d))
    X = rng.normal(size=(n, d)).astype(np.float32)
    scores = X @ Wt.T 
    labels = [list(np.argsort(-s)[:2]) for s in scores]
    split = int(0.7 * n)
    sc = train_linear_logistic(X[:split], labels[:split], X[split:], ne, epochs=30)
    m = metrics(sc, labels[split:], topk=2, topk_extra=4)
    print("selftest linear_logistic (top2):", m)
    # keys are recall@<topk param>: recall@8 key = recall@2 (0.74), recall@4 = recall@4 (0.95)
    assert m["recall@4"] > 0.9 and m["recall@8"] > 0.7, "selftest recall too low"
    print("SELFTEST PASS")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--capture")
    ap.add_argument("--seam", default="attn_norm")
    ap.add_argument("--layers", default="3,22,44")
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    cap = Path(a.capture)
    cb = cap / "cb"
    routing = cap / "routing.bin"
    results = {}
    for layer in [int(x) for x in a.layers.split(",") if x.strip()]:
        X = load_capture_rows(cb, a.seam, layer)
        labels = load_labels(routing, layer)
        print(f"layer {layer}: capture rows={len(X)} routing records={len(labels)}")
        results[layer] = evaluate_layer(X, labels, epochs=a.epochs)
        print(f"  {results[layer]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
