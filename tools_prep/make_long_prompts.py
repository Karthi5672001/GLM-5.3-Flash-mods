#!/usr/bin/env python3
"""Build long-context token prompts (8K/32K/128K) from repo text (code-dev-like context).

Concatenates Maya README + docs + selected headers, tokenizes with Maya's own
tokenizer, slices to exact token counts. Raw-completion protocol (same as locked
prompts). Output: baseline/long_prompt_{8192,32768,131072}.txt (comma token ids).
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "project-maya" / "tools"))
import strata_tokenizer as ST  # noqa: E402

REPO = ROOT / "project-maya"
TOK_DIR = r"K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF\pack\tokenizer"


def corpus_text():
    parts = []
    files = [REPO / "README.md"]
    files += sorted((REPO / "docs").glob("*.md"))
    files += sorted((REPO / "src" / "core").glob("*.hpp"))[:12]
    files += sorted((REPO / "include" / "maya" / "core").glob("*.hpp"))[:12] if (REPO / "include").exists() else []
    for f in files:
        try:
            parts.append(f"\n\n# FILE: {f.relative_to(REPO)}\n\n" + f.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass
    return "".join(parts)


def main():
    text = corpus_text()
    print(f"corpus chars={len(text)}")
    tok = ST.Tokenizer.from_dir(TOK_DIR)
    ids = tok.encode(text)
    print(f"tokens={len(ids)}")
    for n in (8192, 32768, 131072, 262144):
        if len(ids) < n:
            print(f"skip {n}: only {len(ids)} tokens")
            continue
        out = ROOT / "baseline" / f"long_prompt_{n}.txt"
        out.write_text(",".join(str(i) for i in ids[:n]), encoding="utf-8")
        print(f"wrote {out} ({n} tokens)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
