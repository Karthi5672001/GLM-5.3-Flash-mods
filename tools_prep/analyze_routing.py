#!/usr/bin/env python3
"""Analyse a Maya --dump-routing trace (Strata record format).

Record: int32 layer, int32 k, k int32 expert ids, k float32 weights (little-endian,
no file header). Records arrive prefill layer-major then decode token-major;
per-layer file order equals token order in both paths, which the reuse and
cache simulations rely on.

Reports per layer: selections, frequency concentration, working-set sizes
covering 50/75/90/95% of selections, consecutive-token overlap, and cache
hit rates (static LFU trained on first half -> second half; dynamic LRU)
vs the flat-routing baseline (hit ~= resident share). Optionally estimates
fetched expert bytes/token using tensor sizes from model_manifest_tensors.csv.

Usage:
  analyze_routing.py TRACE.bin [--manifest baseline/model_manifest_tensors.csv]
                               [--slots 2813] [--out baseline/routing_report.json]
"""
import argparse
import csv
import json
import struct
import sys
from collections import Counter, OrderedDict
from pathlib import Path


def parse_records(path):
    data = Path(path).read_bytes()
    records = []
    off = 0
    n = len(data)
    while off < n:
        if off + 8 > n:
            raise ValueError(f"truncated record header at byte {off}")
        layer, k = struct.unpack_from("<ii", data, off)
        off += 8
        need = 8 * k
        if off + need > n:
            raise ValueError(f"truncated record payload at byte {off} (layer={layer} k={k})")
        ids = list(struct.unpack_from(f"<{k}i", data, off)) if k else []
        weights = list(struct.unpack_from(f"<{k}f", data, off + 4 * k)) if k else []
        off += need
        records.append((layer, ids, weights))
    return records


def working_set(freq_counter, total, frac):
    """Smallest expert set covering `frac` of selections (by frequency)."""
    if total == 0:
        return 0
    acc = 0
    for i, (_, c) in enumerate(freq_counter.most_common(), 1):
        acc += c
        if acc >= frac * total:
            return i
    return len(freq_counter)


def simulate(records_by_layer, slots_total, n_layers_hint=42):
    """Static-LFU (train first half, test second) and LRU hit rates, per-layer slots."""
    per_layer_slots = max(1, round(slots_total / max(1, len(records_by_layer))))
    report = {}
    for layer, recs in sorted(records_by_layer.items()):
        half = len(recs) // 2
        train, test = recs[:half], recs[half:]
        freq = Counter()
        for ids in train:
            freq.update(ids)
        top = {e for e, _ in freq.most_common(per_layer_slots)}
        hits = sum(1 for ids in test for e in ids if e in top)
        total = sum(len(ids) for ids in test) or 1
        lfu_hit = hits / total
        # dynamic LRU at same capacity, warmed on train
        cache = OrderedDict()
        def touch(e):
            if e in cache:
                cache.move_to_end(e); return True
            cache[e] = 1
            if len(cache) > per_layer_slots:
                cache.popitem(last=False)
            return False
        for ids in train:
            for e in ids:
                touch(e)
        hits = sum(1 for ids in test for e in ids if touch(e))
        report[layer] = {
            "slots_per_layer": per_layer_slots,
            "lfu_static_hit_rate": round(sum(1 for ids in test for e in ids if e in top) / total, 4),
            "lru_hit_rate": round(hits / total, 4),
            "flat_baseline_share": round(per_layer_slots / 288, 4),
        }
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("trace")
    ap.add_argument("--manifest")
    ap.add_argument("--slots", type=int, default=2813)
    ap.add_argument("--out")
    args = ap.parse_args(argv)

    records = parse_records(args.trace)
    by_layer = {}
    for layer, ids, _w in records:
        by_layer.setdefault(layer, []).append(ids)

    layers = {}
    all_freq_share_top10 = []
    for layer, recs in sorted(by_layer.items()):
        freq = Counter()
        for ids in recs:
            freq.update(ids)
        total = sum(freq.values())
        top10_count = max(1, round(0.10 * len(freq)))
        top10_share = sum(c for _, c in freq.most_common(top10_count)) / total if total else 0
        all_freq_share_top10.append(top10_share)
        overlaps = []
        for a, b in zip(recs, recs[1:]):
            overlaps.append(len(set(a) & set(b)) / max(1, len(a)))
        layers[layer] = {
            "records": len(recs),
            "selections": total,
            "distinct_experts": len(freq),
            "top10pct_expert_share": round(top10_share, 4),
            "working_set_50": working_set(freq, total, 0.50),
            "working_set_75": working_set(freq, total, 0.75),
            "working_set_90": working_set(freq, total, 0.90),
            "working_set_95": working_set(freq, total, 0.95),
            "consecutive_overlap_mean": round(sum(overlaps) / len(overlaps), 4) if overlaps else None,
            "mean_k": round(total / max(1, len(recs)), 2),
        }

    sim = simulate(by_layer, args.slots)
    sim_layers = {str(k): v for k, v in sim.items()}
    lfu_vals = [v["lfu_static_hit_rate"] for v in sim.values()]
    lru_vals = [v["lru_hit_rate"] for v in sim.values()]

    out = {
        "trace": args.trace,
        "total_records": len(records),
        "layers": {str(k): v for k, v in layers.items()},
        "mean_top10pct_share": round(sum(all_freq_share_top10) / max(1, len(all_freq_share_top10)), 4),
        "mean_consecutive_overlap": round(
            sum(v["consecutive_overlap_mean"] for v in layers.values() if v["consecutive_overlap_mean"] is not None)
            / max(1, sum(1 for v in layers.values() if v["consecutive_overlap_mean"] is not None)), 4),
        "cache_simulation_slots_total": args.slots,
        "cache_simulation": sim_layers,
        "mean_lfu_static_hit": round(sum(lfu_vals) / max(1, len(lfu_vals)), 4),
        "mean_lru_hit": round(sum(lru_vals) / max(1, len(lru_vals)), 4),
    }

    if args.manifest:
        # average expert bytes per layer from packed *_exps tensors
        per_layer_bytes = {}
        with open(args.manifest, encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r["role"] in ("ffn_gate_exps", "ffn_up_exps", "ffn_down_exps") and r["byte_length"]:
                    per_layer_bytes.setdefault(int(r["layer"]), 0)
                    per_layer_bytes[int(r["layer"])] += int(r["byte_length"]) / 288
        moe_layers = sorted(per_layer_bytes)
        if moe_layers:
            avg_expert_bytes = sum(per_layer_bytes.values()) / len(moe_layers)
            hit = out["mean_lfu_static_hit"]
            selections_per_token = sum(layers[int(l)]["mean_k"] for l in moe_layers if int(l) in layers)
            out["bytes_estimate"] = {
                "avg_expert_bytes": round(avg_expert_bytes),
                "selections_per_token_all_layers": round(selections_per_token, 1),
                "fetched_gb_per_token_at_lfu_hit": round(
                    selections_per_token * (1 - hit) * avg_expert_bytes / 1e9, 3),
                "note": "mean_k summed over MoE layers in trace (trunk only, drafting off)",
            }

    text = json.dumps(out, indent=1)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    print(f"records={out['total_records']} layers={len(layers)} "
          f"top10share={out['mean_top10pct_share']} overlap={out['mean_consecutive_overlap']} "
          f"LFUhit={out['mean_lfu_static_hit']} LRUhit={out['mean_lru_hit']} (slots={args.slots})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
