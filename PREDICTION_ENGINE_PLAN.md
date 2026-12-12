# Prediction Engine Plan — GLM-5.3-Flash Maya-S-v2 (Windows, Maya runtime)

Authored 2026-12-12. Companions: `RESUME_PLAN.md` (next steps), `PREDICTION_KERNEL_PLAN.md`
(K1–K4 kernel roadmap), `baseline/kernel_audit.md`, `baseline/STATUS.md`.
Status: **plan only — no engine code changed yet.** Reference tree pristine @ f509cbac.
**REVISED 2026-12-12:** M1 done (dump append patch validated in experiment build), M2 captures done,
**M3 gate FAILED at 1.5k positions** (pooled recall@8 24–34%, exact ~0; within-prompt 73% ⇒ alignment OK,
data scale/generalisation is the blocker). Predictor **parked** — K1 resident-first overlap is the next
main track (RESUME_PLAN step 7). Revival criteria: K1 done AND fetch still >30% of token time AND user
approves 50k+-position scale-up (disk freeing + ~80 min capture + GPU training).

## 1. Objective
Hide expert-fetch latency with a learned predictor that runs *before* the true router,
so RAM→VRAM transfers overlap attention compute. The predictor is **advisory only**:
the real router still selects top-8 exactly as today; predictions drive prefetch/admission
timing, never selection. Output correctness is therefore guaranteed by construction;
prediction accuracy is a pure performance dial (wasted bytes vs saved wait).

Success looks like: graphs-on decode (currently 42.7 tok/s locked-prompt) improved by
≥3% e2e with identical outputs (parity/token-agreement), wasted prefetch <20% of fetched bytes.

## 2. Why now / measured floors
- Post-pagefile clean profile: moe_fetch 9–11 ms/tok (prof arms), ~0.65–0.78 GB fetched/token
  at ~12.6 GB/s effective vs ~50 GB/s link peak → latency/serialisation-bound, hiding is the lever.
- Maya's built-in heuristic prefetch: +5% within direct-launch mode but **disables CUDA graphs**,
  net −11% vs graphs-on (A/B matrix 2026-12-12). Any predictor must be graph-compatible to win.
- **Markov floor (measured today, tools_prep/eval_markov_predictor.py on trace_promptb):**
  cross-layer (prev-layer ids → this-layer ids) recall@8 = 42.5%, recall@12 = 52.1%, exact-set <1%;
  temporal (prev token same layer) recall@8 = 30.5%. Per-layer spread huge (18–76%).
  Id-only prediction is far too weak → activation-feature predictors required (papers below).
  (Repetitive-prompt trace inflates locality; diverse-corpus numbers will be worse.)

