# K1 Design — Resident-first fetch overlap (2026-12-12)

Official reference (Step A, graphs-on, locked Prompt B): **37.7 tok/s median** (38.03/37.42,
slots ~3000 VRAM + ~10300 RAM, disk=0). Batch: K glm-baseline\20261212-155752.
All K1 A/Bs compare against this (graphs-on) unless stated.

## Current flow (glm_fast_path.cu fast_moe_experts :7725, native branch :7815)
```
moe_route (router + shared GU -> sh_hq q8_1)
  -> [optional next-layer prefetch issue]
  -> moe_wait (disk experts park device; skipped when ram_resident_warm)
  -> moe_fetch (ONE kernel, stream cs: copies ALL miss experts RAM->VRAM slots)
  -> moe_gate_up (all 8 experts + shared, stream cs)
  -> moe_down (all 8, accumulated into io.ffn in plan order)
  -> moe_cpu_wait (CPU-lane partials added)
```
Fetch kernel (glm_fast.cu:5188): grid = 1 block/SM (170 on 5090, cap via MAYA_GLM_FETCH_SMS),
256 threads/block, grid-stride uint4 streaming copies; per-layer entry list (≤8) read from
device memory (`d.fetch_src[i] != 0` = miss, `d.plan_ptr[i]` = dst slot) — already graph-capturable.
Serialisation problem: on stream cs, resident experts' GU/down cannot start until the fetch
kernel returns, even though their weights are already in VRAM. nsys: fetch kernel 19.9 ms/tok
of kernel time vs 29.6 ms prof event → ~9.7 ms/tok of gaps/waits around it.

## Design options
**A. Split fetch + masked compute, two streams (preferred prototype path)**
- At route time, issue moe_fetch for misses on side stream `ps` (existing side stream + pf buffers),
  event `ev_fetch` recorded on ps when done.
- On cs immediately launch `moe_gate_up` restricted to resident entries (new entry-mask param;
  kernel already iterates plan entries i<k — mask skips fetched ones), shared expert rides along.
- Event-wait cs←ps, launch `moe_gate_up` for fetched subset, then single `moe_down` for all
  (down after both GU halves; hq rows are per-expert disjoint → no race).
- Determinism: down accumulation order unchanged (single down over all 8 in plan order);
  GU split is per-expert independent → outputs bitwise identical in exact arithmetic,
  float order within each expert unchanged. CPU-lane part unchanged (moe_cpu_wait last).
- Graph compatibility: all launches are fixed kernels with device-side masks/descriptors;
  multi-stream capture with fork/join events is the K1b step (K1a measures direct-launch first).

**B. Copy-engine fetch (cudaMemcpyAsync on copy stream via pf_ce service thread)**
Frees SMs entirely during fetch, but host-issued memcpy per expert (≤8/layer) cannot be
graph-captured with variable src/dst → same graph-loss trap as prefetch. Only viable inside
Design A's graph-captured kernel form (kernel does the copies — which is what moe_fetch is).
Rejected as primary; pf_ce machinery reused as fallback if A stalls.

**C. Fetch-SMS reduction (config only):** MAYA_GLM_FETCH_SMS < SMs leaves SMs free but
same-stream serialisation means compute still waits for fetch kernel completion. No overlap
gain expected alone; useful as diagnostic (fetch kernel duration vs SM count).

## Staged prototype
- **K1a (measure the ceiling, direct-launch):** implement A in exp worktree behind
  `MAYA_GLM_FETCH_OVERLAP=1` (default off; falls back to stock sequence). A/B with PROF=1
  vs arm0-class direct reference (35.4 tok/s @3027 slots — re-run arm0 in same session for
  slot parity if needed). Gate: ≥5% e2e in direct mode → proceed; <3% → stop, document.
- **K1b (graph-captured):** capture A-variant launches (cs+ps fork/join via events) in layer
  graphs; default-on candidate. A/B vs Step-A 37.7 tok/s graphs reference. Gate: ≥3% e2e,
  token agreement vs stock (known tier-layout float variance tolerated), parity suites green.
- Files: `src/core/glm_fast_path.cu` (fast_moe_experts sequencing), `src/kernels/cuda/glm_fast.cu`
  (moe_gate_up mask param + fetch-on-stream launch already exists via stream arg),
  `include/maya/kernels/glm_fast.hpp` (signatures). EXL3 branch untouched (not our model).
- Risks: spare-slot accounting (fetched experts land in spares during GU-resident compute —
  fetched subset GU must use same slots, no concurrent overwrite: fetch completes before its GU);
  `moe_defer_wait_` (DEFER_CPU) interaction — overlap only when defer off initially;
  prefetch interplay (max_pf must stay 0 for graphs; overlap uses ps stream — check pf_buf reuse).

## Test plan
native_expert_parity + glmd_mv_parity (build-exp, rebuild targets), locked-prompt A/B
(Step-A protocol, ≥2 runs/arm, slots recorded), Maya --bench spot-check if K1b passes.

## Split-blob variant (Phase 3, 2026-12-12): measured −19% → REJECTED
Implemented in exp worktree behind MAYA_GLM_FETCH_SPLIT=1: GU-range fetch (side stream) →
resident GU (mode1) → fetched GU (mode2) → down-range event wait → down.
Correctness saga: v1 corrupted state on capped long prompts (nan guard layer 11) — range kernel
bypassed moe_stream_copy's ready-bit chunk protocol for disk-staged experts. Fixed via
part-masked moe_stream_copy (gate/up bits 0-1, down bit 2); parity green, short+long gens clean.
A/B capped 128K (PROF direct): SPLIT on 14.63 tok/s vs off 18.02 (−19%); fetchMs prof 30.9 vs 37.6
(mark placement excludes down-fetch wait, which lands in moe_down interval — total token time is truth).
Cause: per-layer GU window (~0.03 ms) << down-fetch duration; +84 launches/events per token.
Same physics as K1a. Phase 4 copy-engine fetch inherits the thin-window limit (Maya docs: pf_ce
prefetch 42-44 vs 46 no-prefetch on their rig) → expected value now low; recommend config adoption
(combo + custom profile + optional pf8k) and final verification instead.

## K1a RESULT (2026-12-12): FAIL — do not pursue split-GU overlap
Implemented Design A in exp worktree (gu_mode mask + side-stream fetch, env MAYA_GLM_FETCH_OVERLAP).
Parity PASS (native_expert_parity 0 failures, identical numbers). A/B (PROF direct, exp binary):
- OFF: 34.90 tok/s median (34.89/34.91), fetchMs 11.11
- ON (full-SM fetch): 33.41 tok/s, fetchMs 13.40 — overlap engaged (after fixing gate:
  ram_resident_warm is a load-mode flag, NOT set in normal runs; moe_wait kept for disk safety)
- ON + MAYA_GLM_FETCH_SMS=32: 33.21 tok/s — still slower.
Physics: resident GU window (~0.15 ms/layer) << fetch duration (~0.26 ms/layer at full link);
fetch kernel saturates SMs when uncapped, and capping SMs slows the copy itself. Net −4%.
K1b (graph-captured split) inherits the same window physics → NOT pursued.
Remaining fetch levers, ranked: (1) serve-mode drafting retest (grouped verify fetches;
economics changed post-residency — config experiment), (2) copy-engine fetch via pf_ce-style
service thread for current-layer misses (no SMs, graph-safe via pf_flag; moderate surgery,
ceiling ~5% by window math), (3) expert-profile refinement from our traces (PROMOTE_MIN was
neutral; profile preload already default), (4) pool-size audit (already ~21 GB clean — little headroom).
