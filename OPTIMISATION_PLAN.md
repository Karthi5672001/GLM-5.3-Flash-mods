# Consolidated Optimisation Plan — GLM-5.3-Flash Maya-S-v2 (Windows)

> **GOAL REVISION (2026-12-12, user): primary target is now LONG-CONTEXT inference
> performance for code development** (large-context prefill/decode, multi-turn reuse).
> Short-context locked-prompt speed (37.7 stock / 42.0 combo tok/s) is secondary.
> §0 facts stand; §2 queue reordered: long-context baseline (8K/32K/128K stock vs combo) first,
> then profile prefill/DSA/KV-streaming at depth, then kernel work aimed at those paths.
> Predictor revival criteria unchanged (parked). See IMPLEMENTATION_PLAN.md addendum.

Created 2026-12-12 by consolidating RESUME_PLAN / PREDICTION_KERNEL_PLAN /
PREDICTION_ENGINE_PLAN / STATUS with an external-agent review (adopted selectively —
see §7 for what was taken/rejected and why). This is the single current plan;
detail docs remain as references.

## 0. Where we stand (measured facts)
| Fact | Value |
|---|---|
| Official comparison point | **37.7 tok/s** graphs-on locked Prompt B (38.03/37.42, slots ~3000V+10300R, disk=0) |
| Candidate config (docs find) | **42.0 tok/s median** (42.0/45.5/42.0) with RAM_RESIDENT+BALANCED+PROMOTE_MIN=6 — env-only, graphs intact; calibrate interaction check pending |
| Day-to-day (`maya --bench`) | 35.7 tok/s median decode; prefill 2K 1435 / 8K 3168 tok/s |
| Dominant cost | moe_fetch: 19.9 ms/tok kernel + ~9.7 ms gaps (nsys) — fetch/latency-bound, not compute |
| Expert compute | ~5% of token time → K2 kernels not justified |
| KDA / DSA | ~10% / ~4% → watch only |
| CUDA graphs | **+14–21%** — production default, protect them (prof/prefetch/dumps disable capture) |
| Heuristic prefetch | +5% direct-mode but disables graphs → net −11% vs graphs. Keep OFF |
| K1 split-GU overlap | **Measured FAIL −4%** (also SMS-capped variant) — window physics, abandoned |
| Learned predictor | Parked: M3 gate failed at 1.5k positions (recall@8 24–34%); needs 50k+ + GPU training |
| Pagefile | Fixed/live: C: system-managed + K: custom 64 GB → commit limit 166.5 GiB |
| Pool-size sensitivity | Dominant variance: 1648 slots (contaminated) 19.2 tok/s vs ~3030 clean 35–42 tok/s |

## 1. Hygiene — every measured session (adopted from external review)
- Preflight green (`tools_prep/preflight.ps1`): pagefile/commit/VRAM/disk gates.
- Quiet GPU: close Docker Desktop, EdgeGameAssist, CmdPal, AquaComputerServiceHelper,
  and any python/pytest GPU holders — pool sizes from *free* VRAM at engine start.
- Reference clone clean (`git status` tracked = empty @ f509cbac); experiment worktree separate.
- ≥2 runs/arm, warm median, record slots/free-RAM/free-VRAM per run (pool variance is the noise).
- Speed A/Bs graphs-on via DONE timing (prof-only runs are for breakdowns, not speed claims).
- Don't update driver/CUDA/VS mid-A/B-series. Model folder K: read-only for scripts.

## 2. Next steps (ordered by expected value ÷ effort)
**R1 — DONE: drafting REJECTED.** Serve A/B (needs MAYA_GLM_MTP_DECODE=1 to engage at all on
1×CUDA): ON 15.7 vs OFF 35.5 tok/s. Stock default (off) is correct. **R1b power plan: neutral**
(Balanced 37.91 ≈ High 37.73; already on High performance). **R2-lite profile: keep shipped**
(locked −10% is repetitive-prompt artefact; diverse neutral/+1.4%).
**NEXT-1 — Verify PROMOTE combo broadly:** RAM_RESIDENT+BALANCED+PROMOTE_MIN=6 locked-prompt
median 42.0 tok/s (3 runs, +11.4% vs Step A). Confirm on diverse prompts (code/html, graphs mode)
+ Maya --bench with envs set, before recommending day-to-day adoption.
**NEXT-2 — Calibrate retry** when GPU display <1536 MiB (close Firefox/Edge/Steam first;
currently ~1958 MiB, guard is hardcoded DISPLAY_MIB). ~15 min, writes config envs; then
re-verify combined envs (calibration × PROMOTE interactions) with 2 graphs runs.
**NEXT-3 — R2b custom profile:** tools/make_profile.py --glm --no-base on capture routing bins
→ A/B locked + diverse vs shipped profile. Cheap, offline build.
**OS knobs:** HAGS/Game Mode deferred (reboot-gated, low EV).
**R3 — Decision point** (present costs before spending): copy-engine fetch via pf_ce extension
(graph-safe, ~5% ceiling, surgery) vs predictor scale-up (50k+ positions, disk freeing, GPU training)
vs stop. Predictor revival criteria: K1-class fetch still >30% AND user approves data investment;
offline gate ≥85% exact / ≥95% recall@12, waste <20% (PREDICTION_ENGINE_PLAN.md §5).
**R4 — Final verification:** Maya --bench re-run + graphs reference re-run; report vs original.

