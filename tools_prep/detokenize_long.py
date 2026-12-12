#!/usr/bin/env python3
"""Detokenize a long_prompt_<N>.txt token file back to text (serve API input)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "project-maya" / "tools"))
import strata_tokenizer as ST  # noqa: E402

TOK_DIR = r"K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF\pack\tokenizer"


def main():
    src, dst = sys.argv[1], sys.argv[2]
    ids = [int(x) for x in Path(src).read_text().split(",") if x.strip()]
    tok = ST.Tokenizer.from_dir(TOK_DIR)
    text = tok.decode(ids)
    Path(dst).write_text(text, encoding="utf-8")
    print(f"{src}: {len(ids)} tokens -> {dst} ({len(text)} chars)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
