#!/usr/bin/env python3
"""Tokenize a locked prompt with Maya's own tokenizer (project-maya/tools/strata_tokenizer.py).

Protocol (locked for baseline comparability): raw completion tokens = Tokenizer.encode(text),
NO chat template, NO added BOS. Token count/first ids are printed and frozen in the tokens file.

Usage:
  tokenize_prompt.py --in prompts/prompt_a.txt --out baseline/tokens_prompt_a.txt
  tokenize_prompt.py --decode-ids FILE   # detokenize a comma/space separated id file to stdout
"""
import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "project-maya" / "tools"))
import strata_tokenizer as ST  # noqa: E402

DEFAULT_TOK = r"K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF\pack\tokenizer"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--in", dest="inp")
    ap.add_argument("--out")
    ap.add_argument("--tokenizer-dir", default=DEFAULT_TOK)
    ap.add_argument("--decode-ids")
    a = ap.parse_args()

    tok = ST.Tokenizer.from_dir(a.tokenizer_dir)
    if a.decode_ids:
        ids = [int(x) for x in Path(a.decode_ids).read_text().replace(",", " ").split() if x.strip()]
        print(tok.decode(ids))
        return 0
    text = Path(a.inp).read_text(encoding="utf-8")
    ids = tok.encode(text)
    Path(a.out).write_text(",".join(str(i) for i in ids), encoding="utf-8")
    print(f"{a.inp}: {len(ids)} tokens, sha256-file={hashlib.sha256(Path(a.out).read_bytes()).hexdigest()[:16]}... -> {a.out}")
    print(f"first10={ids[:10]} last5={ids[-5:]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
