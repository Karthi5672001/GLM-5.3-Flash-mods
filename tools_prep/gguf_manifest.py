#!/usr/bin/env python3
"""Stdlib-only GGUF header parser -> tensor manifest (CSV + JSON).

Reads ONLY headers (streams, never loads tensor data), so it is safe on
multi-GB shards. Byte lengths are computed from ggml block geometry where
known and cross-checked against inter-tensor offset deltas within each file.

Usage:
  python gguf_manifest.py --out-prefix baseline/model_manifest_run shard1.gguf [shard2 ...]
Writes <prefix>_tensors.csv and <prefix>.json
"""
import argparse
import csv
import json
import re
import struct
import sys
from collections import Counter
from pathlib import Path

# ggml type id -> (name, block_size_elements, bytes_per_block)
# IDs per ggml.h enum (project-maya/ref/upstream-llama.cpp/ggml.h lines 389-433).
# Block sizes marked None are left to the offset-delta fallback (never guessed).
GGML_TYPES = {
    0: ("F32", 1, 4), 1: ("F16", 1, 2), 2: ("Q4_0", 32, 18), 3: ("Q4_1", 32, 20),
    6: ("Q5_0", 32, 22), 7: ("Q5_1", 32, 24), 8: ("Q8_0", 32, 34), 9: ("Q8_1", 32, 36),
    10: ("Q2_K", 256, 84), 11: ("Q3_K", 256, 110), 12: ("Q4_K", 256, 144),
    13: ("Q5_K", 256, 176), 14: ("Q6_K", 256, 210), 15: ("Q8_K", 256, 292),
    16: ("IQ2_XXS", 256, 66), 17: ("IQ2_XS", 256, None), 18: ("IQ3_XXS", 256, 98),
    19: ("IQ1_S", 256, None), 20: ("IQ4_NL", 32, None), 21: ("IQ3_S", 256, None),
    22: ("IQ2_S", 256, 82), 23: ("IQ4_XS", 256, 136), 24: ("I8", 1, 1),
    25: ("I16", 1, 2), 26: ("I32", 1, 4), 27: ("I64", 1, 8), 28: ("F64", 1, 8),
    29: ("IQ1_M", 256, None), 30: ("BF16", 1, 2), 34: ("TQ1_0", 256, 54),
    35: ("TQ2_0", 256, 66), 39: ("MXFP4", 32, 17), 40: ("NVFP4", None, None),
    41: ("Q1_0", None, None), 42: ("Q2_0", None, None),
}

KV_PRIMITIVE = {  # gguf metadata value type -> (struct fmt, size)
    0: ("B", 1), 1: ("b", 1), 2: ("H", 2), 3: ("h", 2), 4: ("I", 4), 5: ("i", 4),
    6: ("f", 4), 7: ("B", 1), 10: ("Q", 8), 11: ("q", 8), 12: ("d", 8),
}
KV_STRING, KV_ARRAY = 8, 9


class Reader:
    def __init__(self, f):
        self.f = f

    def read(self, n):
        data = self.f.read(n)
        if len(data) != n:
            raise EOFError(f"short read: wanted {n}, got {len(data)}")
        return data

    def unpack(self, fmt):
        return struct.unpack(fmt, self.read(struct.calcsize(fmt)))[0]

    def u32(self):
        return self.unpack("<I")

    def u64(self):
        return self.unpack("<Q")

    def gguf_string(self):
        n = self.u64()
        return self.read(n).decode("utf-8", errors="replace") if n else ""

    def kv_value(self, vtype):
        if vtype == KV_STRING:
            return self.gguf_string()
        if vtype == KV_ARRAY:
            etype = self.u32()
            count = self.u64()
            if etype == KV_STRING:
                return [self.gguf_string() for _ in range(count)]
            if etype == KV_ARRAY:  # nested arrays: not expected in v3, handle recursively
                return [self.kv_value(etype) for _ in range(count)]
            fmt, size = KV_PRIMITIVE[etype]
            raw = self.read(size * count)
            return list(struct.unpack(f"<{count}{fmt}", raw)) if count else []
        fmt, size = KV_PRIMITIVE[vtype]
        return self.unpack("<" + fmt)


