# Prediction & Kernel Optimisation Plan — GLM-5.3-Flash Maya-S-v2 (Windows)

Status: DRAFTED 2026-12-12 while P2 baseline runs. Numbers sections marked TBD fill in from
`baseline/<p2-stamp>/summary.json` when P2 completes. Companion docs: `RESUME_PLAN.md`,
`baseline/kernel_audit.md`, `baseline/baseline_notes.md` (P0/P1 record).

## 0. Goal & constraints (locked)
- Faster batch-1 decode on Windows/5090 via Maya, exact top-8 routing executed fully.
  Lossless primary path: no skipping, no cache-biased routing, no expert substitution,
  no Q6_K requantisation. Lossy ideas (papers below marked EXCLUDED) need separate approval + ppl gates.
- Every change: locked prompts (prompt_a 96 tok / prompt_b 576 tok), cold+warm medians,
  parity suites green, e2e gain ≥3% AND MoE-layer gain ≥10% or REJECT (original plan Gate F).
- Reference clone stays pristine; experiments behind env flags (Maya A/B idiom), fallback automatic.

## 1. "Prediction engine" — the honest framing
The router is a deterministic function of the hidden state; its output *is* ground truth.
No predictor can make selection "more correct". Prediction buys **earliness**: experts in VRAM
*before* the router runs, hiding PCIe fetch latency behind attention compute, and better
*admission* choices for the limited VRAM pool. Three legitimate uses:
  (a) next-layer prefetch (same token, layer+1 experts during layer L compute),
  (b) cache admission/promotion (which fetched experts to keep in VRAM),
  (c) draft-token prediction (MTP/speculative — predicts *tokens*, experts follow).
Illegitimate under our constraints: changing the selection itself (cache-biased routing,
Lynx-style remapping, HOBBIT low-precision substitution) — semantic changes, measured harmful
or quality-costly on this model class (Strata-GLM: cache-biased routing lowered hit rate).

