#!/usr/bin/env python3
"""Synthetic test for extract_fixtures.py against a fake shard + manifest.
Run: python test_extract_fixtures.py  (exit 0 = pass)
"""
import csv
import hashlib
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extract_fixtures as ef


def main():
    tmp = Path(tempfile.mkdtemp(prefix="fixtures_"))
    model_dir = tmp / "model"
    model_dir.mkdir()
    # fake shard: 20000 bytes, byte i = i % 251
    shard_name = "fake-00001-of-00002.gguf"
    data = bytes(i % 251 for i in range(20000))
    (model_dir / shard_name).write_bytes(data)

    # tensor: dims [256, 16, 8] (256 elems/row, 16 rows, 8 experts), IQ2_XXS: 8448 B
    manifest = tmp / "manifest.csv"
    with open(manifest, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["name", "layer", "role", "expert_id", "dims",
                                           "quant_type", "type_id", "shard_file", "byte_offset",
                                           "byte_length", "length_method", "length_check", "alignment"])
        w.writeheader()
        w.writerow({"name": "blk.3.ffn_gate_exps.weight", "layer": 3, "role": "ffn_gate_exps",
                    "expert_id": "all_packed", "dims": "256x16x8", "quant_type": "IQ2_XXS",
                    "type_id": 16, "shard_file": shard_name, "byte_offset": 3200,
                    "byte_length": 8448, "length_method": "block", "length_check": "match",
                    "alignment": 32})

    out = tmp / "out"
    sc = ef.extract(manifest, model_dir, "blk.3.ffn_gate_exps.weight", expert=3, row_range=None, out_dir=out)
    expect_off = 3200 + 3 * (8448 // 8)
    expect = data[expect_off:expect_off + 1056]
    got = (out / sc["file"]).read_bytes()
    assert got == expect, "expert slice bytes mismatch"
    assert sc["sha256"] == hashlib.sha256(expect).hexdigest()
    assert sc["file_offset"] == expect_off and sc["byte_length"] == 1056

    # row range within expert 3: rows 4..6 (3 rows x 66 B)
    sc2 = ef.extract(manifest, model_dir, "blk.3.ffn_gate_exps.weight", expert=3,
                     row_range=(4, 3), out_dir=out)
    expect2 = data[expect_off + 4 * 66: expect_off + 7 * 66]
    assert (out / sc2["file"]).read_bytes() == expect2, "row-range slice mismatch"
    assert sc2["byte_length"] == 198

    # refusal: writing inside model dir must fail
    try:
        ef.extract(manifest, model_dir, "blk.3.ffn_gate_exps.weight", 0, None, model_dir / "sub")
        raise AssertionError("expected refusal to write inside model dir")
    except ValueError:
        pass

    # real manifest parses (if present) — count expert tensors
    real = Path(__file__).resolve().parent.parent / "baseline" / "model_manifest_tensors.csv"
    if real.exists():
        rows = ef.load_manifest(real)
        exps = [r for r in rows if r["role"].endswith("_exps")]
        assert len(exps) == 129, len(exps)  # 42 trunk x3 + MTP blk45 x3
        print(f"real manifest: {len(exps)} *_exps tensors OK")
    print(f"FIXTURE EXTRACTION TEST PASS (tmp={tmp})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
