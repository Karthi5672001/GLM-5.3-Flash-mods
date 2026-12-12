#!/usr/bin/env python3
"""Compare baseline batch summaries -> one table (decode DONE, hit, slots, fetch prof)."""
import json
import statistics
import sys
from pathlib import Path


def main(argv):
    for batch in argv:
        d = json.loads((Path(batch) / "summary.json").read_text(encoding="utf-8"))
        decs = [r.get("decode_tok_s_from_done") for r in d["runs"] if r.get("decode_tok_s_from_done")]
        r0 = d["runs"][0]
        prof = r0.get("prof_ms_per_tok") or {}
        mf = prof.get("moe_fetch", {})
        pf = (r0.get("prompt_tokens") / (r0["done_prompt_ms"] / 1000.0)) if r0.get("done_prompt_ms") and r0.get("prompt_tokens") else None
        print(f"{Path(batch).name}: decodeDONE={decs} median={statistics.median(decs) if decs else None} "
              f"prefillDONE={round(pf, 1) if pf else None} "
              f"hit={r0.get('vram_hit_pct')} slotsV={r0.get('tier_vram_slots')} slotsR={r0.get('tier_ram_slots')} "
              f"ramGB={r0.get('tier_ram_gb')} fetchMs={mf.get('ms_per_tok')} fetchPct={mf.get('pct')} "
              f"cpuMs={r0.get('cpu_lane_ms_per_tok')} disk={r0.get('disk_reads_per_tok')}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
