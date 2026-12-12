# GLM kernel audit (paper audit, 2026-12-12) — Maya v1.2.11 @ f509cbac, Windows sm_120

Sources: src/core/glm_fast_path.cu, glm_fast_state.hpp, src/program/generate.cpp,
src/kernels/cuda/{glm_ffn,glm_fast,glmd_mv_dots,glm_kda,glm_dsa}.cu*, docs/SETTINGS.md,
tools_prep smoke profile (baseline\20261211-120137, MAYA_GLM_PROF=1, pre-pagefile-fix).

## Decode MoE flow per layer (fast_moe_experts, glm_fast_path.cu:7725)
1. `gf::moe_route` — router (sigmoid+bias, top-8) + shared-expert gate/up; writes q8_1 activation.
   Also computes next-layer route prediction + promotion bookkeeping (ProvRoute).
2. Prefetch issue (optional): next layer's predicted experts copied on side stream `ps`
   (timing env MAYA_GLM_PREFETCH_AT=route|fetch|cpu; count MAYA_GLM_PREFETCH_N — note in-code:
   "measured a net LOSS on Mercury", glm_fast_state.hpp:589).
3. `gf::moe_wait` — disk-only experts park the device until host reads land
   (skipped when `ram_resident_warm`).
4. `gf::moe_fetch` — ONE launch per layer: copies every non-VRAM selected expert
   RAM->VRAM slot over PCIe. **All resident experts idle until the whole fetch completes.**
   (Skipped entirely only in all_resident mode; comment at :7766 cites ~2.5 ms/token
   of empty-launch overhead avoided there on another part.)
5. Experts run (grouped kernels over VRAM slots; CPU-lane experts computed by pool threads
   during the shared-expert window only — generate.cpp:6558: window 0.038 ms vs CPU work
   0.514 ms/layer in their measurement), deterministic sum in plan order.

## Measured stage costs (smoke, SSD-bound config — absolute ms/token)
moe_fetch 212.8 (93.4%) | kda_proj_mv 2.80 | moe_gate_up 1.46 | router_shexp_mv 1.43 |
kda_out_mv 1.08 | moe_down 1.01 | moe_wait 0.96 | moe_route 0.93 | dsa_out_mv 0.78 |
kda_rec 0.45 | kda_prep 0.44 | dsa_q_mv 0.41 | mla_out 0.34 | mla_attend 0.26 | dsa_select 0.14 |
CPU lane calibration: 0.220 ms/expert (8 thr) vs 0.134 ms PCIe. Tier: VRAM 2813 slots, RAM 32 (commit-capped).

## Optimisation candidates (in expected-value order, all behind existing-style env A/B flags)
1. **Resident-first overlap (original plan Phase 10 analogue):** split `moe_fetch` completion
   per expert/subset (events) and launch grouped compute for already-resident experts while
   PCIe fetches land. Maya currently serialises fetch->compute per layer. Expected largest
   post-pagefile win if P2 shows moe_fetch still dominant; must beat launch overhead of
   extra grouped launches (measure with nsys; graphs complicate — likely split fetch into
   2-3 completion groups rather than per-expert).
2. **moe_fetch copy efficiency:** pinned staging chunk sizes, copy-engine utilisation (pf_ce
   service-thread mode exists as MAYA_GLM_PF_CE), issue rate. nsys copy-engine busy % decides.
3. **Gate/up fusion:** SwiGLU clamp is a separate tiny kernel (glm_ffn.cu:13
   `glm_swiglu_clamp_kernel`) — audit whether grouped GU already fuses it on the fast path;
   fuse clamp+multiply into GU epilogue if separate (45 extra launches/token).
4. **Promotion policy:** MAYA_GLM_PROMOTE_MIN (aged route count before keeping a fetched
   expert in VRAM) and expert-profile preload — tune from our own --dump-routing trace
   (tools_prep/analyze_routing.py ready; format: int32 layer,k + ids + fp32 weights).
5. **CPU-lane overlap window:** currently only shared-expert work hides CPU experts
   (0.038 ms vs ~0.5 ms CPU/layer measured by authors on another part). Prefetch-at-cpu mode
   and larger windows are the lever if CPU lane share grows post-fix; verify AVX-512 IQ2
   rows (iq2v_rows.cpp) are selected on Zen 5 (0.220 ms/expert calibration).
6. **KDA/DSA:** only if post-fix prof shows >15% (smoke absolute ~4.8/~2 ms per token —
   borderline KDA, no DSA). Tiny-kernel launch fusion candidates: kda_prep/rec/out_mv.

## Graphs vs prof/prefetch confound (found 2026-12-12, glm_fast_path.cu:7873-7875, :860)
CUDA-graph decode is disabled when ANY of: MAYA_GLM_PROF set (`F->prof_on`), dump flags on,
or `F->max_pf > 0` (prefetch on). Consequences:
- All our PROF=1 runs (P1 smoke, P2 baseline) are DIRECT-LAUNCH numbers. Production graphed
  decode (no prof, no prefetch) is a separate arm — measure via DONE-line decode_ms.
- Prefetch A/Bs inherently pay the direct-launch penalty — likely explains the in-code
  "prefetch measured a net LOSS on Mercury" note. Fair comparison: graphed-default vs
  prefetch-on (direct), with DONE timings for both.
- nsys capture with PROF=1 profiles direct launches (per-kernel times valid; graph nodes absent).

## Windows-specific notes
- Build proven: nvcc 13.3 + VS2026 host, sm_120, CUDA graphs on WDDM (smoke ran graphed path).
- Pinned allocations are commit-charged: ring/staging sizes must be set after pagefile fix
  (now 166.5 GiB limit) and bounded (disk landing ring was 96 experts/692 MB pinned in smoke).
- GeForce WDDM: no TCC/MPS; ncu counters may be restricted — engine's own MAYA_GLM_PROF
  stage timings + nsys are the primary perf data here.
- Tests: build separate build dir with MAYA_BUILD_TESTS=ON for iq_parity / glm_dsa suites;
  reference build stays pristine.
