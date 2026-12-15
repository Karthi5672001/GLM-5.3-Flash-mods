#!/usr/bin/env python3
"""Parse baseline run folders -> summary.json + summary.md (locked schema, plan section 5).

Engine log formats differ; the regex table below is intentionally extensible.
Unknown fields stay null (never guessed). Peaks come from samples.csv written
by run_baseline.ps1. Generation output hash uses generated_text.txt when the
engine writes one, else the full stdout log (labelled by field name).

Usage: python parse_summary.py --batch baseline\\<timestamp> [--batch ...]
"""
import argparse
import csv
import hashlib
import json
import re
import statistics
import sys
from pathlib import Path

FIELDS = [
    "run_id", "timestamp", "git_commit", "engine_build_id", "prompt_file", "prompt_sha256",
    "prompt_tokens", "gen_tokens", "greedy", "load_s", "ttft_s", "prefill_tok_s",
    "decode_tok_s", "inter_token_p50_ms", "inter_token_p95_ms", "inter_token_p99_ms",
    "output_sha256", "first_divergence_vs_first_run", "peak_vram_mb", "peak_ram_used_gb",
    "commit_peak_used_gb", "gpu_power_w_max", "gpu_temp_c_max", "wall_s", "exit_code",
    "env_snapshot_ref", "pagefile_config", "free_ram_before_gb",
]

PATTERNS = {  # field -> regexes tried in order, last match wins, group(1)=value
    "decode_tok_s": [
        r"decode[^\n]{0,80}?([\d.]+)\s*(?:tok/s|tokens/s|t/s)",
        r"([\d.]+)\s*tokens?/s[^\n]{0,40}decode",
        r"generated[^\n]{0,80}?([\d.]+)\s*(?:tok/s|tokens/s)",
    ],
    "prefill_tok_s": [
        r"(?:prefill|prompt processing|pp)[^\n]{0,80}?([\d.]+)\s*(?:tok/s|tokens/s|t/s)",
    ],
    "ttft_s": [
        r"(?:time to first token|ttft)[^\d\n]{0,30}([\d.]+)\s*(ms|s)\b",
        r"first token[^\d\n]{0,30}([\d.]+)\s*(ms|s)\b",
    ],
    "load_s": [
        r"(?:model load|loading[^\n]{0,30}took|load time)[^\d\n]{0,30}([\d.]+)\s*(ms|s)\b",
    ],
    "prompt_tokens": [r"prompt[^\n]{0,40}?(\d+)\s*tokens"],
    "gen_tokens": [r"generated[^\n]{0,40}?(\d+)\s*tokens", r"(\d+)\s*output tokens"],
}


def last_match(patterns, text):
    best = None
    for pat in patterns:
        for m in re.finditer(pat, text, flags=re.I):
            best = m
    return best


def to_seconds(m):
    v = float(m.group(1))
    return v / 1000.0 if (m.lastindex and m.lastindex >= 2 and (m.group(2) or "").lower() == "ms") else v


def sha256_file(p):
    h = hashlib.sha256()
    h.update(Path(p).read_bytes())
    return h.hexdigest()


def sample_peaks(run_dir):
    out = {"peak_vram_mb": None, "gpu_power_w_max": None, "gpu_temp_c_max": None,
           "peak_ram_used_gb": None, "commit_peak_used_gb": None}
    csv_path = Path(run_dir) / "samples.csv"
    if not csv_path.exists():
        return out
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8-sig")))
    def mx(key):
        vals = []
        for r in rows:
            try:
                vals.append(float(r[key]))
            except (KeyError, TypeError, ValueError):
                pass
        return max(vals) if vals else None
    out["peak_vram_mb"] = mx("vram_used_mib")
    out["gpu_power_w_max"] = mx("gpu_power_w")
    out["gpu_temp_c_max"] = mx("gpu_temp_c")
    # free_phys_gb decreasing => RAM used rising; total unknown here, report min-free based peak
    # against the batch env snapshot when available (filled in by caller if present).
    out["_free_phys_min_gb"] = mx_free(rows)
    out["_commit_free_min_gb"] = mx_free(rows, "commit_free_gb")
    return out


def mx_free(rows, key="free_phys_gb"):
    vals = []
    for r in rows:
        try:
            vals.append(float(r[key]))
        except (KeyError, TypeError, ValueError):
            pass
    return min(vals) if vals else None