## 2. Literature landscape (2024–2025, verified via search 2026-12-12)
| Work | Idea | Headline result | Verdict for us |
|---|---|---|---|
| Pre-Attention Expert Prediction (arXiv:2511.10676, Nov 2025) | Per-layer 2-linear predictors on pre-attention activations, trained offline; CPU prediction overlapped with attention | 93–98% exact-match top-k; ~0.1 ms predict vs 0.7–1.1 ms attention window | **ADOPT design** (Stage P-B/C) if offline sim passes |
| Fate (arXiv:2502.12224, Feb 2025) | Cross-layer gate: prev-layer gate input linear→next-layer experts, no training | 99% cache hit (their alloc); 2–4× decode on edge/SSD-bound | Baseline predictor shape; Maya already has a heuristic cousin — audit first (P-A) |
| MoE-Beyond (arXiv:2508.17137, Aug 2025) | Learned transformer over token-id history → next expert activations | 97.5% acc; cache hit 17→72% @10% cache; batch-1 only; ~48 A100-hrs retrain/model | Watchlist: strongest for batch-1, heaviest training; only if linear predictors underperform badly |
| PreScope (arXiv:2509.23638, Sep 2025) | Learnable Layer-Aware Predictor + global prefetch scheduling (cost/benefit per layer) + AsyncIO | +141% throughput, −74.6% decode latency vs offloading SOTA | Scheduling principle adopt: per-layer predictability differs (input/middle/output groups) — measure ours per layer |
| DuoServe-MoE (arXiv:2509.07379, Sep 2025) | Phase-split: prefill two-stream prefetch pipeline; decode lightweight layer predictor | TTFT 5.34×, e2e 7.55× (serving SLO baselines) | Prefill pipeline idea if P2 prefill weak; decode predictor ≈ P-B |
| MoE-SpeQ (arXiv:2511.14102, Nov 2025) | Draft model predicts future tokens' experts → prefetch during verify; roofline governor | ≤2.34× on Phi-MoE (memory-constrained) | Only if MTP retest (P-A2) turns drafting profitable post-residency |
| FineMoE (EuroSys 2025) | Prompt-semantic expert maps guide prefetch/eviction priority | −47% latency, +39% hit rate (serving) | ≈ Maya expert-profile learning (exists) — tune with our trace (P-A) |
| HOBBIT (arXiv:2411.01433, 2024) | Mixed-precision expert loading for cache misses + adaptive prefetch | ≤1% acc drop their tests; big edge speedups | **EXCLUDED** (substitution = semantic change; needs extra low-bit copies on disk/RAM) |
| Lynx (arXiv:2411.08982; MLSys'25) | AffinityBinning remaps low-affinity assignments in batch to fewer experts | 1.09–1.30× TPOT, ≤1% acc change, sometimes improves | **EXCLUDED** (remapping changes assignments; batch-oriented — batch-1 inapplicable) |
| EAGLE-3 (NeurIPS 2025, arXiv:2503.01840) | Feature-level draft head, multi-layer fusion | +15–25% acceptance vs EAGLE-2 | Heavyweight research (needs GLM-specific trained head; none public for 5.3-Flash). Revisit only if P-A2 shows drafting near-profitable |
| FlashInfer sm_120 (2025 PRs) | CUTLASS FP8/FP4 grouped GEMM for GeForce Blackwell (warp MMA, no TMEM) | Prefill/verify GEMM shapes | **Not decode-applicable** (batch-1 matvec is BW-bound; weights are IQ2 not FP4). Revisit for prefill only if prefill-bound |

Transfer caveat: all systems above were measured against SSD/PCIe-starved baselines.
Our post-pagefile regime (all experts RAM-resident, Gen5 PCIe ~50 GB/s) shrinks headroom —
every idea below is gated by local measurement, not paper numbers.

## 3. Staged plan

### Stage 0 — Baseline (IN PROGRESS)
P2: prompt_b greedy 512 tok, cold+3 warm, config-identical args (see RESUME_PLAN).
Record: decode tok/s median/min/max, prefill tok/s, glm stat (vram hit %, disk reads/tok,
cpu lane), glm fast prof stage breakdown, tier slots (VRAM/RAM), DONE timings.
**Stage-0 measured (P2, batch baseline\20261212-033431, 2026-12-12):**
- Decode tok/s: cold 16.61 · warm median **19.19** (min 16.51, max 19.46; spread 17% — slots vary, see below)
- Prefill: 208–309 tok/s (run02: 575 tok in 2.18 s, copy lane 29.4 GB/s)
- Tier (run02): VRAM pool 1648 slots/10.92 GB (39–46/layer), RAM tier 8567 slots/56.7 GB pinned;
  total resident ~10.2k/12096 experts (~1.9k SSD-only). Slots varied 1640–2218 across runs with free VRAM.
- glm stat (run02): vram hit 59.8%, ram fetches 82.6/tok, disk 8.3 reads/tok (9.4 ms/tok),
  promotions 24.1/tok, cpu lane 40.3 experts/tok in 13.9 ms/tok.
- Prof (run02): **moe_fetch 29.6 ms/tok = 63.7%** (now PCIe RAM→VRAM, ~0.65 GB/tok fetched ≈12.6 GB/s
  effective vs 29.4 GB/s achieved in prefill copies → latency/serialisation-bound, not BW-bound);
  moe_gate_up 1.47 + moe_down ~1.0 (≈5%); KDA stages ≈4.7 ms (~10%); DSA ≈2 ms (~4%).
- Determinism: 2 distinct greedy sequences over 4 runs (cold==run04, run02==run03), diverge at token 0
  (tier-layout-dependent float reduction order). Future A/B: compare top-logit/ppl + token agreement rate,
  not exact sequence equality.
- Conditions caveat: stale python debug process held ~5–6 GB VRAM at P2 start (pool sized smaller);
  env snapshot in batch records it. Clean-machine rerun may shift slots/decode up — record slots per run.
- **Gate verdict: Gate A fires (fetch 63.7% > 50%) → K1 (fetch overlap/tier) BEFORE K2 kernels.
  K2 not justified (~5%); KDA watch (~10% < 15%); DSA no.**

**Clean-session addendum (2026-12-12 later, GPU clean, slots ~3030 VRAM + ~10250 RAM, disk reads = 0):**
A/B matrix (1 run/arm, prompt B; batches K:\LM Studio\peasantsmith\glm-baseline\20261212-15xxxx):
- arm0b **graphs-on (production)**: **42.7 tok/s**, hit 74.0% — CUDA graphs are NOT unnecessary;
  +20.7% vs prof/direct arm0 (35.4), +13.6% vs tier-matched direct pf1 (37.6). Day-to-day protocol = graphs arm.
- Prefetch (direct-launch by construction): pf1 37.59, pf2 36.90, pf2-at-cpu 37.25, fetchMs 8.96–11.08 (39–46%).
  ~+5% vs arm0 within direct mode (arm0 RAM-tier smaller: 9560 vs ~10250 slots — confound noted),
  but all lose to graphs-on because prefetch disables graph capture. **Verdict: keep prefetch OFF;
  learned predictor (P-B) only worth it if graph-compatible (host-side predict between pre/post graph segments).**
- PROMOTE_MIN=3: 35.42 (≈default), hit 69.0% vs 74.3% → no benefit, keep unset.
- Trace (repetitive prompt caveat): top-10% share 45.3%, WS90 median 123/288, overlap 18.4%,
  LFU hit 67.7% / LRU 68.9% @3030 slots (sim matches engine 67–74%). Diverse-corpus trace still needed
  for cache/predictor decisions. Fetched ≈0.78 GB/token at LFU hit.
- Pool-size sensitivity is the dominant variance source (19.2 tok/s @1648 slots contaminated →
  35.4 @3027 slots clean → 42.7 graphed). Record slots/free-RAM for EVERY run; compare like-with-like.

### Stage P-A — Config-only A/Bs (no code; do first, each vs P2 locked protocol)
P-A1 Prefetch: `MAYA_GLM_PREFETCH_N`=0 vs default vs 4/8; `MAYA_GLM_PREFETCH_AT`=route|fetch|cpu.
  (In-code comment: prefetch measured net LOSS on Mercury — retest on Gen5/Zen5.)
P-A2 Drafting: serve-mode MTP on/off (generate mode is mtp=0) + `MAYA_GLM_NO_MTP`;
  economics changed post-residency (RAM tier full; verify experts grouped-fetch once/window).
P-A3 Promotion/profile: `MAYA_GLM_PROMOTE_MIN` sweep; expert-profile save→preload warm-start test.
P-A4 Tier sizing: `--glm-ram-resident` (fails loudly if tier can't hold all non-VRAM experts —
  falsifiable residency check); `MAYA_GLM_RAM_GB`/`RAM_HEADROOM_GB` sanity vs auto.
Gate to P-B: if best P-A1 prefetch config ≥3% e2e, predictor path is live — tune it (P-B/C).
If prefetch loses everywhere, learned predictor must beat heuristic by ≥10 pts exact-match
in offline sim to proceed.

### Stage P-B — Offline learned predictor (no engine changes)
Data: run engine with `--dump-layers` (hidden states) + `--dump-routing` (labels) over the
repo docs/README corpus (same text Maya --bench uses) + our locked prompts, ~20–50k tokens.
Train per-MoE-layer predictors (2-linear, ranking loss) in numpy on this PC; inputs:
pre-attention normed activation of layer L (or prev-layer R — check what dump gives cleanly).
Evaluate offline: exact-match top-8, top-1, over-provision (k'=12) hit vs waste bytes,
per layer-group (PreScope insight — expect input/output layers easier).
Extend `tools_prep/analyze_routing.py` with predictor simulation (waste bytes vs saved waits).
**Gate: sim exact-match ≥85% mean AND wasted-fetch bytes <20% AND saved-wait > predictor+issue cost.**

### Stage P-C — Engine integration (only if P-B gate passes)
Small GEMM (GPU, during attention) or CPU-thread predictor in `glm_fast_path.cu` at the
existing prefetch-issue point; confidence-gated (margin threshold), top-k' overprovision
tunable; env-flagged `MAYA_GLM_PREDICT=1` with stock heuristic as fallback arm.
Verify: parity (outputs unchanged — prediction affects timing only), token agreement locked prompts.

### Stage K1–K4 — Kernel/tier work (from kernel_audit.md, gated by Stage-0 profile)
- K1 (if moe_fetch still >25% post-fix): resident-first overlap — split `moe_fetch` completion
  into 2–3 groups (events), launch grouped compute for resident subset while PCIe lands the rest;
  pinned-ring/prefetch tuning; pf_ce copy-engine mode A/B.
- K2 (if expert compute ≥25% or ncu <70% DRAM roof): fused gate/up audit (swiglu clamp kernel),
  grouped top-8 scheduling, sm_120 load/cache tuning. Separate IQ2_XXS GU / IQ2_S+IQ3_XXS down paths.
- K3: CPU-lane AVX-512 selection check + `--pool-workers` sweep (native_expert_parity already
  shows: ggml faster 1-token 1-thread, Maya faster batched — match lane use to window shapes).
- K4 (contingent): KDA fusion if >15%; DSA only if >15% at target context (32K now).

## 4. Risks
- Flat routing (expected) caps cache-policy gains; prediction value is timing, not hit-rate magic.
- Wasted prefetch bytes consume the same PCIe link as on-demand fetches — confidence gating essential.
- WDDM: launch overhead inflates small-kernel splits; graphs already used — measure, don't assume.
- Disk: C: 10.2 GB free / K: 13.4 GB at drafting — traces/dumps are MBs–100s MB, fine; no new copies of model.
- Engine changes must keep `--dump-routing`/`--dump-layers` semantics for trace reproducibility.

## 5. Immediate next actions after P2 completes
1. Fill Stage-0 numbers; update STATUS.md + RESUME_PLAN.md checkpoint.
2. nsys capture (capture_nsys.ps1) — copy-engine busy % decides K1 priority.
3. Routing trace run + analyze_routing.py (per-layer predictability groups).
4. P-A1 prefetch A/B matrix (config only, ~4 runs × 2 min).
5. Decide P-B go/no-go from P-A1 + trace stats.