## 3. Parked / rejected (documented, do not relitigate without new evidence)
- K1 split-GU overlap: measured −4% (full-SM and SMS-capped). Physics: resident window ~0.15 ms/layer < fetch ~0.26 ms.
- Heuristic prefetch (MAYA_GLM_PREFETCH_N>0): disables graphs, net negative vs production.
- PROMOTE_MIN=3: neutral (~35.4 = default).
- `--glm-ram-resident` load verify: FAILS on this machine (tier short by class ~155 experts in class 0
  at default sizing) despite disk=0 in practice. Optional probe: MAYA_GLM_RAM_GB=72 + flag (one load).
- Learned predictor at ≤1.5k positions: recall@8 24–34% pooled (Markov floor 42.5% repetitive-trace).
- Lossy levers (skip+renorm, dense requant, HOBBIT substitution, Lynx remapping): excluded from
  lossless path; separate approval + ppl gates if ever pursued (P5 in external plan — adopted as-is).

## 4. Windows-specific checklist
- Pagefile fix is permanent infrastructure (commit-charged pinned/VRAM allocations) — never revert.
- WDDM only (no TCC/MPS); graphs work on driver 621.40 — any change disabling capture must justify ≥ graph gain.
- Pinned pools bounded (ring/staging sized after pagefile fix, measured — never pin without bound).
- ncu counters may be restricted on GeForce/WDDM — primary data: engine prof marks + nsys + DONE timings.

## 5. Acceptance gates (every change)
Parity suites green · token agreement on locked prompts (exact-sequence equality NOT required —
tier-layout float-order divergence is documented) · e2e ≥3% AND MoE-layer ≥10% · no ppl regression ·
fallback flag works · reference build untouched.

## 6. Rethink (2026-12-12, user-requested): no scratch restart
Verdict: **keep Maya foundation.** A from-scratch engine faces identical physics (PCIe fetch
0.78 GB/tok, per-layer latency windows) and forfeits locked baselines (37.7 graphs / 35.7 bench),
parity suites, dump instrumentation, captures, and the pagefile/tier tuning already done.
No published engine beats Maya lossless on this model/hardware (Strata 25 tok/s was PCIe4 + lossy).
Scratch only if upstream Maya Windows path dies — it is actively developed (v1.2.11).

Ceiling math (locked prompt): non-fetch token time ≈17 ms; fetched bytes ≈0.78 GB/tok.
Perfect fetch hiding → min(max(17, 0.78GB/50GB/s≈15.6)) ≈17 ms ≈ **58 tok/s ceiling**.
Current graphs: 37.7 tok/s (26.5 ms). Remaining prize ≈ +35–50% via fetch hiding only.

New measured lever — **online default-vector predictor** (tools_prep/eval_online_predictor.py,
streaming within-capture, warmup 32): recall@8 L3 38.6% / L22 43.3% / L44 50.3%, recall@12 46–62%,
uniform across prompts at L22/L44. Vs pooled offline DV (24–34%) online adaptation is much stronger.
Estimated hiding at recall@12≈55%: ~5 ms/tok saved ≈ +15–20% IF graph-compatible issue works.

Revised order:
1. R2b custom per-PC profile from captures (tools/make_profile.py) — cheap, independent.
2. Measure Maya's built-in predictor accuracy offline (router weights from GGUF × captured
   ffn_norm — Fate-exact simulation, CPU only) → decides heuristic vs learned predictor.
3. pf_ce-style copy-engine issue for current-layer misses (graph-safe, SM-free transport) —
   becomes the predictor's issue point; expected ~5% alone, more with prediction.
4. Online default-vector predictor (GPU cosine kernel or CPU thread; centroids update per token,
   1.18M MACs/layer/token) feeding (3). Gate: ≥3% e2e vs 37.7 at matched slots, waste <20%.
Offline-trained predictor (50k+ corpus) only if online proves out and more accuracy is needed.

## 6. Long-context baseline (measured 2026-12-12, DONE-line rates, graphs mode)
Repo-corpus prompts (docs+headers), 256 decode tokens each, stock vs combo envs:

| Prompt | Prefill stock | Prefill combo | Decode stock | Decode combo |
|---|---:|---:|---:|---:|
| 8K | 3166 tok/s | 3165 tok/s | 32.34 tok/s | 33.63 tok/s |
| 32K | 3464 tok/s | 3442 tok/s | 32.45 tok/s | 32.79 tok/s |
| 128K | 3509 tok/s | 3520 tok/s | 29.20 tok/s | 30.28 tok/s |

- Prefill is flat-to-rising with size (37.4 s for 128K) — no long-context prefill cliff; combo irrelevant to prefill.
- Decode degrades ~10% from 8K→128K (indexer/KV-streaming/pool effects) — attribution needs prof/nsys at depth.
- Custom per-PC profile (captures): locked 44.78 median vs shipped-combo 42.03 (+6.6%); code +8.4% single-run (in-sample caveat).

Historical lessons (all-batches reanalysis, baseline/analysis_long_context.txt):
- Short-prompt DONE prefill ~460 tok/s (576 tok) vs 3,166+ at 8K — fixed chunk/setup overhead dominates short prompts.
- Session variance is pool-state driven (hit% 67–74% swings decode ±15%); slots must match across A/B arms.
- Nsight re-export reproduced: moe_fetch_kernel dominant decode kernel; H2D median op 7.01 MB (expert-sized).

## 7. Detail references
RESUME_PLAN.md (session link + steps) · PREDICTION_KERNEL_PLAN.md (K1–K4 roadmap) ·
PREDICTION_ENGINE_PLAN.md (predictor programme) · baseline/kernel_audit.md ·
baseline/k1_design.md (K1a verdict) · baseline/STATUS.md (dated log)
