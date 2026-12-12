#!/usr/bin/env python3
"""Extract expert-tensor slices from the Maya-S-v2 GGUF shards (READ-ONLY).

Uses baseline/model_manifest_tensors.csv offsets (verified against file sizes).
The model directory is only ever opened 'rb' and seeked/read — never written;
output is refused inside the model directory.

Packed *_exps tensors in GGUF store experts along the slowest dimension
(ggml ne order [contiguous, rows, n_expert]), so expert e's bytes are a
contiguous chunk: tensor_bytes / n_expert each. A row range selects rows
along the middle dimension within one expert.

Usage:
  extract_fixtures.py --tensor blk.3.ffn_gate_exps.weight --expert 17 --out baseline/fixtures
  extract_fixtures.py --tensor blk.44.ffn_down_exps.weight --expert 5 --rows 0:64 --out baseline/fixtures
  extract_fixtures.py --list "ffn_gate_exps" [--limit 5]
"""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

DEFAULT_MANIFEST = Path(__file__).resolve().parent.parent / "baseline" / "model_manifest_tensors.csv"
DEFAULT_MODEL_DIR = Path(r"K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF")


def load_manifest(manifest_path):
    rows = []
    with open(manifest_path, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            r["byte_offset"] = int(r["byte_offset"])
            r["byte_length"] = int(r["byte_length"]) if r["byte_length"] else None
            r["dims_list"] = [int(x) for x in r["dims"].split("x")] if r["dims"] else []
            rows.append(r)
    return rows


def find_tensor(rows, name):
    for r in rows:
        if r["name"] == name:
            return r
    raise KeyError(f"tensor not found in manifest: {name}")


def expert_slice(row, expert, row_range=None):
    """Return (file_offset, length) for one expert (optionally a row range within it)."""
    dims = row["dims_list"]
    if len(dims) < 3:
        raise ValueError(f"{row['name']}: dims {dims} have no expert dimension")
    n_expert = dims[-1]
    if not (0 <= expert < n_expert):
        raise ValueError(f"expert {expert} out of range 0..{n_expert - 1} for {row['name']}")
    total = row["byte_length"]
    if total is None or total % n_expert != 0:
        raise ValueError(f"{row['name']}: tensor bytes {total} not divisible by n_expert {n_expert}")
    per_expert = total // n_expert
    offset = row["byte_offset"] + expert * per_expert
    length = per_expert
    if row_range is not None:
        start, count = row_range
        n_rows = dims[1]
        if start < 0 or count <= 0 or start + count > n_rows:
            raise ValueError(f"rows {start}:{count} out of range for n_rows={n_rows}")
        if per_expert % n_rows != 0:
            raise ValueError(f"{row['name']}: per-expert bytes {per_expert} not divisible by rows {n_rows}")
        row_bytes = per_expert // n_rows
        offset += start * row_bytes
        length = count * row_bytes
    return offset, length


def read_slice(model_dir, shard_file, offset, length):
    path = Path(model_dir) / shard_file
    size = path.stat().st_size
    if offset < 0 or offset + length > size:
        raise ValueError(f"slice [{offset}, {offset + length}) outside {path.name} ({size} B)")
    with open(path, "rb") as f:
        f.seek(offset)
        return f.read(length)


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def extract(manifest_path, model_dir, tensor_name, expert, row_range, out_dir):
    out_dir = Path(out_dir)
    model_dir = Path(model_dir)
    if out_dir.resolve() == model_dir.resolve() or model_dir.resolve() in out_dir.resolve().parents:
        raise ValueError("refusing to write fixtures inside the model directory")
    rows = load_manifest(manifest_path)
    row = find_tensor(rows, tensor_name)
    offset, length = expert_slice(row, expert, row_range)
    data = read_slice(model_dir, row["shard_file"], offset, length)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = tensor_name.replace("/", "_")
    if row_range is not None:
        stem += f"_rows{row_range[0]}-{row_range[0] + row_range[1]}"
    fname = f"{stem}_expert{expert}.bin"
    (out_dir / fname).write_bytes(data)
    sidecar = {
        "tensor": tensor_name,
        "role": row["role"],
        "layer": row["layer"],
        "expert_id": expert,
        "dims_stored_order": row["dims_list"],
        "quant_type": row["quant_type"],
        "shard_file": row["shard_file"],
        "file_offset": offset,
        "byte_length": length,
        "sha256": sha256_hex(data),
        "file": fname,
        "row_range": list(row_range) if row_range else None,
    }
    (out_dir / (fname + ".json")).write_text(json.dumps(sidecar, indent=1), encoding="utf-8")
    return sidecar


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    ap.add_argument("--model-dir", default=str(DEFAULT_MODEL_DIR))
    ap.add_argument("--tensor")
    ap.add_argument("--expert", type=int, default=0)
    ap.add_argument("--rows", help="START:COUNT along rows dim within the expert, e.g. 0:64")
    ap.add_argument("--out", default="baseline/fixtures")
    ap.add_argument("--list", metavar="SUBSTR", help="list tensors whose name contains SUBSTR and exit")
    ap.add_argument("--limit", type=int, default=1000000)
    a = ap.parse_args(argv)

    rows = load_manifest(a.manifest)
    if a.list:
        hits = [r for r in rows if a.list in r["name"]]
        for r in hits[: a.limit]:
            print(f"{r['name']}\t{r['quant_type']}\tdims={r['dims']}\tbytes={r['byte_length']}\t{r['shard_file']}")
        print(f"-- {len(hits)} tensors match {a.list!r} (showing {min(len(hits), a.limit)})")
        return 0
    if not a.tensor:
        ap.error("--tensor is required (or use --list)")
    row_range = None
    if a.rows:
        s, c = a.rows.split(":")
        row_range = (int(s), int(c))
    sidecar = extract(a.manifest, a.model_dir, a.tensor, a.expert, row_range, a.out)
    print(f"extracted {sidecar['file']} ({sidecar['byte_length']} B, sha256 {sidecar['sha256'][:16]}...) "
          f"from {sidecar['shard_file']}@{sidecar['file_offset']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
