#!/usr/bin/env python3
"""Synthetic test for analyze_routing.py: hand-computed expectations.
Run: python test_analyze_routing.py  (exit 0 = pass)
"""
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_routing as ar


def write_trace(path, records):
    buf = bytearray()
    for layer, ids in records:
        buf += struct.pack("<ii", layer, len(ids))
        buf += struct.pack(f"<{len(ids)}i", *ids)
        buf += struct.pack(f"<{len(ids)}f", *([1.0 / len(ids)] * len(ids)))
    Path(path).write_bytes(bytes(buf))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="routing_"))
    # Layer 3 token-major: 4 tokens x k=2. Overlaps: {1,2}->{2,3}=1/2, {2,3}->{1,2}=1/2, {1,2}->{1,2}=1
    # Layer 4 token-major identical; layer 5 prefill-major (same layer repeats = positions).
    recs = [
        (3, [1, 2]), (4, [10, 20]),
        (3, [2, 3]), (4, [20, 30]),
        (3, [1, 2]), (4, [10, 20]),
        (3, [1, 2]), (4, [10, 21]),
        (5, [7, 8]), (5, [7, 9]), (5, [7, 8]),
    ]
    p = tmp / "trace.bin"
    write_trace(p, recs)
    parsed = ar.parse_records(p)
    assert len(parsed) == 11 and parsed[0] == (3, [1, 2], [0.5, 0.5]), parsed[0]

    rc = ar.main([str(p), "--slots", "42", "--out", str(tmp / "report.json")])
    assert rc == 0
    import json
    rep = json.loads((tmp / "report.json").read_text())
    l3 = rep["layers"]["3"]
    # layer3 freq: 1x3, 2x4, 3x1 -> total 8; top10% count=max(1,round(.3))=1 expert -> share 4/8=0.5
    assert l3["selections"] == 8 and l3["distinct_experts"] == 3, l3
    assert l3["top10pct_expert_share"] == 0.5, l3
    assert l3["working_set_50"] == 1, l3   # expert2 covers 4/8 = 50%
    assert l3["working_set_90"] == 3, l3   # 4+3=7 <7.2 -> need third
    assert abs(l3["consecutive_overlap_mean"] - (0.5 + 0.5 + 1.0) / 3) < 1e-3, l3  # json rounds to 4dp
    l5 = rep["layers"]["5"]
    assert abs(l5["consecutive_overlap_mean"] - 0.5) < 1e-3, l5  # {7,8}->{7,9}=.5, {7,9}->{7,8}=.5

    sim = rep["cache_simulation"]["3"]
    # slots_per_layer = round(42/3)=14 -> covers all 3 distinct -> hit 1.0 both policies
    assert sim["slots_per_layer"] == 14 and sim["lfu_static_hit_rate"] == 1.0 and sim["lru_hit_rate"] == 1.0, sim
    print(f"ROUTING SYNTHETIC TEST PASS (tmp={tmp})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
