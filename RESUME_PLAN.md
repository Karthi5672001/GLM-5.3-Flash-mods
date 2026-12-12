# RESUME PLAN — GLM-5.3-Flash Maya-S-v2 optimisation (Windows / RTX 5090)

> **Consolidated current plan: `OPTIMISATION_PLAN.md` (work root) — read that first in a new session.
> This file remains the session-link + detailed step history.**

## ▶ How to resume this exact session
```powershell
cd C:\Users\Karthi\GLM_5_3_Flash_Maya_inference
opencode -s ses_d9dd099dcffeyubbdSL1mj824r
```
Fallbacks: `opencode -c` (continue last session in this folder), or start a fresh session in
this folder and say *"read RESUME_PLAN.md and continue at NEXT STEP 1"* — everything needed is
in this file + `baseline/STATUS.md` + `baseline/baseline_notes.md` + `baseline/kernel_audit.md`.

Original task plan (user-supplied): `C:\Users\Karthi\.opencode\plan\pre-download-prep-plan.md`
(prep gates) and the long implementation plan in the session history (Phases 0–16, gates §25).
This file is the living handoff; update it as steps complete.

## Mission & locked decisions
- Optimise GLM-5.3-Flash Maya-S-v2 inference **natively on Windows** (RTX 5090 32 GB, 96 GB RAM,
  PCIe Gen5 ×16). Target ~30 tok/s decode is a stretch goal; lossless/exact routing is mandatory
  for the primary path: **no expert skipping, no router changes, no requantising Q6_K**.
  Lossy levers (skip+renorm, dense requant) only as later, separately-flagged experiments with ppl gates.
- Runtime: **Project Maya** (`mw00/project-maya` @ `f509cbac066915541aa2779a9df7030114a7dbdf`, v1.2.11),
  pristine reference clone in `project-maya/` (git tree CLEAN — verify before trusting).
  Experiments go in a separate copy/branch behind env flags, following Maya's A/B idiom.