def align_up(x, alignment):
    return ((x + alignment - 1) // alignment) * alignment if alignment > 0 else x


def parse_gguf(path):
    """Parse one GGUF file's header. Returns dict with metadata + tensor table."""
    path = Path(path)
    file_size = path.stat().st_size
    with open(path, "rb") as f:
        r = Reader(f)
        magic = r.read(4)
        if magic != b"GGUF":
            raise ValueError(f"{path.name}: bad magic {magic!r} (not a GGUF file)")
        version = r.u32()
        tensor_count = r.u64()
        kv_count = r.u64()
        metadata = {}
        for _ in range(kv_count):
            key = r.gguf_string()
            metadata[key] = r.kv_value(r.u32())
        tensors = []
        for _ in range(tensor_count):
            name = r.gguf_string()
            n_dims = r.u32()
            dims = [r.u64() for _ in range(n_dims)]  # stored order (ggml ne order)
            ttype = r.u32()
            offset = r.u64()
            numel = 1
            for d in dims:
                numel *= d
            tensors.append({
                "name": name, "dims": dims, "type_id": ttype,
                "type": GGML_TYPES.get(ttype, (f"TYPE_{ttype}", None, None))[0],
                "offset": offset, "numel": numel,
            })
        header_end = f.tell()
    alignment = int(metadata.get("general.alignment", 32))
    data_start = align_up(header_end, alignment) if version >= 3 else header_end

    # Byte lengths: block-geometry estimate, cross-checked with offset deltas.
    ordered = sorted(tensors, key=lambda t: t["offset"])
    for i, t in enumerate(ordered):
        block_elems = GGML_TYPES.get(t["type_id"], (None, None, None))[1]
        block_bytes = GGML_TYPES.get(t["type_id"], (None, None, None))[2]
        est = None
        if block_elems and block_bytes and t["numel"] % block_elems == 0:
            est = t["numel"] // block_elems * block_bytes
        delta = None
        if i + 1 < len(ordered):
            delta = ordered[i + 1]["offset"] - t["offset"]
        t["byte_length_est"] = est
        t["byte_length_delta"] = delta
        t["byte_length"] = est if est is not None else delta
        t["length_method"] = "block" if est is not None else ("delta" if delta is not None else "unknown")
        t["length_check"] = (
            "n/a" if est is None or delta is None
            else ("match" if delta == est else f"delta-est={delta - est} (incl. padding?)")
        )
        t["file_offset"] = data_start + t["offset"]
        t["shard_file"] = path.name

    return {
        "file": path.name, "file_size_bytes": file_size, "gguf_version": version,
        "alignment": alignment, "data_start": data_start,
        "metadata": metadata, "tensors": tensors,
    }


LAYER_RE = re.compile(r"^blk\.(\d+)\.(.+)$")


def classify(name):
    """Return (layer, role, expert_id) for a tensor name."""
    m = LAYER_RE.match(name)
    if not m:
        return ("", name, "")
    layer, rest = int(m.group(1)), m.group(2)
    core = rest[: -len(".weight")] if rest.endswith(".weight") else rest
    expert = "all_packed" if core.endswith("_exps") else ""
    return (layer, core, expert)


def tensor_rows(parsed_files):
    rows = []
    for pf in parsed_files:
        for t in pf["tensors"]:
            layer, role, expert = classify(t["name"])
            rows.append({
                "name": t["name"], "layer": layer, "role": role, "expert_id": expert,
                "dims": "x".join(str(d) for d in t["dims"]),
                "quant_type": t["type"], "type_id": t["type_id"],
                "shard_file": t["shard_file"], "byte_offset": t["file_offset"],
                "byte_length": t["byte_length"] if t["byte_length"] is not None else "",
                "length_method": t["length_method"], "length_check": t["length_check"],
                "alignment": pf["alignment"],
            })
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("files", nargs="+", help="GGUF shard file(s), shard order")
    ap.add_argument("--out-prefix", required=True, help="output prefix (writes <prefix>_tensors.csv and <prefix>.json)")
    args = ap.parse_args(argv)

    parsed = [parse_gguf(p) for p in args.files]
    rows = tensor_rows(parsed)

    out = Path(args.out_prefix)
    out.parent.mkdir(parents=True, exist_ok=True)
    csv_path = out.with_name(out.name + "_tensors.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else [])
        w.writeheader()
        w.writerows(rows)

    quant_hist = Counter(r["quant_type"] for r in rows)
    manifest = {
        "files": [{"file": p["file"], "size_bytes": p["file_size_bytes"],
                   "gguf_version": p["gguf_version"], "alignment": p["alignment"],
                   "data_start": p["data_start"], "tensor_count": len(p["tensors"])} for p in parsed],
        "metadata_first_file": parsed[0]["metadata"] if parsed else {},
        "quant_histogram": dict(sorted(quant_hist.items())),
        "total_tensors": len(rows),
        "total_tensor_bytes": sum(r["byte_length"] for r in rows if isinstance(r["byte_length"], int)),
        "unknown_length_tensors": [r["name"] for r in rows if r["length_method"] == "unknown"],
        "length_mismatches": [{"name": r["name"], "check": r["length_check"]}
                              for r in rows if r["length_check"] not in ("match", "n/a")],
    }
    json_path = out.with_suffix(".json")
    json_path.write_text(json.dumps(manifest, indent=1, default=str), encoding="utf-8")

    md = manifest["metadata_first_file"]
    print(f"files={len(parsed)} tensors={len(rows)} total_bytes={manifest['total_tensor_bytes']}")
    print(f"arch={md.get('general.architecture')} name={md.get('general.name')}")
    print(f"quant_histogram={manifest['quant_histogram']}")
    print(f"wrote {csv_path} and {json_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