def first_word_divergence(a_words, b_words):
    for i, (x, y) in enumerate(zip(a_words, b_words)):
        if x != y:
            return i
    return None if len(a_words) == len(b_words) else min(len(a_words), len(b_words))


def parse_run(run_dir, env_ref=""):
    run_dir = Path(run_dir)
    row = {k: None for k in FIELDS}
    row["run_id"] = run_dir.name
    meta = {}
    meta_path = run_dir / "engine_run.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    row["timestamp"] = meta.get("started")
    row["git_commit"] = meta.get("git_commit")
    row["prompt_file"] = meta.get("prompt_file")
    row["prompt_sha256"] = meta.get("prompt_sha256")
    row["greedy"] = True  # baseline protocol: temp=0 in engine args (verified at run time)
    row["wall_s"] = meta.get("wall_s")
    row["exit_code"] = meta.get("exit_code")
    row["env_snapshot_ref"] = env_ref

    stdout_path = run_dir / "stdout.txt"
    stderr_path = run_dir / "stderr.txt"
    text = stdout_path.read_text(encoding="utf-8", errors="replace") if stdout_path.exists() else ""
    if stderr_path.exists():  # Maya writes stats/timing lines to stderr
        text += "\n" + stderr_path.read_text(encoding="utf-8", errors="replace")
    for field, pats in PATTERNS.items():
        m = last_match(pats, text)
        if m:
            if field in ("ttft_s", "load_s"):
                row[field] = to_seconds(m)
            elif field in ("prompt_tokens", "gen_tokens"):
                row[field] = int(m.group(1))
            else:
                row[field] = float(m.group(1))

    gen_path = run_dir / "generated_text.txt"
    if gen_path.exists():
        row["output_sha256"] = sha256_file(gen_path)
        row["_output_words"] = gen_path.read_text(encoding="utf-8", errors="replace").split()
    elif stdout_path.exists():
        row["output_sha256"] = sha256_file(stdout_path)
        row["_output_words"] = text.split()

    # DONE line: DONE <gen> <prompt> <prompt_ms> <decode_ms> <finish> ...
    m = re.search(r"^DONE\s+(\d+)\s+(\d+)\s+([\d.]+)\s+([\d.]+)", text, flags=re.M)
    if m:
        row["done_gen_tokens"] = int(m.group(1))
        row["prompt_tokens"] = int(m.group(2))
        row["gen_tokens"] = int(m.group(1))
        row["done_prompt_ms"] = float(m.group(3))
        row["done_decode_ms"] = float(m.group(4))
        if m.group(4) and float(m.group(4)) > 0:
            row["decode_tok_s_from_done"] = round(int(m.group(1)) / (float(m.group(4)) / 1000.0), 3)

    # glm stat line (tier behaviour per token)
    m = re.search(
        r"glm stat: decode ([\d.]+) ms/tok \(([\d.]+) tok/s\) \| vram hit ([\d.]+)% \| "
        r"ram fetches ([\d.]+)/tok \| disk ([\d.]+) reads/tok in ([\d.]+) waits/tok, ([\d.]+) ms/tok \| "
        r"promotions ([\d.]+)/tok \| cpu lane ([\d.]+)/tok in ([\d.]+) ms/tok", text)
    if m:
        (row["stat_ms_per_tok"], row["decode_tok_s_stat"], row["vram_hit_pct"],
         row["ram_fetches_per_tok"], row["disk_reads_per_tok"], row["disk_waits_per_tok"],
         row["disk_ms_per_tok"], row["promotions_per_tok"], row["cpu_lane_per_tok"],
         row["cpu_lane_ms_per_tok"]) = [float(x) for x in m.groups()]
        if row.get("decode_tok_s") is None and row.get("decode_tok_s_stat") is not None:
            row["decode_tok_s"] = row["decode_tok_s_stat"]

    # INFO line (tier sizing at load)
    m = re.search(r"expert_slots=(\d+).*?vram_slots=(\d+) vram_gb=([\d.]+) ram_slots=(\d+) ram_gb=([\d.]+)", text)
    if m:
        row["tier_expert_slots"] = int(m.group(1))
        row["tier_vram_slots"] = int(m.group(2))
        row["tier_vram_gb"] = float(m.group(3))
        row["tier_ram_slots"] = int(m.group(4))
        row["tier_ram_gb"] = float(m.group(5))

    # glm fast prof breakdown: "  <stage>  <ms>/token  <pct>%"
    prof = {}
    for mm in re.finditer(r"^\s{2}([a-z_0-9]+)\s+([\d.]+) ms/token\s+([\d.]+)%", text, flags=re.M):
        prof[mm.group(1)] = {"ms_per_tok": float(mm.group(2)), "pct": float(mm.group(3))}
    if prof:
        row["prof_ms_per_tok"] = prof

    peaks = sample_peaks(run_dir)
    row["peak_vram_mb"] = peaks["peak_vram_mb"]
    row["gpu_power_w_max"] = peaks["gpu_power_w_max"]
    row["gpu_temp_c_max"] = peaks["gpu_temp_c_max"]
    row["_extra"] = {k: peaks[k] for k in ("_free_phys_min_gb", "_commit_free_min_gb")}
    return row


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--batch", nargs="+", required=True, help="baseline batch folder(s)")
    args = ap.parse_args(argv)

    all_rows = []
    for batch in args.batch:
        batch = Path(batch)
        env_path = batch / "environment.json"
        rows = []
        for run_dir in sorted(p for p in batch.iterdir() if p.is_dir()):
            row = parse_run(run_dir, env_ref=str(env_path))
            words = row.pop("_output_words", [])
            extra = row.pop("_extra", {})
            if rows:
                row["first_divergence_vs_first_run"] = first_word_divergence(
                    rows[0].get("_words", []), words)
            row["_words"] = words
            row["_free_phys_min_gb"] = extra.get("_free_phys_min_gb")
            row["_commit_free_min_gb"] = extra.get("_commit_free_min_gb")
            rows.append(row)
        # derived RAM/commit peaks need totals from env snapshot
        phys_total = commit_limit = None
        pagefile_cfg = None
        free_before = None
        if env_path.exists():
            env = json.loads(env_path.read_text(encoding="utf-8-sig"))
            phys_total = env.get("phys_total_gb")
            commit_limit = env.get("commit_limit_gb")
            pagefile_cfg = env.get("pagefile_setting")
            free_before = env.get("phys_free_gb")
        for r in rows:
            if phys_total is not None and r.get("_free_phys_min_gb") is not None:
                r["peak_ram_used_gb"] = round(phys_total - r["_free_phys_min_gb"], 2)
            if commit_limit is not None and r.get("_commit_free_min_gb") is not None:
                r["commit_peak_used_gb"] = round(commit_limit - r["_commit_free_min_gb"], 2)
            r["pagefile_config"] = pagefile_cfg
            r["free_ram_before_gb"] = free_before
            r.pop("_words", None); r.pop("_free_phys_min_gb", None); r.pop("_commit_free_min_gb", None)
        warm = [r for r in rows if not str(r["run_id"]).endswith("cold")]
        decodes = [r["decode_tok_s"] for r in warm if r["decode_tok_s"]]
        summary = {
            "batch": str(batch),
            "runs": rows,
            "warm_decode_median_tok_s": statistics.median(decodes) if decodes else None,
            "warm_decode_min_tok_s": min(decodes) if decodes else None,
            "warm_decode_max_tok_s": max(decodes) if decodes else None,
        }
        (batch / "summary.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
        lines = [f"# Baseline summary — {batch}", "",
                 "| run | decode tok/s | ttft s | peak VRAM MiB | wall s | exit |",
                 "|---|---|---|---|---|---|"]
        for r in rows:
            def f(v, nd=2):
                return "-" if v is None else f"{v:.{nd}f}" if isinstance(v, float) else str(v)
            lines.append(f"| {r['run_id']} | {f(r['decode_tok_s'])} | {f(r['ttft_s'])} | "
                         f"{f(r['peak_vram_mb'],0)} | {f(r['wall_s'],1)} | {r['exit_code']} |")
        lines += ["", f"warm median decode: {summary['warm_decode_median_tok_s']} tok/s "
                  f"(min {summary['warm_decode_min_tok_s']}, max {summary['warm_decode_max_tok_s']})"]
        (batch / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"batch {batch}: {len(rows)} runs -> summary.json/.md")
        all_rows.extend(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
