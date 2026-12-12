# Baseline notes — GLM-5.3-Flash Maya-S-v2 on RTX 5090 / Windows (2026-12-11)

Plan: C:\Users\Karthi\.opencode\plan\pre-download-prep-plan.md. Runtime: mw00/project-maya
@ f509cbac066915541aa2779a9df7030114a7dbdf (v1.2.11), pristine tree (git status clean).

## P0 Integrity — PASS
- verify_shards.py: all 3 shards size + SHA-256 OK (hashes in plan section 0).
- gguf_manifest.py (stdlib parser, synthetic-tested): 1412 tensors, tensor bytes
  96,459,070,840 + headers/padding 9,521,416 = exact file total 96,468,592,256.
- Quant histogram (bytes): IQ2_XXS gate/up x84 = 52.32 GB; IQ2_S down x34 = 26.31 GB;
  IQ3_XXS down x8 (first/last 4 MoE layers) = 7.40 GB; Q6_K x349 = 7.23 GB;
  MTP blk45: Q2_K gate/up x2 = 1.59 GB, Q3_K down x1 = 1.04 GB; Q8_0 x218 = 0.22 GB; F32 x716 = 0.36 GB.
  Trunk experts = 86.03 GB / 12096 = ~7.11 MB per expert; ~2.39 GB touched per token if all fetched.
- Metadata confirmed: arch glm5-next, block_count 46 (45 trunk + 1 NextN), leading_dense 3,
  experts 288, used 8, shared 1, embd 4096, expert_ff 2048, dense_ff 12288, mHC x4,
  KDA layers 34 (head_count_kv==0), DSA indexer top_k 2048 (pools), swiglu_clamp 10.0 all layers,
  vocab 154880, context 1048576. Maya recipe string in model_manifest.json metadata.
- Manifests: baseline/model_manifest.json + model_manifest_tensors.csv; env: baseline/environment.json.

## Setup (reference build) — GO
- START-MAYA.bat --check PASS (5090, CUDA 13.3, driver 621.40, VS18, CMake 4.4, Python 3.14.6 venv).
- --setup --yes --plain --no-start --gguf-dir K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF
  --model Maya-S-v2-IQ2_XXS: engine compiled sm_120 (210 files, 3:06) -> build\maya.exe (103 MiB);
  pack built in place at K:\...\pack (dense.bin 900 MiB, index 1257 tensors, experts stay in GGUF);
  vision encoder built; config maya-maya-s-v2-iq2_xxs.json (ctx 32768, expert-cache auto,
  prefill auto, kv-streaming on, expert-profile, ablate file loaded but default OFF, draft=mtp).
- Note: K: root folder creation is ACL-denied for this process; work root is the C: workspace
  (C free 27.6 GB, K free 32.9 GB post-setup). Model folder on K: is read-only for our scripts
  except Maya's own pack/vision writes (its designed location).

## P1 Smoke (PRE-pagefile-fix — correctness only, NOT a speed baseline)
Batch baseline\20261211-120137\run01 (failed-arg attempts 120114/120125 kept as immutable logs).
Protocol: maya.exe --glm-pack K:\...\pack --tokens-file tokens_prompt_a.txt (96 tok, greedy,
--max-new 32 --max-context 32768 --expert-cache auto --prefill auto --kv-streaming on
--expert-profile ... --ablate ... --ablate-default off --stats), MAYA_GLM_PROF=1. mtp=0 in this mode.
- Load: tiers warm 2711 experts (19.3 GB) in 6 s. VRAM pool 2813 slots / 18.6 GB (50-91/layer);
  dense weights 6.86 GB, KV 0.45 GB @32K.
- **RAM tier: 32 slots / 0.22 GB pinned — commit limit (RAM+9 GB pagefile) caps it 46 GB below
  free RAM; engine warns: enlarge pagefile by >=50 GB and restart (issue #20).**
- Decode: 4.49 tok/s (222.8 ms/tok). glm stat: vram hit 59.70%, disk 130.44 reads/tok,
  121.62 ms/tok disk wait, promotions 87.44/tok, cpu lane 0. Prefill 19 tok/s, 31.5 GB copied from disk.
- glm fast prof (31 tok): moe_fetch 212.8 ms/tok (93.4%); moe_gate_up 1.46; moe_down 1.01;
  kda_proj_mv 2.80 + kda_out_mv 1.08 + kda_rec 0.45 + kda_prep 0.44; dsa_* ~1.9 total; rest <0.6 each.
  CPU lane calibration: 0.220 ms/expert CPU (8 thr) vs 0.134 ms PCIe.
- Output coherent: continuation repeats prompt paragraph (expected). gen ids in run01/gen_ids.txt.
- Samples: peak VRAM 30617 MiB, max power 151.7 W (disk-bound), min free RAM 48.7 GB.

## Gates / next
- G3 pagefile: MUST fix before P2 baseline (engine: +>=50 GB; --check: custom >=40 GB).
  Recommend 64 GB custom pagefile on a drive with space (needs freeing: K 32.9 GB free is NOT
  enough for 64 GB; C 27.6 GB also not) or 48 GB on K: after freeing ~16 GB more. Then REBOOT.
- G4: lossless primary (default). Drafting: generate-mode mtp=0; Maya --bench/serving may draft —
  record config per run; A/B drafting later as a variable.
- P2 (after reboot): Prompt B (576 tok) greedy --max-new 512, 1 cold + 3 warm, same args;
  then parse_summary.py; optional Maya --bench (needs quiet GPU: close Docker Desktop,
  EdgeGameAssist, CmdPal; AquaComputerServiceHelper also held GPU mem) and one nsys
  --cuda-graph-trace=node capture over >=64 tokens.
