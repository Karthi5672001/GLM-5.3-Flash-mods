#!/usr/bin/env python3
"""Print per-stage prof breakdown (ms/tok) from summary.json runs."""
import json
import sys
from pathlib import Path


def main(argv):
    for batch in argv:
        d = json.loads((Path(batch) / "summary.json").read_text(encoding="utf-8"))
        for r in d["runs"]:
            prof = r.get("prof_ms_per_tok") or {}
            print(f"== {Path(batch).name}/{r['run_id']} decDONE={r.get('decode_tok_s_from_done')} "
                  f"hit={r.get('vram_hit_pct')} disk={r.get('disk_reads_per_tok')} slotsV={r.get('tier_vram_slots')}")
            for name, v in sorted(prof.items(), key=lambda kv: -kv[1]["ms_per_tok"]):
                print(f"   {name:18s} {v['ms_per_tok']:8.3f} ms/tok ({v['pct']}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
