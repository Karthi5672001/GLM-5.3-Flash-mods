# Implementation Plan — Long-Context Performance Kernel (GLM-5.3-Flash Maya-S-v2)

Goal (revised 2026-12-12): **definite boost in long-context inference performance for code
development**, under a hard usability constraint: **≥12 GB system RAM left free** for desktop
apps while running at up to **512K context** on Windows / RTX 5090 / 96 GB RAM.
Short-context locked-prompt speed is secondary. Lossless/exact-routing constraint stands.

## 0. Established baselines (measured, this session)
| Configuration | Prefill | Decode |
|---|---:|---:|
| Locked prompt (576 tok), graphs, stock | — | 37.7 tok/s median (Step A) |
| Locked prompt, combo envs* | — | 42.0 tok/s median (3 runs) |
| Locked prompt, combo + custom profile | — | 44.78 tok/s median (2 runs) |
| Maya --bench day-to-day (chat) | 2K 1435 / 8K 3168 tok/s | 35.7 tok/s median |
| 8K repo prompt, stock / combo | 3166 / 3165 tok/s | 32.34 / 33.63 tok/s |
| 32K repo prompt, stock / combo | 3464 / 3442 tok/s | 32.45 / 32.79 tok/s |
| 128K repo prompt, stock / combo | 3509 / 3520 tok/s | 29.20 / 30.28 tok/s |
| 128K prompt, 512K cap, **RAM-capped** (tier 58 GB, headroom 14) | — | **22.45 tok/s**, free RAM min 15.2 GB, disk 7.0 reads/tok, hit 46.0% |

\* combo = `MAYA_GLM_RAM_RESIDENT=1 MAYA_GLM_RAM_BALANCED=1 MAYA_GLM_PROMOTE_MIN=6` (env-only, graphs intact).
Custom profile = `baseline/custom-profile.bin` built from capture routing traces (+6.6% locked vs shipped-combo).

Rejected/completed experiments (do not repeat): K1a split-GU overlap −4% (window physics);
heuristic prefetch (disables graphs, net negative); MTP drafting −56%; power plan neutral;
shipped-vs-no profile prompt-dependent (keep shipped/custom, see Phase 2).

## 1. Memory budget for the target configuration (512K context, ≥12 GB free)
- Physical RAM 93.6 GiB. Measured free-before-load ≈81 GB with desktop apps running.
- Budget: expert RAM tier (capped) + pinned KV copy (grows with prompt: ~1.4 GB @128K, ~5.6 GB @512K)
  + runtime/OS growth (~3 GB) must leave ≥12 GB free at the *minimum* observed during generation.
- Reference settings: `--kv-streaming on`, `--max-context 524288`,
  `MAYA_GLM_RAM_HEADROOM_GB=16`, `MAYA_GLM_RAM_GB=54`, `--vram-reserve-mib 1500`, combo envs above.
  Predicted free-RAM floor ≈ 81 − 54 − 5.6 − 3 ≈ 18 GB. Verify empirically every run via harness samples (min free_phys_gb).
- Commit: pagefile already 73 GB total (limit 166.5 GiB) — pinned tier + KV + VRAM charges fit with margin.

## 2. Phase 1 — Attribute the capped long-context cost (measurement, no code) — DONE 2026-12-12
- Capped 128K PROF (RAM_GB=54, HEADROOM=16, PROMOTE_MIN=6): decode 18.55 tok/s (PROF direct);
  **moe_fetch 34.25 ms/tok = 68.1%**, moe_cpu_wait 7.0%, KDA total ~8.3%, DSA total ~3.6%,
  kv_resolve 0.4%, moe_wait 0.6%. Fetch path is the target; KV/DSA are not (Phase 5 not justified).
- Full-resident mode at 512K cap **cannot load**: balanced mandatory class capacity exceeds pinned
  budget (needs KV+prefill-lending reserves at 512K). Capped tier is mandatory at 512K on 96 GB.
- nsys capped (nsys-long\20261212-174423): H2D memcpy 99.1% of copy time, 461 GB total incl.
  warm+prefill staging, median op 7.01 MB (expert-sized); moe_fetch_kernel dominant decode kernel.
