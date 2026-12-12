#!/usr/bin/env python3
"""Synthetic-fixture test for gguf_manifest.py (stdlib only).

Generates two tiny fake GGUF shards with known tensors/quants, parses them,
and asserts metadata, offsets, data_start alignment, block byte-lengths,
offset-delta cross-checks, and role/layer classification.
Run:  python test_gguf_manifest.py   (exit 0 = pass)
"""
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gguf_manifest as gm


def w_string(buf, s):
    b = s.encode()
    buf += struct.pack("<Q", len(b)) + b


def w_kv(buf, key, vtype, value):
    w_string(buf, key)
    buf += struct.pack("<I", vtype)
    if vtype == 8:  # string
        w_string(buf, value)
    elif vtype == 4:  # uint32
        buf += struct.pack("<I", value)
    else:
        raise ValueError(vtype)


def build_gguf(path, tensors, alignment=32):
    """tensors: list of (name, dims, type_id, numel_bytes). Offsets aligned."""
    buf = bytearray()
    buf += b"GGUF" + struct.pack("<I", 3)
    buf += struct.pack("<Q", len(tensors))
    buf += struct.pack("<Q", 3)
    w_kv(buf, "general.architecture", 8, "glm5-next")
    w_kv(buf, "general.alignment", 4, alignment)
    w_kv(buf, "glm5-next.block_count", 4, 45)
    # tensor infos with aligned offsets
    infos, offset = [], 0
    data_parts = []
    for name, dims, tid, nbytes in tensors:
        offset = gm.align_up(offset, alignment)
        infos.append((name, dims, tid, offset))
        data_parts.append((offset, nbytes))
        offset += nbytes
    for name, dims, tid, off in infos:
        w_string(buf, name)
        buf += struct.pack("<I", len(dims))
        for d in dims:
            buf += struct.pack("<Q", d)
        buf += struct.pack("<IQ", tid, off)
    # pad header to alignment
    buf += b"\x00" * (gm.align_up(len(buf), alignment) - len(buf))
    header_len = len(buf)
    total = header_len + gm.align_up(offset, alignment)
    out = bytearray(b"\x00" * total)
    out[:header_len] = buf
    for off, nbytes in data_parts:
        out[header_len + off: header_len + off + nbytes] = b"\xAB" * nbytes
    Path(path).write_bytes(bytes(out))
    return header_len


def main():
    tmp = Path(tempfile.mkdtemp(prefix="synth_gguf_"))
    # (name, dims(stored order), type_id, data bytes) — sizes divisible by 32 on purpose
    shard_a = [
        ("token_embd.weight", [128, 32], 0, 4096 * 4),                  # F32
        ("blk.0.attn_q.weight", [256, 16], 14, 16 * 210),               # Q6_K
        ("blk.3.ffn_gate_exps.weight", [256, 16, 8], 16, 128 * 66),     # IQ2_XXS
        ("blk.3.ffn_down_exps.weight", [256, 16, 8], 18, 128 * 98),     # IQ3_XXS
    ]
    shard_b = [
        ("blk.4.ffn_down_exps.weight", [256, 16, 4], 22, 64 * 82),      # IQ2_S (ggml id 22)
        ("blk.4.attn_output.weight", [256, 8], 12, 8 * 144),            # Q4_K
    ]
    fa, fb = tmp / "synth-00001-of-00002.gguf", tmp / "synth-00002-of-00002.gguf"
    ha = build_gguf(fa, shard_a)
    build_gguf(fb, shard_b)

    parsed = [gm.parse_gguf(fa), gm.parse_gguf(fb)]
    rows = gm.tensor_rows(parsed)
    by_name = {(r["shard_file"], r["name"]): r for r in rows}

    md = parsed[0]["metadata"]
    assert md["general.architecture"] == "glm5-next", md
    assert parsed[0]["alignment"] == 32
    assert parsed[0]["data_start"] == ha, (parsed[0]["data_start"], ha)
    assert parsed[0]["data_start"] % 32 == 0

    expect = {
        ("synth-00001-of-00002.gguf", "token_embd.weight"): ("F32", 16384),
        ("synth-00001-of-00002.gguf", "blk.0.attn_q.weight"): ("Q6_K", 3360),
        ("synth-00001-of-00002.gguf", "blk.3.ffn_gate_exps.weight"): ("IQ2_XXS", 8448),
        ("synth-00001-of-00002.gguf", "blk.3.ffn_down_exps.weight"): ("IQ3_XXS", 12544),
        ("synth-00002-of-00002.gguf", "blk.4.ffn_down_exps.weight"): ("IQ2_S", 5248),
        ("synth-00002-of-00002.gguf", "blk.4.attn_output.weight"): ("Q4_K", 1152),
    }
    for key, (qtype, nbytes) in expect.items():
        r = by_name[key]
        assert r["quant_type"] == qtype, (key, r)
        assert r["byte_length"] == nbytes, (key, r["byte_length"], nbytes)
        assert r["byte_offset"] % 32 == 0, (key, r["byte_offset"])
        assert r["length_check"] in ("match", "n/a"), (key, r["length_check"])

    r = by_name[("synth-00001-of-00002.gguf", "blk.3.ffn_gate_exps.weight")]
    assert r["layer"] == 3 and r["role"] == "ffn_gate_exps" and r["expert_id"] == "all_packed", r
    r = by_name[("synth-00001-of-00002.gguf", "token_embd.weight")]
    assert r["layer"] == "" and r["expert_id"] == "", r

    print(f"SYNTHETIC TEST PASS: {len(rows)} tensors across 2 shards, tmp={tmp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
