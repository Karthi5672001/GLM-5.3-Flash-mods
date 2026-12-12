#!/usr/bin/env python3
"""Offline baseline: Markov/co-occurrence expert predictors from a routing trace.

No activations needed — trains and evaluates on --dump-routing records only:
  A) cross-layer: P(layer L experts | layer L-1 experts, same token)
  B) temporal:    P(layer L experts at t | layer L experts at t-1)
Scoring: for each candidate expert e in layer L, score = sum over observed
conditioning experts c of count(c -> e) / count(c) (conditional frequency).
Predict top-k' (k'=8 exact, 12 over-provisioned); report per-expert recall
and exact-set-match rate on the held-out second half (by position).

Usage: eval_markov_predictor.py TRACE.bin [--topk-extra 12]
"""
import argparse
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path


def parse_records(path):
    data = Path(path).read_bytes()
    recs, off = [], 0
    while off < len(data):
        layer, k = struct.unpack_from("<ii", data, off)
        off += 8
        ids = list(struct.unpack_from(f"<{k}i", data, off)) if k else []
        off += 8 * k
        recs.append((layer, ids))
    return recs


def token_major_positions(records):
    """Rebuild per-position layer->ids from mixed prefill/decode ordering.

    Per-layer record order equals token order in both paths, so group by layer
    and align by index: position t of layer L = t-th record of layer L.
    Returns {layer: [ids_t0, ids_t1, ...]} (already per-layer ordered).
    """
    by_layer = defaultdict(list)
    for layer, ids in records:
        by_layer[layer].append(ids)
    return dict(by_layer)


def train_conditional(pairs):
    """pairs: list of (cond_ids, target_ids). Returns {c: Counter(e)} and totals."""
    cond_counts = Counter()
    trans = defaultdict(Counter)
    for cond, target in pairs:
        for c in cond:
            cond_counts[c] += 1
            for e in target:
                trans[c][e] += 1
    return trans, cond_counts


def predict_scores(cond_ids, trans, cond_counts):
    scores = Counter()
    for c in cond_ids:
        tot = cond_counts.get(c, 0)
        if tot == 0:
            continue
        for e, n in trans.get(c, {}).items():
            scores[e] += n / tot
    return scores


def evaluate(pairs_train, pairs_test, topk=8, topk_extra=12):
    trans, cond_counts = train_conditional(pairs_train)
    rec, rec_x, exact, n = 0.0, 0.0, 0, 0
    for cond, target in pairs_test:
        scores = predict_scores(cond, trans, cond_counts)
        if not scores:
            continue
        ranked = [e for e, _ in scores.most_common(topk_extra)]
        tset = set(target)
        rec += len(tset & set(ranked[:topk])) / max(1, len(tset))
        rec_x += len(tset & set(ranked)) / max(1, len(tset))
        exact += 1 if set(ranked[:topk]) == tset else 0
        n += 1
    return {
        "n": n,
        "recall_at_8": round(rec / max(1, n), 4),
        "recall_at_extra": round(rec_x / max(1, n), 4),
        "exact_match_at_8": round(exact / max(1, n), 4),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("trace")
    ap.add_argument("--topk-extra", type=int, default=12)
    a = ap.parse_args(argv)

    by_layer = token_major_positions(parse_records(a.trace))
    layers = sorted(by_layer)
    print(f"layers={len(layers)} positions/layer~{len(by_layer[layers[0]])}")

    # A) cross-layer: layer L from layer L-1 (same position), for L in layers[1:]
    agg = {"cross": [], "temporal": []}
    per_layer = {}
    for i, L in enumerate(layers):
        recs = by_layer[L]
        half = len(recs) // 2
        entry = {}
        if i > 0:
            cond_all = by_layer[layers[i - 1]]
            m = min(len(cond_all), len(recs))
            pairs = [(cond_all[t], recs[t]) for t in range(m)]
            entry["cross"] = evaluate(pairs[: m // 2], pairs[m // 2:], topk_extra=a.topk_extra)
            agg["cross"].append(entry["cross"])
        pairs_t = [(recs[t - 1], recs[t]) for t in range(1, len(recs))]
        entry["temporal"] = evaluate(pairs_t[: len(pairs_t) // 2], pairs_t[len(pairs_t) // 2:], topk_extra=a.topk_extra)
        agg["temporal"].append(entry["temporal"])
        per_layer[L] = entry

    def mean(key, field):
        vals = [d[field] for d in agg[key] if d["n"] > 0]
        return round(sum(vals) / max(1, len(vals)), 4)

    print(f"CROSS-LAYER (prev layer -> this layer): recall@8={mean('cross','recall_at_8')} "
          f"recall@{a.topk_extra}={mean('cross','recall_at_extra')} exact@8={mean('cross','exact_match_at_8')}")
    print(f"TEMPORAL (prev token same layer):     recall@8={mean('temporal','recall_at_8')} "
          f"recall@{a.topk_extra}={mean('temporal','recall_at_extra')} exact@8={mean('temporal','exact_match_at_8')}")
    print(f"per-layer cross recall@8: min={min(d['cross']['recall_at_8'] for d in per_layer.values() if 'cross' in d):.3f} "
          f"max={max(d['cross']['recall_at_8'] for d in per_layer.values() if 'cross' in d):.3f}")
    print(f"per-layer temporal recall@8: min={min(d['temporal']['recall_at_8'] for d in per_layer.values()):.3f} "
          f"max={max(d['temporal']['recall_at_8'] for d in per_layer.values()):.3f}")
    print("NOTE: trace is from repetitive locked prompt — locality inflated vs diverse text.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