- Multi-turn serve test DONE (2026-12-12, baseline/multiturn\20261212-185447): cold 32K turn wall 17.7 s
  (prefill ~10.4 s ≈3,160 tok/s, decode 35.3 tok/s stat); append turns 4.0 s / 7.6 s with
  **prompt 0.0 ms/tok — full prefix reuse via prompt cache** (decode 39.8 / 37.4 tok/s).
  Journey fixes applied: config-copy context cap 262144; UTF-8 read + explicit UTF-8 byte body
  (PS5.1 ANSI mangling caused the original 400s).

## 2. Phase 1 — Attribute the capped long-context cost (measurement, no code)
1. PROF run at 128K prompt with capped config (headroom 16 / RAM_GB 54): stage breakdown
   (moe_fetch, moe_wait/disk, moe_cpu_wait, dsa_*, kda_*, router) vs full-tier 128K run.
2. nsys capture of decode segment at 128K capped: memcpy H2D bytes/time split by size class
   (expert blobs ~7 MB vs KV blocks), copy-engine busy %, kernel gaps around moe_fetch.
3. Multi-turn serve test (fix first: config copy `--max-context 262144`; the 400s were the stock
   32K cap): cold 32K TTFT vs append-turn TTFT with prompt-cache reuse.
**Gate:** proceed to kernel work only on the largest measured component. If KV copies dominate → Phase 4;
if fetch/disk dominates → Phase 3; if CPU lane dominates → Phase 2 tuning first.

## 3. Phase 2 — Config/policy sweeps at capped 128K (no code, ~1 session) — DONE 2026-12-12
Baseline capped (PM6/kv-default/pf-auto): decode 18.555, prefill 3338 tok/s, hit 49.4%, fetch 34.25 ms/tok.
- PROMOTE_MIN 12: 17.97 (−3.2%, hit 41.3%) · 24: 17.83 (−3.9%, hit 38.0%) → keep 6. Higher gating starves adaptation after long prefill.
- --kv-resident 8192: 18.98 (+2.3%) · 65536: 18.89 (+1.8%, cpuMs 19.2→15.6) → noise; keep default 32768.
- --prefill 8192: decode 21.11 (+13.8%, hit 52.0%, fetch 28.5) but prefill 2842 tok/s (−15%, +~7 s TTFT @128K).
  Break-even ≈1,077 generated tokens (256K: ≈6,900). Only worth it for very long generations per load; default auto (≈32768 chunks, pf32k = baseline) preferred for interactive TTFT.
- --vram-reserve-mib 1500: 17.99 (−3.1%, slots −78) → keep default 700 unless desktop paging observed.
All n=1/arm — deltas <±3% are noise; pf8k decode delta exceeds noise but needs a confirmation run if adopted.

## 3. Phase 2 — Config/policy sweeps at capped 128K (no code, ~1 session)
One variable at a time, graphs mode, 256 decode tokens, record slots + min free RAM:
- `PROMOTE_MIN` ∈ {6 (current), 12, 24} — churn vs adaptation at depth.
- `--kv-resident` ∈ {8192, 32768 (current), 65536} — VRAM window vs expert pool tradeoff.
- `--vram-reserve-mib` ∈ {700, 1500} — pool size vs desktop safety.
- `--prefill` chunk ∈ {auto, 8192, 32768} — prefill time at 128K (DONE prompt_ms).
- Custom profile vs shipped at 128K (profile built from short captures; check transfer to long context).
**Gate:** adopt any knob ≥3% at matched slots with free-RAM floor ≥12 GB; lock the winning config as the kernel baseline.

## 4. Phase 3 — Split-blob fetch kernel (experiment branch, env-flagged)
Design (extends the failed K1a, addresses its failure physics):
- Fetch kernel gains byte-range parameters: issue **gate/up range** `[0, down_off)` first on the
  side stream; issue **down range** `[down_off, blob)` on the copy/side stream *before* launching
  gate/up compute, so down transfer overlaps GU compute.
- Gate/up (existing `gu_mode` mask from K1a) computes resident + arrived experts; event wait;
  gate/up for late arrivals if needed; single ordered `moe_down` (accumulation order preserved).
- `moe_wait` (disk staging) retained before any fetch issue — disk experts pipeline GU-bytes first too.
- Files: `src/kernels/cuda/glm_fast.cu` (fetch kernel ranges), `include/maya/kernels/glm_fast.hpp`
  (launcher sigs), `src/core/glm_fast_path.cu` (sequencing, `MAYA_GLM_FETCH_SPLIT=1`, default off).
