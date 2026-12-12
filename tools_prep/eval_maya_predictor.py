#!/usr/bin/env python3
"""Evaluate Maya's built-in predictor (Fate-exact): next-layer router weights
applied to this layer's ffn_norm activations, vs true routing labels.

Variants (ranking scores for target layer L):
  V2 sanity (same-layer): scores from ffn_norm[L] through router[L]  -> expect ~100%
  V1 maya-pred (cross):   scores from ffn_norm[L-1] through router[L] -> the shipped predictor
Score formulas tested: sigmoid(logits)+bias | sigmoid(logits)*2.5+bias | logits+bias.

Router weights are dequantized from the GGUF shards with gguf-py.
Labels/activations pairing: last-n routing records per layer (decode segment),
same convention as eval_pooled.py.

Usage: eval_maya_predictor.py [--layers 3,22,44] [--all-layers]
"""
import argparse
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "project-maya" / "third_party" / "llama.cpp" / "gguf-py"))
sys.path.insert(0, str(ROOT / "project-maya" / "tools"))
from eval_predictor import load_capture_rows, load_labels  # noqa: E402

SHARDS = [Path(r"K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF") / f"GLM-5.3-Flash-Maya-S-v2-IQ2_XXS-0000{i}-of-00003.gguf" for i in (1, 2, 3)]
FFN_ROOT = ROOT / "baseline" / "ffnn_captures"
W_SCALE = 2.5  # glm5-next.expert_weights_scale from GGUF metadata


class Routers:
    def __init__(self):
        import gguf
        from gguf.gguf_reader import GGUFReader
        self.gguf = gguf
        self.readers = {}
        self.cache = {}

    def _reader(self, shard_idx):
        if shard_idx not in self.readers:
            from gguf.gguf_reader import GGUFReader
            self.readers[shard_idx] = GGUFReader(str(SHARDS[shard_idx]))
        return self.readers[shard_idx]

    def get(self, layer):
        if layer in self.cache:
            return self.cache[layer]
        for si in range(len(SHARDS)):
            r = self._reader(si)
            names = {f.name: f for f in r.tensors}
            wname = f"blk.{layer}.ffn_gate_inp.weight"
            bname = f"blk.{layer}.exp_probs_b.bias"
            if wname in names:
                wt = names[wname]
                # GGUFReader already dequantizes quantized tensors to float32 on .data access
                W = (wt.data if wt.data.dtype.kind == "f" else self.gguf.dequantize(wt.data, wt.tensor_type)).astype(np.float64)
                # gguf-py returns numpy-order shape (out=288, in=4096)
                b = np.asarray(names[bname].data, dtype=np.float64).ravel()
                self.cache[layer] = (W, b)
                return W, b
        raise KeyError(f"router tensors for layer {layer} not found")


def topk_recall(scores, labels, topk=8, topk_extra=12):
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


def score_variants(X, W, b):
    logits = X @ W.T
    sig = 1.0 / (1.0 + np.exp(-np.clip(logits, -30, 30)))
    return {
        "sig+bias": sig + b,
        "sig*2.5+bias": sig * W_SCALE + b,
        "logits+bias": logits + b,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--layers", default="3,22,44")
    ap.add_argument("--all-layers", action="store_true")
    a = ap.parse_args(argv)

    layers = list(range(3, 45)) if a.all_layers else [int(x) for x in a.layers.split(",")]
    routers = Routers()
    caps = sorted(p for p in FFN_ROOT.iterdir() if p.is_dir())
    print(f"captures: {[c.name for c in caps]}")

    agg = {}
    for layer in layers:
        W, b = routers.get(layer)
        labels_all = []
        feats_same, feats_prev = [], []
        for cap in caps:
            labels_L = load_labels(cap / "routing.bin", layer)
            X_same = load_capture_rows(cap / "cb", "ffn_norm", layer).astype(np.float64)
            n = min(len(X_same), len(labels_L))
            labels_all += labels_L[-n:]
            feats_same.append(X_same[:n])
            if layer > 3:
                X_prev = load_capture_rows(cap / "cb", "ffn_norm", layer - 1).astype(np.float64)
                m = min(len(X_prev), len(labels_L))
                feats_prev.append((X_prev[:m], labels_L[-m:]))
        Xs = np.concatenate(feats_same)
        # V2 sanity: same-layer router on ffn_norm[L]
        v2 = {k: topk_recall(s, labels_all) for k, s in score_variants(Xs, W, b).items()}
        line = f"L{layer} V2-same: " + " | ".join(f"{k} r@8={v['recall@8']} ex={v['exact@8']}" for k, v in v2.items())
        print(line)
        agg.setdefault("V2", []).append(v2)
        if feats_prev:
            Xp = np.concatenate([x for x, _ in feats_prev])
            lp = [lab for _, labs in feats_prev for lab in labs]
            Wp, bp = routers.get(layer)  # target layer router (already W,b)
            v1 = {k: topk_recall(s, lp) for k, s in score_variants(Xp, Wp, bp).items()}
            print(f"L{layer} V1-cross: " + " | ".join(f"{k} r@8={v['recall@8']} r@12={v['recall@12']} ex={v['exact@8']}" for k, v in v1.items()))
            agg.setdefault("V1", []).append(v1)

    for var in ("V2", "V1"):
        if var not in agg:
            continue
        for formula in agg[var][0]:
            mean_rec = round(sum(d[formula]["recall@8"] for d in agg[var]) / len(agg[var]), 4)
            mean_ex = round(sum(d[formula]["exact@8"] for d in agg[var]) / len(agg[var]), 4)
            print(f"{var} {formula}: MEAN recall@8={mean_rec} exact@8={mean_ex} over {len(agg[var])} layers")
    return 0


if __name__ == "__main__":
    sys.exit(main())