- Single authoritative model copy on K: — never re-download/copy. Maya pack (0.88 GiB index) lives
  at `K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF\pack\`; experts stay in the GGUFs.

## Machine / model facts (verified)
- 5090 32 GB Gen5×16, driver 621.40; 9800X3D (AVX-512); ASRock X670E Taichi; 2×48 GB DDR5-6000;
  Win11 Pro 26200; CUDA 13.3; VS18; CMake 4.4; nsys 2026.1.3 (full path in scripts), ncu 2026.2.0.
- **Pagefile DONE & live**: C: system-managed (~9 GB) + K: custom 65536/65536 MiB → commit limit **166.5 GiB**.
  (This was the #1 perf blocker: at 9 GB the RAM expert tier collapsed to 32 slots.)
- Model: 3 shards `GLM-5.3-Flash-Maya-S-v2-IQ2_XXS-0000{1,2,3}-of-00003.gguf`, SHA-256 ALL PASS
  (hashes in prep plan §0). 1412 tensors; IQ2_XXS gate/up ×84 = 52.3 GB, IQ2_S down ×34 = 26.3 GB,
  IQ3_XXS down ×8 (layers 3–6, 41–44) = 7.4 GB, Q6_K dense 7.2 GB, MTP blk45 Q2_K/Q3_K.
  Trunk experts 86.0 GB / 12096 ≈ 7.11 MB each, ~2.39 GB touched/token if all fetched.
  Full data: `baseline/model_manifest_tensors.csv`, `baseline/model_manifest.json`, `baseline/environment.json`.
- Config: `project-maya/maya-maya-s-v2-iq2_xxs.json` (ctx 32768, expert-cache auto, prefill auto,
  kv-streaming on, expert-profile, ablate loaded but default OFF, draft mtp).
- Routing is FLAT for this model (Strata-GLM measured; verify with our own trace): cache policy
  ≈ resident-share. Maximise resident *bytes*, don't over-engineer which experts. MTP measured
  negative at <50% residency — config A/B variable only, no MTP kernel work.

## Done ✅
- [x] P0 integrity: hashes + GGUF manifest (exact byte accounting)
- [x] Reference build GO: `project-maya/build/maya.exe` sm_120; `--check` pass; pack built in place
- [x] Prep tools in `tools_prep/`: gguf_manifest.py (+synthetic test), verify_shards.py,
      env_snapshot.ps1, run_baseline.ps1, parse_summary.py (DONE/stat/INFO/prof parsing),
      tokenize_prompt.py, preflight.ps1, run_p2.ps1, capture_nsys.ps1,
      analyze_routing.py (+synthetic test), extract_fixtures.py (+synthetic test)
- [x] Locked prompts: `prompts/prompt_a.txt` (96 tok, sha f3560c64…), `prompt_b.txt` (576 tok, 224aba8a…);
      token files `baseline/tokens_prompt_{a,b}.txt`
- [x] P1 smoke (pre-pagefile-fix, correctness only): coherent output, 4.49 tok/s disk-bound,
      moe_fetch 93.4% — NOT a speed baseline. Batch `baseline/20261211-120137/`
- [x] Fixture extraction verified on real shards (`baseline/fixtures_smoke/`)
- [x] Test build (separate, `MAYA_BUILD_TESTS=ON`, VS2026 gen): `K:\LM Studio\peasantsmith\glm-test-build\build-tests`
      Parity ALL PASS: glmd_mv_parity (GPU), native_expert_parity (AVX512/AVX2 IQ2 bitwise vs ggml;
      ggml wins 1-token single-thread, Maya wins batched), glmd_ref_parity, glm_ffn_parity --selftest,
      glm_moe_rows_test. (`iq_parity.exe` needs old-format fixtures — stale upstream comment, ignore.)
- [x] Kernel audit: `baseline/kernel_audit.md` (decode flow + candidates)
- [x] Windows Update finished; GPU free; pytest finished

## ⏭ NEXT STEPS (in order)
**Warn first:** disk is tight — C: ~5 GB free, K: ~7 GB free (2026-12-12). Free space before any
capture-scale or build work. P2-class run logs are small; the 5 GB guard is intentional, not a bug.

1. **DONE 2026-12-12** Preflight passed all gates (pagefile live 166.5 GiB commit).
2. **DONE 2026-12-12** P2 baseline (`baseline/20261212-033431/`): warm median **19.19 tok/s**,
   moe_fetch 63.7% → Gate A (K1 fetch/tier work before kernels). Numbers: `PREDICTION_KERNEL_PLAN.md` Stage-0.
   Re-run protocol for A/Bs: `powershell -File tools_prep\run_p2.ps1`
   (Prompt B greedy, 512 tokens, cold + 3 warm, MAYA_GLM_PROF=1, mtp=0 generate mode).
   Then: `.\project-maya\.venv\Scripts\python.exe tools_prep\parse_summary.py --batch baseline\<stamp>`
   Expect: RAM tier ~full (~62 GiB pinned, thousands of slots), decode plausibly 20–30 tok/s.
   Read `glm stat` + `glm fast prof` in run stderr: **moe_fetch share decides K1 vs K2** (see below).
3. **DONE 2026-12-12** nsys capture (moe_fetch 19.9 ms/tok kernel, ~9.7 ms/tok fetch→compute gap;
   H2D median op 7.01 MB) · routing trace (top10 share 45% repetitive-prompt caveat; LFU≈engine hit) ·
   Maya `--bench` calibrated: decode median **35.7 tok/s**, prefill 2K 1435 / 8K 3168 tok/s.
4. **DONE 2026-12-12** P-A A/B matrix (clean GPU): **graphs-on 42.7 tok/s** (production reference) >
   pf1 37.6 > pf2cpu 37.3 > pf2 36.9 > prof/direct 35.4 ≈ promote3 35.4. Verdicts: graphs +14–21%
   (keep ON), prefetch OFF (disables graphs), PROMOTE_MIN no benefit. Details: PREDICTION_KERNEL_PLAN Stage-0 addendum.
5. **DONE 2026-12-12** Prediction M1–M3: dump patch validated (append works); captures done (6×257 pos);
   **M3 gate FAILED at 1.5k positions** (pooled recall@8 24–34%, exact ~0; within-prompt 73% ⇒ alignment OK,
   cross-prompt generalisation needs 50k+ positions). Predictor PARKED — revival criteria in
   PREDICTION_ENGINE_PLAN.md §8 (K1 done + fetch still >30% + user approves data scale-up/disk/training time).
6. **DONE 2026-12-12 — Step A: official comparison point locked.** Graphs-on, clean GPU, 2 runs:
   **37.7 tok/s median** (38.03/37.42; slots ~3000 VRAM + ~10300 RAM, disk=0, hit ~67%).
   Batch K glm-baseline\20261212-155752. (Single-run arm0b 42.7 was optimistic variance — superseded.)
   Protocol going forward: `tools_prep/run_graphs_ref.ps1` for speed A/Bs; PROF runs for breakdowns only.
7. **REVISED 2026-12-12 (K1a failed, predictor parked) — R1: serve-mode drafting retest (config-only).**
   K1a split-GU overlap measured −4% (window physics: resident GU ~0.15 ms/layer cannot hide ~0.26 ms fetch;
   see baseline/k1_design.md verdict) — K1b abandoned. Next cheapest lever with changed economics:
   MTP drafting in serve mode (grouped verify fetches amortise post-residency; Strata's rejection was
   SSD-era). Build serve A/B harness (dashboard on :8080, timed API gens, drafting on vs
   MAYA_GLM_NO_MTP=1), locked-ish chat prompts, vs Step-A 37.7 / bench 35.7 references.
8. **R2: profile learning soak.** Serve with --expert-profile-save; hit% drift over sessions;
   preload benefit measurement. (PROMOTE_MIN was neutral — leave unset.)
9. **R3 decision point:** copy-engine fetch via pf_ce extension (graph-safe, ~5% ceiling, surgery)
   OR predictor scale-up (50k+ positions, disk freeing, GPU training — revival criteria in
   PREDICTION_ENGINE_PLAN.md) OR stop. Decide with R1/R2 numbers in hand; present costs first.
10. **R4 final verification:** Maya --bench re-run + graphs reference re-run; update this file's
    status; report vs original (first-smoke 4.49 prof/SSD → current day-to-day bench).
8. **Then:** serve-mode checks (expert-profile save/preload; drafting on/off retest post-residency);
   K3 CPU-lane sweep `--pool-workers` (AVX-512 selection already verified bitwise in parity);
   K2 fused gate/up ONLY if prof shows expert compute ≥25% (currently ~5% — unlikely);
   K4 KDA/DSA only if >15% (currently ~10%/~4% — watch only).

## ▶ CHECKPOINT 2026-12-12 — config banked, verified, export prepared (resume here)
- **Banked day-to-day config: `final-config/`** — `launch-full.ps1` (combo envs +
  custom profile, ≤128K) and `launch-safe.ps1` (RAM_GB=54/HEADROOM=16, 256K–512K);
  read `final-config/README.md` first. Stock fallback stays `project-maya/START-MAYA.bat`.
- **Verified under banked config:** locked **44.98 tok/s** (batch K 20261212-193049,
  hit 72.4%, disk 0); 256K cap58 **24.28 tok/s** (20261212-193155, min free RAM 12.34 GB —
  hence safe preset is cap54). Maya `--bench` final-config median 36.3 tok/s.
  References: stock bench 35.7, stock locked graphs 37.7, first-smoke 4.49 tok/s.
- **Predictor/prefetch CLOSED:** built-in cross-layer recall@8 ≈68% (best available) yet
  tuned prefetch screen −12% (31.24 vs 35.37 direct). Do not re-attempt without new evidence.
- **Export:** `README.md` (canonical, goals + performance differences) +
  `patches/maya-exp.patch` (apply-check PASS vs pristine
  reference). GitHub: https://github.com/Karthi5672001/GLM-5.3-Flash-mods
  Model/clone/build/captures excluded via `.gitignore`.
- **Resume optimisation (only remaining options, in order):** (1) Phase 4 copy-engine
  fetch prototype (~5% ceiling, surgery — gate ≥3% e2e at capped 128K); (2) true 512K-prompt
  test (extend corpus past 412K tokens, capped preset, free-RAM floor check);
  (3) cheap config leftovers (suffix-draft on/off, READ_CHUNKS sweep, pool-workers 16);
  (4) KDA fusion only if 256K/512K prof shows KDA >15% (now ~8–10%). Otherwise STOP at banked config.

## Acceptance gates (every change)
Parity suites green · greedy token agreement on locked prompts · e2e decode gain ≥3% and
MoE-layer gain ≥10% (microbench-only wins REJECTED) · no ppl regression · no register spills ·
fallback flag works · reference build untouched (`git -C project-maya status` clean, tracked files).

## Safety rules
- Never delete/move files in the K: model folder (agent scripts read-only there; Maya's own pack/vision exempt).
- Never kill processes the agent didn't launch. No installs/pagefile/registry changes without asking.
- Baseline run folders are immutable — new dated batches only, never overwrite.
- Disk guard ≥5 GB free (20 GB for builds) on the output drive before any run/build.
- If Maya behaviour differs materially from this plan: STOP and report (original plan §3.14).

## File map
- `RESUME_PLAN.md` (this) · `baseline/STATUS.md` (dated status) · `baseline/baseline_notes.md` (P0/P1 record)
- `baseline/kernel_audit.md` · `baseline/repository_map.md` · `baseline/environment.json`
- `baseline/model_manifest{,_tensors}.csv/.json` · `baseline/preflight.json` · `baseline/fixtures_smoke/`
- `tools_prep/` all scripts above · `prompts/` locked prompts
- Engine: `project-maya/build/maya.exe`, config `project-maya/maya-maya-s-v2-iq2_xxs.json`,
  test build `K:\LM Studio\peasantsmith\glm-test-build\build-tests\Release\`
- Prep-plan original: `C:\Users\Karthi\.opencode\plan\pre-download-prep-plan.md`