- SM-contention guard: fetch blocks via existing `MAYA_GLM_FETCH_SMS` cap sized so resident GU
  has SMs to run (start 64, sweep 32/64/128 in A/B).
**Gates:** parity (`native_expert_parity`, `glmd_mv_parity`) green → A/B at capped 128K:
≥3% e2e to keep, ≥5% to invest in Phase 4. Also verify locked-prompt graphs not regressed >1% (flag off = stock).

## 5. Phase 4 — Copy-engine transport (only if Phase 3 shows SM contention is the limiter)
- Service-thread `cudaMemcpyAsync` fetch (pf_ce pattern) for GU/down ranges; completion via
  existing flag-wait kernel inside the graph (`moe_pf_wait` pattern) — graphs preserved.
- Host issue point is the per-layer doorbell (route ring is host-mapped); descriptors only,
  correctness still governed by the true router.
**Gate:** ≥5% cumulative over Phase 3 at capped 128K, else revert to Phase 3 or stock.

## 6. Phase 5 — KV-block prefetch for DSA (only if Phase 1 indicts KV copies ≥10% of token time)
- Measure DSA selection overlap between consecutive tokens (instrument or infer from copy volumes).
- If overlap high: prefetch next token's likely KV blocks on copy stream during FFN;
  predictor = previous token's selected pools (no training needed).
**Gate:** ≥3% at 128K capped decode with zero output divergence beyond known float-order variance.

## 7. Phase 6 — Final verification & adoption
1. Full matrix re-run under final config+kernel: locked graphs (2 runs), 8K/32K/128K stock-vs-final,
   Maya --bench, multiturn serve test. Report vs original table (Step-A 37.7 / bench 35.7 / capped 22.45).
2. Document exact day-to-day settings for the user (env vars + config args) in RESUME_PLAN/STATUS.
3. Reference tree stays pristine; experiment branch merged only via user-approved patch set with flags default-off.

## Risks & non-goals
- Graph capture: any host-issued async op in the hot path breaks capture — Phases 3–5 keep launches
  as fixed kernels with device-side descriptors, or measure direct-mode ceiling first and stop if <5%.
- Disk: K: ~9.8 GB free, C: ~8.7 GB — rebuilds on K: build-exp only; no new model copies; captures stay fp16.
- Pinned RAM never exceeds cap + KV budget; every run's harness samples must show free-RAM floor ≥12 GB.
- Non-goals: expert skipping/substitution (lossy), MTP drafting (−56% measured), heuristic prefetch
  re-tests, predictor scale-up (parked; revisit only if Phases 3–5 show fetch still >30% and user approves data cost).

## 9. After Phase 6 — adoption & optional returns (2026-12-12)
1. **Adopt config presets for day-to-day use**: (a) Full-speed (locked/bench-proven: combo envs +
   custom profile, no RAM cap) for ≤128K contexts; (b) Long-context-safe (RAM_GB=54–58,
   HEADROOM=16, kv-streaming on, vram-reserve 1500) for 256K–512K. Deliver as launch env
   wrappers around START-MAYA.bat (process env is honoured by maya.py alias_env) — reference
   config untouched unless user approves a setup-again with --env baking.
2. **Serve soak**: enable --expert-profile-save in the day-to-day config copy; compare hit% and
   decode over real code sessions vs the static custom profile; keep whichever wins.
3. **True 512K prompt test**: extend corpus with src .cu files (>512K tokens available), run capped
   config: verify load, prefill time, decode, and free-RAM floor ≥12 GB at full 512K length.
4. **Multiturn tuning**: prompt-cache checkpoint intervals (--prompt-cache-every /
   --decode-cache-every) for iterative code edits on large contexts; measure append-turn TTFT.
5. **Optional kernel returns (decision-gated, present costs first)**: Phase 4 copy-engine fetch
   (~5% ceiling, surgery) OR predictor scale-up (50k+ positions, ~18 GB fp16, GPU training;
   offline gate ≥85% exact / ≥95% recall@12). Default if undecided: stop at Phase 6 plateau.
6. **Housekeeping**: re-run --bench after any driver/CUDA/VS change (comparisons invalid across
   them); periodic disk tidy (K: captures/batches, C: build artifacts); experiment branch verdicts
   stay documented in baseline/k1_design.md + PREDICTION_ENGINE_PLAN.md.
