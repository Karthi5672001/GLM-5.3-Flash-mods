# GLM-5.3-Flash Maya-S-v2 — Windows optimisation checkpoint (2026-12-12)

Performance programme for PeasantSmith's GLM-5.3-Flash Maya-S-v2 GGUF on Windows 11 /
RTX 5090 / 96 GB RAM, using mw00/project-maya v1.2.11 @ f509cbac (separate upstream clone,
not vendored here). Start with `RESUME_PLAN.md` (session link + next steps) and
`OPTIMISATION_PLAN.md` (consolidated plan + measured facts).

## Headline numbers (this machine)
- Day-to-day (`maya --bench`): **36.3 tok/s** decode, prefill 1434 (2K) / 3174 (8K) tok/s
- Locked-prompt graphs reference: **44.98 tok/s** verified with final config
  (batch 20261212-193049, hit 72.4%, disk 0 reads/tok)
- Long context: 128K prefill 3,520 tok/s · decode 29–30 tok/s · 256K decode 24.28 tok/s
  verified at RAM cap58 (min free RAM 12.3 GB), so the banked safe preset uses cap54
  (~19–20 GB free-RAM floor) with ≥12 GB RAM free guaranteed
- First-run stock reference was 4.49 tok/s (9 GB pagefile, SSD-bound) — see baseline/STATUS.md

## Contents
- `final-config/` — banked day-to-day configuration (launchers + custom expert profile)
- `tools_prep/` — harness: baselines, sweeps, captures, routing/predictor analysis
- `baseline/` — manifests, summaries, plans, audits (raw run logs gitignored)
- `prompts/`, `prompts_corpus/`, `baseline/long_prompt_*.txt` — locked test inputs
- `patches/maya-exp.patch` — experiment-branch diff vs upstream (dump-append patch,
  K1 fetch-overlap + split-blob prototypes [rejected], calibrate threshold tweak);
  the reference tree itself is unmodified
- `*_PLAN.md`, `baseline/STATUS.md` — programme state and verdicts

## Not included (regenerate / download separately)
- Model GGUFs: peasantsmith/GLM-5.3-Flash-Maya-GGUF `Maya-S-v2-IQ2_XXS` (96.5 GB, 3 shards)
- project-maya clone + build (clone @ f509cbac, run setup; needs CUDA 13.3 + VS2026 + ≥40 GB pagefile)
- Activation captures (K: glm-captures, fp16 downcast) — recapture: build exp binary
  (apply patch in a worktree), then `tools_prep/run_capture.ps1` per prompt
- Nsight reps (K: glm-baseline\nsys*) — recapture via tools_prep/capture_nsys*.ps1

## Reconstruction (fresh machine)
1. Pagefile: custom 65536 MiB on the model SSD + system-managed on C: (commit limit lesson — see plans).
2. Clone mw00/project-maya @ f509cbac; `START-MAYA.bat --setup --yes --plain --no-start --gguf-dir <model folder> --model Maya-S-v2-IQ2_XXS` (pack built in place, no model copy).
3. Copy `final-config/` launchers; use `launch-full.ps1` (≤128K) or `launch-safe.ps1` (256K–512K, RAM guarantee).
4. Verify: `tools_prep/preflight.ps1`, then `tools_prep/run_graphs_ref.ps1` (expect ~37.7 std / ~45 final-config tok/s locked).

## Resume optimisation
See `LONG_CONTEXT_IMPLEMENTATION_PLAN.md` (Phase 4 copy-engine fetch is the only remaining
kernel option, ~5% ceiling) and `PREDICTION_ENGINE_PLAN.md` (predictor parked with revival criteria).
Rejected with measurements (do not re-attempt): fetch overlap variants, heuristic prefetch,
MTP drafting on 1 GPU, split-blob fetch, learned predictor at ≤1.5k positions.
