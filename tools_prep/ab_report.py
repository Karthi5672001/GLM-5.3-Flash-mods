#!/usr/bin/env python3
"""Print A/B matrix comparison + routing trace headline stats."""
import json
from pathlib import Path

ARMS = [('arm0_default+prof', '20261212-151735'), ('arm0b_graphs', '20261212-151837'),
        ('arm1_pf1', '20261212-151942'), ('arm2_pf2', '20261212-152045'),
        ('arm3_pf2cpu', '20261212-152148'), ('arm4_promote3', '20261212-152249')]
BASE = Path(r"K:\LM Studio\peasantsmith\glm-baseline")

for name, stamp in ARMS:
    d = json.loads((BASE / stamp / "summary.json").read_text(encoding="utf-8"))
    r = d["runs"][0]
    prof = r.get("prof_ms_per_tok") or {}
    mf = prof.get("moe_fetch", {})
    print(f"{name:18s} dec={r.get('decode_tok_s_from_done')} hit={r.get('vram_hit_pct')} "
          f"slotsV={r.get('tier_vram_slots')} slotsR={r.get('tier_ram_slots')} ramGB={r.get('tier_ram_gb')} "
          f"disk={r.get('disk_reads_per_tok')} diskMs={r.get('disk_ms_per_tok')} cpuMs={r.get('cpu_lane_ms_per_tok')} "
          f"fetchMs={mf.get('ms_per_tok')} fetchPct={mf.get('pct')}")

rep = json.loads(Path("baseline/routing_report.json").read_text(encoding="utf-8"))
print()
print("TRACE: records", rep["total_records"], "top10share", rep["mean_top10pct_share"],
      "overlap", rep["mean_consecutive_overlap"])
print("bytes_estimate:", rep.get("bytes_estimate"))
ws90 = sorted(v["working_set_90"] for v in rep["layers"].values())
print("WS90 per layer min/median/max:", ws90[0], ws90[len(ws90) // 2], ws90[-1], "(288 experts/layer)")
ov = [v["consecutive_overlap_mean"] for v in rep["layers"].values()]
print("overlap per layer min/max:", min(ov), max(ov))
