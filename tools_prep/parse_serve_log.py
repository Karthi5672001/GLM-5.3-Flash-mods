#!/usr/bin/env python3
"""Parse one serve arm: client request timings + engine glm-stat lines.

Usage: parse_serve_log.py ARM_DIR
ARM_DIR contains requests.json (from run_serve_ab.ps1) and engine.log (per-arm copy).
Prints per-request decode tok/s (client wall + stat lines) and arm medians.
"""
import json
import re
import statistics
import sys
from pathlib import Path

STAT_RE = re.compile(
    r"glm stat: decode ([\d.]+) ms/tok \(([\d.]+) tok/s\) \| vram hit ([\d.]+)% \| "
    r"ram fetches ([\d.]+)/tok \| disk ([\d.]+) reads/tok in ([\d.]+) waits/tok, ([\d.]+) ms/tok \| "
    r"promotions ([\d.]+)/tok \| cpu lane ([\d.]+)/tok in ([\d.]+) ms/tok")


def parse_arm(arm):
    arm = Path(arm)
    reqs = json.loads((arm / "requests.json").read_text(encoding="utf-8-sig"))
    text = (arm / "engine.log").read_text(encoding="utf-8", errors="replace") if (arm / "engine.log").exists() else ""
    stats = [m.groups() for m in STAT_RE.finditer(text)]
    # stat lines with >1000 tok/s are zero-token prefill artefacts; drop them
    stats = [s for s in stats if float(s[1]) < 1000]
    print(f"arm {arm.name}: client requests={len(reqs)} engine stat lines={len(stats)}")
    for i, r in enumerate(reqs):
        wall_toks = (r["completion_tokens"] / r["wall_s"]) if r.get("wall_s") else None
        stat = stats[i] if i < len(stats) else None
        print(f"  req{i} {'warmup' if r.get('warmup') else 'timed '} wall={r['wall_s']:.1f}s "
              f"comp={r.get('completion_tokens')} client_tok_s={round(wall_toks, 1) if wall_toks else '-'} "
              f"stat_tok_s={stat[1] if stat else '-'} hit%={stat[2] if stat else '-'}")
    timed = [float(s[1]) for s in stats[1:]] if len(stats) > 1 else []
    client = [r["completion_tokens"] / r["wall_s"] for r in reqs if not r.get("warmup") and r.get("wall_s")]
    print(f"  STAT median (excl warmup): {statistics.median(timed) if timed else None}")
    print(f"  CLIENT median (excl warmup): {round(statistics.median(client),2) if client else None}")
    return 0


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    for arm in argv:
        parse_arm(arm)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
