# Implementation Plan — next work (from OPTIMISATION_PLAN.md, 2026-12-12)

Companions: OPTIMISATION_PLAN.md (consolidated plan + gates), RESUME_PLAN.md (session link),
PREDICTION_ENGINE_PLAN.md (parked predictor), baseline/k1_design.md (K1a rejection record).

## Objective
Squeeze the remaining measured headroom (fetch latency) with the cheapest experiments first,
under locked gates: graphs-on reference 37.7 tok/s (locked Prompt B) and Maya --bench 35.7 tok/s
(day-to-day) are the numbers to beat. No kernel code until config experiments are exhausted.

## Phase 0 — Session hygiene (every session, ~2 min)
1. `tools_prep/preflight.ps1` — all gates PASS (pagefile/commit/VRAM/disk); kill nothing, wait if held.
2. Quiet GPU: no Docker/pytest/other GPU holders; record free VRAM/RAM in the run env snapshot.
3. `git -C project-maya status` clean; disk: C: ≥5 GB, K: ≥5 GB (20 GB for builds).
4. Never update driver/CUDA/VS mid-series.

## Phase R1 — Serve-mode drafting A/B (config only) — NEXT
Build `tools_prep/run_serve_ab.ps1`:
1. Launch dashboard server from the installed config (port 8080 free check; `/health` wait ~60 s load).
   Arm OFF adds `MAYA_GLM_NO_MTP=1` to the server process env (cleanest toggle, no config edits).
2. Requests: GLM chat format, thinking off (bench_chat style), greedy (temperature=0 via API),
   3 locked topics (bench topics), max_tokens 256, sequential. Warm-up request first (discarded).
3. Timing: server engine log DONE lines (gen/prompt/prompt_ms/decode_ms) parsed by new
   `tools_prep/parse_serve_log.py`; client wall time as cross-check. nvidia-smi sampling like harness.
4. Arms: drafting ON vs OFF, 3 requests each arm (fresh server start per arm), record slots/hit%.
   Gate: ON ≥ +3% median decode tok/s → keep drafting on (document in config notes);
   else leave off/unset. Also record MTP acceptance stats if the log prints them.
Risks: first-serve drafting calibration may run (minutes) — force explicit drafting mode via env
for both arms to avoid calibration variance; server shutdown between arms (Ctrl+C equivalent:
stop process by PID we launched).

## Phase R1b — OS knob A/B (cheap, same session if time)
1. Record `powercfg /getactivescheme`. Two graphs-ref runs (run_graphs_ref.ps1) Balanced (current).
2. User switches to High performance → two runs → revert to Balanced.
Gate: ≥3% median → keep High performance for benchmarking (note in STATUS); else revert, document.
HAGS/Game-Mode: deferred (reboot-gated, low EV) — only if R1/R1b disappoint and time remains.

## Phase R2 — Profile-learning soak
1. Serve copy-config with `--expert-profile-save` appended (work-root config copy, reference config untouched).
2. Run ~10 generations (mixed bench topics); compare hit% first-session vs saved-profile preload session.
Gate: ≥2% hit-rate gain → enable save in day-to-day config notes; else document neutral.

## Phase R3 — Decision point (present costs, user picks ONE)
Option A (kernel, ~5% ceiling): copy-engine fetch for current-layer misses via pf_ce-style service
thread (memcpyAsync on copy stream + pf_flag wait inside graph). Files: glm_fast_path.cu tier/doorbell,
generate.cpp drive loop. Needs design doc first (like k1_design.md), parity + A/B gates as before.
Option B (research): predictor scale-up — free ≥20 GB on K:, capture 50k+ positions (attn-only fp16
≈18 GB), GPU training (torch, triton-venv), offline gate ≥85% exact / ≥95% recall@12 before engine work.
Option C (stop): bank current performance (37.7 locked / 35.7 bench), archive verdicts, final report.
Default if undecided: C with A/B evidence preserved for later.

## Phase R4 — Final verification & report
1. Maya `--bench` re-run (calibrated) + graphs reference re-run (2 runs) under final configuration.
2. Update STATUS/RESUME/OPTIMISATION_PLAN final state; report vs original:
   first-smoke 4.49 tok/s (SSD-bound prof) → final day-to-day bench figure.

## Results (2026-12-12)
- **R1 drafting: REJECTED.** Serve A/B (bench topics, greedy): drafting ON 15.7 tok/s stat median
  vs OFF 35.5 tok/s (−56%). Note: 1-GPU CUDA drafting requires `MAYA_GLM_MTP_DECODE=1`
  (glm_mtp.cu mtp_decode_wanted; default off) — first harness attempt had it off in both arms
  (identical stats exposed it). Stock default (off) is correct on 1×5090; do not enable.
- **R1b power plan: NEUTRAL.** Balanced 37.91 vs High Performance Step-A median 37.73 tok/s
  (graphs ref protocol). Scheme was already High Performance; restored after test. Keep High (harmless).
- **R2-lite profile on/off:** locked repetitive prompt: OFF 37.56 vs ON 33.99 tok/s (profile −10%,
  hit 73.1 vs 67.4%). Diverse prompts: code_csv ON 30.15 vs OFF 29.74; html ON 28.96 vs OFF 28.91
  (neutral). Verdict: keep shipped profile for day-to-day; locked-prompt penalty is a repetitive-text
  artefact (runtime promotion adapts perfectly there). Follow-up candidate: per-PC profile built from
  our captures via tools/make_profile.py (routing dumps are Strata format) — R2b, cheap offline test.

## Long-context track (goal revision 2026-12-12)
Baseline measured (stock vs combo, DONE rates): prefill 8K 3166 / 32K 3464 / 128K 3509 tok/s (flat);
decode 32.3→29.2 stock, 33.6→30.3 combo (−10% by 128K). Custom profile: locked +6.6% over shipped-combo.
Next measurements before any kernel work:
1. Multi-turn serve test: cold 128K prefill vs second-turn append (prompt-cache reuse) TTFT.
2. PROF + nsys at 128K decode segment: attribute −10% (DSA indexer vs KV-stream copies vs pool shrink).
3. --prefill chunk-size knob (auto vs 8192/16384/32768) at 128K prefill.
Kernel candidates ONLY from those profiles (DSA indexer fusion / KV prefetch / prefill MMQ),
each behind env flag + parity + ≥3% gate at the relevant size.

## Gates (every phase)
Parity/token-agreement where kernels change · ≥2 runs/arm, warm median, slots recorded ·
e2e ≥3% to keep a change · fallback = unset env / stock config · reference tree pristine.
