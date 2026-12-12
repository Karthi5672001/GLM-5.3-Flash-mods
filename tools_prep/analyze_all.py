#!/usr/bin/env python3
"""Re-derive session measurements from captured logs (background analysis).

1) Every summary.json under work-root baseline/ and K: glm-baseline/:
   decode tok/s from DONE, prefill tok/s from DONE prompt_ms.
2) Long-context matrix table (known batch stamps).
3) Re-export Nsight stats from retained p2_decode.nsys-rep (sqlite was deleted
   in cleanup; nsys stats regenerates reports from the rep).
Writes baseline/analysis_long_context.txt and prints it.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "baseline" / "analysis_long_context.txt"
NSYS = r"C:\Program Files\NVIDIA Corporation\Nsight Systems 2026.1.3\target-windows-x64\nsys.exe"
REP = Path(r"K:\LM Studio\peasantsmith\glm-baseline\nsys\20261212-151437\p2_decode.nsys-rep")

LONG = {
    "20261212-171840": (8192, "stock"), "20261212-171937": (8192, "combo"),
    "20261212-172035": (32768, "stock"), "20261212-172140": (32768, "combo"),
    "20261212-172244": (131072, "stock"), "20261212-172419": (131072, "combo"),
}


def run_row(batch_dir):
    sj = Path(batch_dir) / "summary.json"
    if not sj.exists():
        return None
    d = json.loads(sj.read_text(encoding="utf-8"))
    r = d["runs"][0]
    prefill = None
    if r.get("done_prompt_ms") and r.get("prompt_tokens"):
        prefill = r["prompt_tokens"] / (r["done_prompt_ms"] / 1000.0)
    return {
        "batch": Path(batch_dir).name,
        "decode_done": r.get("decode_tok_s_from_done"),
        "decode_stat": r.get("decode_tok_s"),
        "prefill_done": round(prefill, 1) if prefill else None,
        "done_prompt_ms": r.get("done_prompt_ms"),
        "done_decode_ms": r.get("done_decode_ms"),
        "prompt_tokens": r.get("prompt_tokens"),
        "hit": r.get("vram_hit_pct"),
        "slotsV": r.get("tier_vram_slots"),
        "slotsR": r.get("tier_ram_slots"),
        "ramGB": r.get("tier_ram_gb"),
        "disk": r.get("disk_reads_per_tok"),
        "cpuMs": r.get("cpu_lane_ms_per_tok"),
    }


def main():
    lines = ["=== LONG-CONTEXT MATRIX (DONE-line rates) ==="]
    rows = {}
    for stamp, (size, cfg) in LONG.items():
        row = run_row(Path(r"K:\LM Studio\peasantsmith\glm-baseline") / stamp)
        rows[(size, cfg)] = row
        if row:
            lines.append(f"{size:>7} tok {cfg:6s} prefill={row['prefill_done']} tok/s "
                         f"(prompt_ms={row['done_prompt_ms']}) decode={row['decode_done']} tok/s "
                         f"(decode_ms={row['done_decode_ms']}) hit={row['hit']}% slotsV={row['slotsV']} slotsR={row['slotsR']}")
    lines.append("")
    lines.append("=== ALL BATCHES (first run of each summary.json) ===")
    found = []
    for base in [ROOT / "baseline", Path(r"K:\LM Studio\peasantsmith\glm-baseline")]:
        if base.exists():
            found += sorted(base.glob("*/summary.json"))
    for sj in found:
        row = run_row(sj.parent)
        if row and row["decode_done"] is not None:
            lines.append(f"{row['batch']:16s} dec={row['decode_done']} prefill={row['prefill_done']} "
                         f"hit={row['hit']} slotsV={row['slotsV']}")
    text = "\n".join(lines) + "\n"
    OUT.write_text(text, encoding="utf-8")
    print(text)

    if REP.exists():
        print("=== NSIGHT RE-EXPORT ===", flush=True)
        for rep_name, fname in [("cuda_gpu_kern_sum", "kern_sum.txt"),
                                ("cuda_gpu_mem_time_sum", "mem_time.txt"),
                                ("cuda_gpu_mem_size_sum", "mem_size.txt")]:
            outp = ROOT / "baseline" / fname
            proc = subprocess.run([NSYS, "stats", "--report", rep_name, str(REP)],
                                  capture_output=True, text=True, timeout=1200)
            outp.write_text(proc.stdout + proc.stderr, encoding="utf-8", errors="replace")
            print(f"wrote {outp} ({outp.stat().st_size} B)", flush=True)
    else:
        print(f"nsys rep missing: {REP}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