## 3. Literature (2024–2026, ML/systems venues)
| Work | Predictor | Accuracy / result | Relevance |
|---|---|---|---|
| Pre-Attention Expert Prediction (arXiv:2511.10676, Nov 2025) | 2-linear on same-layer *pre-attention* normed activation, trained w/ ranking loss; CPU predict overlapped w/ attention | 93–98% exact-match; +15pts over Fate | **Primary design target** (our `attn_norm` seam is the exact input) |
| Fate (arXiv:2502.12224, Feb 2025) | Cross-layer gate: prev-layer gate input, linear map, no training | 99% cache hit in their alloc.; 2–4× decode (edge/SSD) | Cheap baseline: learned linear regression ffn_norm[L-1]→scores[L] |
| Speculating Experts (arXiv:2603.19289, Mar 2026) + Panda et al. default vectors | Per-expert *default vector* (mean activation when selected, offline); predict by cosine similarity of current activation | Reliable near-future prediction in YALIS engine | **Training-free first offline eval** — needs captures only |
| SP-MoE / SpecMoE (arXiv:2510.10302, Oct 2025) | Draft-model attention outputs + target gates → critical experts for verify window; cutoff-layer strategy | >70% prediction accuracy most layers (their models) | Relevant only if drafting (MTP) retest turns profitable |
| MoE-SpeQ (arXiv:2511.14102, Nov 2025) | Quantized draft model itself predicts future tokens' experts; roofline governor for draft length | ≤2.34× (Phi-MoE, memory-constrained) | Draft=prefetch source idea; needs drafting path active |
| DuoServe-MoE (arXiv:2509.07379, Sep 2025) | Lightweight layer predictor (54–67% top-2 acc) + dual-stream prefill pipeline | TTFT 5.34×, e2e 7.55× vs offload baselines | Prefill pipeline pattern; decode predictor accuracy shows heuristics plateau ~60% |
| PreScope (arXiv:2509.23638, Sep 2025) | Learnable Layer-Aware Predictor (layer groups differ) + global cross-layer scheduling + AsyncIO | +141% throughput vs offload SOTA | Scheduling: per-layer-group confidence gating (our Markov spread 18–76% supports this) |
| MoE-Beyond (arXiv:2508.17137, Aug 2025) | Transformer over token-id/expert history (no activations) | 97.5% acc, cache hit 17→72% @10% cache; batch-1 only; ~48 A100-hrs/model retrain | Fallback if linear predictors miss gate; training cost high |
| FineMoE (EuroSys 2025) | Prompt-semantic expert maps → prefetch/eviction priority | −47% latency, +39% hit (serving) | ≈ Maya expert-profile learning; tune from our trace (P-A3) |
| HOBBIT (2024) / Lynx (MLSys'25) | Low-precision substitution / assignment remapping | Speed at ≤1% acc cost (their tests) | **EXCLUDED**: semantic changes violate lossless constraint |
| EAGLE-3 (NeurIPS 2025) | Feature-level draft head (token prediction, not expert) | +15–25% acceptance vs EAGLE-2 | Only via drafting track; needs GLM-specific trained head (none public) |

Transfer caveat: paper gains measured against SSD-starved baselines; our regime is RAM-resident
Gen5. Expect smaller (but real, per A/B fetch numbers) gains — hence strict offline gates.

## 4. Data pipeline — the blocker found 2026-12-12 (measured, not assumed)
- `--dump-layers`: **produces no file in GLM fast path** (written only by DS4 `session_loop`;
  tiny-run verified: no file, no log line). `--dump-mixed`/`--dump-halves`: likewise absent from
  `glm_fast_path.cu` (grep: no matches).
- `GLM_CB_DIR` seam dumps **do** exist in the GLM fast path (`fast_dump`, glm_fast_path.cu:7509):
  `attn_norm-L` (4096 f32, pre-attention — the paper's input), `ffn_norm-L` (router input),
  `l_out-L`, `mixer-L`, `hc_attn_post-L`, `ffn_out-L`, `dsa_*`. **But fast_dump ignores
  GLM_CB_APPEND/GLM_CB_ONLY and overwrites per token** (verified: 16,384 B/file after a
  104-position run). Only the last token survives → unusable for training as-is.
- **Fix (experiment branch only, ~3 lines):** route `fast_dump` through `glmcb::write`
  (glm_cb_dump.hpp already implements append + ONLY filter + padding). Behaviour unchanged
  when GLM_CB_DIR unset. Build in the K: test-build dir; reference build untouched.
- Capture protocol after fix: GLM_CB_DIR=<dir> GLM_CB_ONLY=attn_norm,ffn_norm GLM_CB_APPEND=1,
  decode-heavy corpus (diverse prompts from repo docs/README — Maya bench text source),
  token-limited: attn+ffn seams = 45 layers × 2 × 16 KB × positions ≈ 1.4 MB/position;
  2,000 positions ≈ 2.9 GB (K: space check first; stream-delete per-position files are
  per-layer files, appended rows = positions). Pair with `--dump-routing` same run for labels.
  Note dumps disable graphs + synchronise per seam (slow capture run — acceptable offline).

## 5. Predictor candidates (evaluate offline in this order)
1. **Default-vector cosine** (Speculating Experts/Panda): per (layer,expert) mean attn_norm
   activation when selected → predict by cosine to top-8. Zero training. Eval vs Markov floor (42.5%).
2. **Linear regression / ranking linear** (Fate + Pre-Attention arch-2-lite):
   attn_norm[L] → scores[L] (same-layer, longest overlap window) and ffn_norm[L-1] → scores[L]
   (cross-layer, shorter window). Train with numpy (multilabel logistic / ridge on scores).
3. **2-layer MLP ranking** (Pre-Attention arch-1 lite: 4096→1024→288, SiLU) if linear < gate.
4. **Sequence transformer** (MoE-Beyond) only if 1–3 miss gate by a lot (training cost ~days here).
Offline gates (held-out diverse positions): **exact-match ≥85% OR recall@12 ≥95%** (overprovisioned),
per-layer-group breakdown (apply predictor only where it passes — PreScope), waste simulation.
Reuse `tools_prep/analyze_routing.py` patterns; new `eval_predictor.py` for (1)–(3).

## 6. Engine integration tiers (only the tier that survives measurement)
- **T1 host-issued prefetch** (existing pf_ce service-thread copies, predictor on CPU thread
  at the per-layer doorbell): simplest, but breaks graph capture per segment — measured net-negative
  for heuristic prefetch; revisit only with high accuracy + confidence gating.
- **T2 device-queue copies (preferred):** predictor GEMM kernel in pre-graph writes fetch
  descriptors (pinned src ptr + VRAM slot) to a device queue; copy kernel consumes queue —
  fixed shapes, graph-capturable, data-dependent addresses in device memory. Confidence gate:
  only experts above margin threshold; overprovision k'=10–12 tunable; spare slots from existing pool.
- **T3 speculative precompute:** compute predicted experts into scratch during attention;
  discard on mispredict. Only after T2 proves out (scratch-slot pressure).
Predictor cost budget: ≤20 µs/layer GPU (1.2M–9M MACs) — negligible vs 0.73–1.13 ms paper windows;
our per-layer attention window is thinner (~0.1–0.2 ms) → favour T2 + 2-layer horizon scheduling.

## 7. Experiment protocol
- Speed: locked prompts A/B, graphs-on arm as reference (42.7 tok/s), DONE-line timing,
  ≥2 runs/arm (pool-size variance!), record slots/free-RAM per run, warm median.
- Correctness: outputs must match stock token-for-token modulo known tier-layout float-order
  divergence (compare top-token agreement rate + ppl spot-check, not exact sequences).
- Parity suites from K: test build (native_expert_parity, glmd_mv_parity) after any kernel change.
- Reject if: e2e <+3%, waste >20% of fetched bytes, or graphs must be sacrificed for <5% gain.

## 8. Milestones & exit criteria
- M0 (done): floors measured (Markov 42.5% recall@8; heuristic prefetch net-negative vs graphs).
- M1: **DONE 2026-12-12** — experiment worktree `K:\LM Studio\peasantsmith\glm-exp` (reference pristine),
  patch: `fast_dump` → `glmcb::write` (+include, 3 lines, glm_fast_path.cu). Built `build-exp\Release\maya.exe`.
  Validation (prompt A +8 tok): `attn_norm-3.f32` = 9 appended rows (147,456 B), all distinct/finite
  (tools_prep/validate_cb_capture.py PASS). Notes: rows = decode forwards (+maybe prefill-last row —
  alignment shift 0/1 to be resolved empirically at M3 by predictor accuracy); prefill-path seam dumps
  (ffn_norm/mixer/pf_*) bypass GLM_CB_ONLY (1 row each, ~4 MB/run — harmless, documented).
  Capture script ready: tools_prep/run_capture.ps1; corpus prompts in prompts_corpus/ (6 diverse seeds).
- M2: **DONE 2026-12-12** — 6 corpus captures ×256 decode positions (1542 total) on K: glm-captures\
  (attn_norm+ffn_norm append rows=257/capture, routing labels; validate_cb_capture PASS).
- M3: **GATE FAILED at current scale (measured)** — pooled leave-one-prompt-out (eval_pooled.py):
  attn_norm DV/LIN recall@8 = L3 24.1/25.8%, L22 31.6/27.0%, L44 34.1/30.5% (exact ≈0);
  same-layer ffn_norm LIN 24.7% (L3); cross-layer ffn_norm[L-1]→L22 LIN 24.3%.
  Within-prompt contiguous split (code_csv L3) reaches 73.4% → alignment is correct;
  failure is cross-prompt generalisation with ~36 positives/expert (papers train on ~10M samples).
  Scale-up cost to revisit: 50k+ positions (~80 min capture, ~37 GB fp32 attn-only / ~18 GB fp16 —
  K: free space required first) + GPU training (torch). **Park predictor; do K1 first.**
  **Built-in predictor measured (2026-12-12, eval_maya_predictor.py):** V2 same-layer sig+bias
  recall@8 = 1.000 (alignment/formula exact). V1 cross-layer (Maya's own predictor):
  L22 recall@8 68.9% / @12 79.9%, L44 67.0% / 78.1% — stronger than online DV (43–50%) at zero training.
  Tuned pf combo screen (N=1 AT=fetch BLOCKS=4 RANK=2, direct): 31.24 vs 35.37 tok/s arm0 (**−12%**)
  → predictor/prefetch line **CLOSED**: best available predictor still net-negative here.
- M4: waste/horizon simulation (bytes vs saved ms at measured fetch timings) → expected gain estimate.
- M5: T2 prototype behind `MAYA_GLM_PREDICT` env (default off); A/B vs graphs baseline.
- M6: tune (confidence, k', horizon layers, per-layer-group enable) or abandon with documented numbers.
Parallel track (independent, likely sooner): K1 resident-first fetch overlap (kernel_audit.md #1).

## 9. Risks
- Diverse-text accuracy may collapse vs repetitive-prompt numbers (Mitigate: diverse corpus from M2).
- GLM alternates KDA (cheap attention, thin overlap window) and MLA/DSA layers — predictor
  issue point must be per-layer-type aware; KDA layers may need 2-layer horizon.
- Capture dumps synchronise per seam (slow) and write GBs — disk discipline on K:/C: required.
- Sigmoid+bias router (GLM) vs softmax (papers): ranking objective must match GLM scoring
  (score+bias top-8) — predictor trained on *selected sets* (labels), router-agnostic.
