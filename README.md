# GLM-5.3-Flash (Maya-S-v2) — Windows performance optimisation

> **Checkpoint result:** day-to-day decode **36.3 tok/s** (`maya --bench`), locked-prompt
> long generation **44.98 tok/s**, and **256K-context decode at 20–24 tok/s** with a
> guaranteed ≥12 GB of free system RAM — all lossless (exact top-8 routing, every
> selected expert executed), on a single RTX 5090 under Windows 11.
> Versus the as-first-installed experience (4.49 tok/s, SSD-bound), decode is roughly
> **8× faster**; versus stock Maya correctly configured, day-to-day chat is ≈+2% and
> long locked generations are **+19%**. The honest attribution is in
> [Performance differences](#performance-differences) below.

This repository is the complete evidence pack for that programme: the banked
day-to-day configuration, the measurement harness, locked test prompts, run
summaries, the experiment-branch patch, and the dated plans/verdicts that show
what was tried, what worked, and what was rejected with measurements.

The engine itself (**Project Maya**, `mw00/project-maya` v1.2.11 @
`f509cbac066915541aa2779a9df7030114a7dbdf`) and the model checkpoint
(**PeasantSmith GLM-5.3-Flash Maya-S-v2 IQ2_XXS**, 3 GGUF shards, 96.5 GB) are
*not* vendored here — see [Reconstruction](#reconstruction-fresh-machine).

---

## Table of contents

- [Goals](#goals)
- [Machine and model facts](#machine-and-model-facts)
- [Performance differences](#performance-differences)
  - [Headline: original vs optimised](#headline-original-vs-optimised)
  - [Scaling with context length](#scaling-with-context-length)
  - [Positives, negatives, and honest attribution](#positives-negatives-and-honest-attribution)
- [Final configuration (banked)](#final-configuration-banked)
- [What was changed — and what deliberately was not](#what-was-changed--and-what-deliberately-was-not)
- [Rejected experiments (measured, do not re-attempt)](#rejected-experiments-measured-do-not-re-attempt)
- [Repository contents](#repository-contents)
- [Reconstruction (fresh machine)](#reconstruction-fresh-machine)
- [Verifying the numbers](#verifying-the-numbers)
- [Resume optimisation roadmap](#resume-optimisation-roadmap)
- [Caveats](#caveats)

---

## Goals

1. **Lossless first.** The primary path must keep exact top-8 routing and execute
   every selected expert: no expert skipping, no router biasing/substitution,
   no requantising Q6_K weights. Any lossy lever would be a separate,
   explicitly flagged experiment with perplexity gates.
2. **Definite long-context speedup.** Target a real, end-to-end gain at up to
   ~512K context (codebase-scale prompts), not just short-chat numbers.
3. **Keep the PC usable.** Retain **at least 12 GB free system RAM** during
   long-context runs so the desktop, browser, and agent tooling keep running
   (the iGPU on this machine is broken/disabled and must not be relied on).
4. **Native Windows, single GPU.** RTX 5090 32 GB, PCIe Gen5 ×16, no WSL2
   detour, no second GPU, no model copy (one authoritative checkpoint on `K:`).
5. **Evidence-gated changes.** Every retained optimisation must pass parity /
   greedy-token-agreement checks and gain **≥3% end-to-end** (MoE-layer-only
   wins below 10% are rejected when applicable). The pristine upstream
   reference build stays untouched; experiments live behind env flags in a
   separate tree.

## Machine and model facts

| Item | Value |
|---|---|
| GPU | NVIDIA GeForce RTX 5090, 32 GB, PCIe Gen5 ×16 |
| CPU / RAM | AMD Ryzen 7 9800X3D (AVX-512), 96 GB DDR5-6000 |
| OS / toolchain | Windows 11 Pro, CUDA 13.3, VS2026, CMake 4.4, Nsight 2026.1.3 |
| Engine | Project Maya v1.2.11 @ `f509cbac066915541aa2779a9df7030114a7dbdf`, built `sm_120` |
| Model | GLM-5.3-Flash Maya-S-v2 IQ2_XXS, 3 shards, SHA-256 verified |
| Architecture | 46 blocks (incl. NextN), 3 leading dense layers, 288 experts, top-8 routing, 1 shared expert, embedding 4096, expert FF 2048, 34 KDA layers, SwiGLU clamp 10.0 |
| Tensor inventory | 1,412 tensors; 96,459,070,840 tensor bytes in 96,468,592,256 file bytes (`baseline/model_manifest_tensors.csv`) |
| Pagefile (critical fix) | C: system-managed **plus** K: custom 65536/65536 MiB → commit limit **166.5 GiB** |

> ⚠️ The pagefile was the single biggest blocker: stock, the 9 GB pagefile
> collapsed the RAM expert tier to 32 slots and decode ran at 4.49 tok/s
> (93% of time in expert fetch). Do not revert it.

---

## Performance differences

### Headline: original vs optimised

| Scenario | Original (stock, as installed / stock config) | Optimised (this checkpoint) | Difference |
|---|---:|---:|---:|
| First-ever run (pre-pagefile-fix smoke, disk-bound) | 4.49 tok/s | — | — |
| Locked prompt, CUDA graphs, long generation (512 tok) | 37.7 tok/s median | **44.98 tok/s** | **+19.3%** |
| Day-to-day chat answers (`maya --bench`) | 35.7 tok/s median | **36.3 tok/s** median | +1.7% (noise) |
| 128K context, full RAM tier | 29.2 tok/s | 29.3–30.3 tok/s | ≈0% |
| 128K context, RAM-capped (≥12 GB free guaranteed) | — | 18.3 tok/s · 21.1 tok/s with `--prefill 8192` | new capability |
| 256K context, RAM-capped | — | **24.28 tok/s** @ cap58 · 19.8 @ cap54 · 16.7 @ cap48 | new capability |
| Prefill (128K) | 3,509 tok/s | 3,520 tok/s | ≈0% (already flat) |
| Multi-turn append @32K | prompt-cache reuse (stock feature) | prefill **0.0 ms/tok** on append turns | saves ~10 s/turn |

Primary references used throughout: stock `--bench` 35.7 tok/s, stock locked
graphs reference 37.7 tok/s (two runs: 38.03 / 37.42). Contaminated or
single-run numbers (e.g. an early 42.7 tok/s, P2 with unrelated GPU load) were
explicitly **not** used as comparison points.

### Scaling with context length

Graphs on, full tier unless marked capped. TTFT = prefill time only (excludes
~48 s cold engine load).

| Prompt length | Prefill | TTFT | Decode | Notes |
|---:|---:|---:|---:|---|
| 576 tok (locked) | ~460 tok/s | ~1.3 s | **44.98 tok/s** | short-prompt fixed overhead dominates the prefill *rate* |
| 8K | 3,166 tok/s | 2.6 s | 33.6 tok/s | disk = 0 reads/tok |
| 32K | 3,442 tok/s | 9.5 s | 32.8 tok/s | disk = 0 |
| 128K | 3,520 tok/s | 37.4 s | 30.3 tok/s full · 18.3 tok/s capped (cap54) | `--prefill 8192`: 21.1 tok/s decode, −15% prefill |
| 256K | ~3,230–3,340 tok/s | ~78–81 s | 24.28 tok/s @cap58 · 19.8 @cap54 · 16.7 @cap48 | capped tier only; min free RAM 12.3 GB @cap58, 19.2 GB @cap54 |
| 512K | not measured (~160 s projected) | — | not measured | full-resident mode **fails to load** at a 512K context cap; capped tier is mandatory |

Key observations:

- **Prefill is flat** (~3.2–3.5K tok/s from 8K all the way to 256K), so TTFT
  grows linearly with prompt size. The apparently poor ~460 tok/s rate on the
  576-token locked prompt is fixed overhead amortisation, not a scaling problem.
- **Decode decays gently in the full tier** (33.6 → 30.3 tok/s, 8K→128K, −10%)
  as the VRAM expert-cache hit rate falls (72% locked → ~48–55% at 128K), so
  more experts are fetched from RAM per token.
- **In the RAM-capped tier the fall is steeper** and SSD staging appears
  (e.g. 14.3 disk reads/tok at capped 128K; 5.65/tok at 256K cap58). Profiling
  at capped 128K attributes token time as: **`moe_fetch` 68.1%**, CPU-lane wait
  7.0%, KDA ~8.3%, DSA ~3.6%, KV-resolve 0.4%. Long context hurts decode
  through *expert-tier pressure*, not through attention/KV compute.
- **Multi-turn largely cancels TTFT**: follow-up turns reuse the full cached
  prefix (measured prompt cost 0.0 ms/tok; a 32K cold turn took 17.7 s wall,
  append turns 4.0 s / 7.6 s), which is the common iterative-code-work pattern.
- **Generated-token count** does not degrade the per-token rate within measured
  windows (256–512 tokens at steady rate); cost per token is set by context
  length × cache hit rate.

### Positives, negatives, and honest attribution

**Positives**

- Long generations are **+19.3%** vs the stock graphs reference (44.98 vs
  37.7 tok/s) under the banked config; day-to-day chat is ~36 tok/s.
- **128K–256K contexts are usable with a guaranteed ≥12 GB free-RAM floor**
  (measured minima: 15.7 GB @256K cap58 probe, 19.2 GB @cap54, 12.34 GB in the
  cap58 verification run — hence the banked safe preset is cap54).
- In clean full-tier configurations, **disk reads/token = 0** (everything is
  VRAM/RAM-resident; no SSD streaming in the hot path).
- Multi-turn append turns reuse the whole prefix, saving ~10 s per turn at 32K.

**Negatives / costs**

- **Most of the headline 4.49 → ~36 tok/s jump is the pagefile fix** (moving
  the bottleneck from SSD to PCIe) plus stock CUDA graphs — i.e. correct
  configuration of stock Maya, not new kernels. Retained kernel changes
  contribute **0%** day-to-day (see rejected experiments).
- Config gains are **workload-dependent**: combo + custom profile is +19% on
  long locked generations but +1.7% (noise) on short `--bench` answers.
- `--prefill 8192` trades **−15% prefill/TTFT for +11% decode** at capped
  128K; break-even is ≈1,100 generated tokens per load.
- Resource costs: 64 GB pagefile on the model SSD; the full-speed preset pins
  ~70 GB RAM (free-RAM floor ~5 GB — use the capped preset when multitasking
  matters); optimisation env vars must be present at every launch.

**Bottom line:** vs stock Maya correctly configured we are +2% day-to-day and
+19% on long generations; vs the as-installed first run, roughly **8× faster
decode** — with the caveat that the pagefile, not any kernel, did the heavy
lifting.

---

## Final configuration (banked)

In [`final-config/`](final-config/) — see [`final-config/README.md`](final-config/README.md):

| Preset | Launcher | Env vars | Measured expectation |
|---|---|---|---|
| Full-speed (≤128K ctx) | `final-config/launch-full.ps1` | `MAYA_GLM_RAM_RESIDENT=1`, `MAYA_GLM_RAM_BALANCED=1`, `MAYA_GLM_PROMOTE_MIN=6` | locked 44.98 tok/s · bench 36.3 tok/s |
| Long-context-safe (256K–512K) | `final-config/launch-safe.ps1` | `MAYA_GLM_RAM_GB=54`, `MAYA_GLM_RAM_HEADROOM_GB=16`, `MAYA_GLM_PROMOTE_MIN=6` (no resident mode) | 256K decode ~21 tok/s, free-RAM floor ~19–20 GB |

Both use `maya-final-config.json` with `--expert-profile` pointed at the
per-PC custom profile (`custom-profile.bin`, built from routing captures:
+6.6% locked vs the shipped profile, neutral on short chat). Stock fallback
is `project-maya/START-MAYA.bat` with no env vars.

**Hard rules learned (do not rediscover):**

- CUDA graphs ON is worth +14–21%. Never run day-to-day with `MAYA_GLM_PROF`,
  seam dumps, or `MAYA_GLM_PREFETCH_N>0` set — all disable graph capture.
- MTP drafting (`MAYA_GLM_MTP_DECODE=1`) is −56% on one RTX 5090. Leave unset.
- Expert-pool size depends on free VRAM at engine start: close other GPU apps
  for peak numbers and record slot counts in every benchmark.
- Driver/CUDA/VS updates invalidate comparisons — re-run `--bench` after any update.

---

## What was changed — and what deliberately was not

- **Changed (retained, day-to-day):** Windows pagefile/commit capacity;
  launch env configuration (resident+balanced tier, `PROMOTE_MIN=6`);
  a custom per-PC expert profile; capped-tier preset for long contexts.
- **Not changed:** the upstream Project Maya source in the reference clone
  (tracked tree clean @ `f509cbac`), the model checkpoint (single copy on
  `K:`, Maya pack built in place, no re-download), and numerics — all retained
  paths are lossless with parity suites green
  (`glmd_mv_parity`, `glmd_ref_parity`, `glm_ffn_parity --selftest`,
  `glm_moe_rows_test`, `native_expert_parity`).
- **Experiment-only:** all kernel work lives in
  [`patches/maya-exp.patch`](patches/maya-exp.patch) (dump-append patch,
  rejected fetch-overlap/split prototypes, calibrate-threshold tweak for the
  experiment copy only). It applies cleanly to the pristine reference
  (`git apply --check` PASS) but is **not** used day-to-day.

## Rejected experiments (measured, do not re-attempt)

| Idea | Result | Why |
|---|---|---|
| Resident-first fetch overlap (split gate/up, side stream) | **−4%** (33.4 vs 34.9 tok/s) | ~0.15 ms/layer compute window cannot hide ~0.26 ms fetch; SM saturation |
| Split-blob fetch (gate/up-first + overlapped down) | **−19%** at capped 128K (14.63 vs 18.02) | same window physics; launch overheads dominate |
| Heuristic prefetch (Maya built-in, tuned combo) | **−12%** (31.24 vs 35.37 direct) despite 68% predictor recall | prediction + launch + wasted copies exceed time saved; also disables CUDA graphs |
| Learned next-expert predictor | parked/closed | pooled offline recall@8 24–34% at 1.5K positions; online default-vector 39–50% < built-in 68%; revival needs 50k+ positions + GPU training |
| MTP drafting (1 GPU) | **−56%** (15.7 vs 35.5 tok/s) | verify fetches don't amortise at this residency |
| `PROMOTE_MIN` 12 / 24 | worse (17.97 / 17.83 vs 18.55) | hit rate collapses; keep 6 |
| VRAM reserve 1500 MiB | −3.1% | keep 700 MiB default |
| KV-window changes | ±noise | keep default |
| Lossless gate-weight compression | ≤1.2% theoretical | IQ2_XXS gate slice entropy ≈7.95 bits/byte — nothing to gain |

The one remaining kernel idea, **copy-engine fetch** (~5% ceiling, invasive),
was deprioritised: three independent fetch-hiding mechanisms measured negative
on this hardware because the per-layer overlap windows are simply too thin.

---

## Repository contents

| Path | Contents |
|---|---|
| [`final-config/`](final-config/) | Banked day-to-day config: launchers, `maya-final-config.json`, custom expert profile |
| [`tools_prep/`](tools_prep/) | Harness: preflight, baseline/graphs/long-context runners, parsers, capture + predictor-evaluation scripts |
| [`baseline/`](baseline/) | Model manifest (CSV + JSON), run summaries, kernel audit, dated `STATUS.md`, locked long prompts, routing traces, fixtures |
| [`prompts/`](prompts/) · [`prompts_corpus/`](prompts_corpus/) | Locked test prompts (576-token reference + 6 diverse seeds) |
| [`patches/maya-exp.patch`](patches/maya-exp.patch) | Experiment-branch diff vs upstream (not used day-to-day) |
| `*_PLAN.md`, [`RESUME_PLAN.md`](RESUME_PLAN.md) | Programme plans, gates, and the session-resume/checkpoint record |

Not included (regenerate/download separately): the 96.5 GB model GGUFs, the
`project-maya` clone + build, activation captures (~1.1 GB, fp16 downcast),
and Nsight reports. `.gitignore` enforces this; raw per-run logs are also
excluded while summaries are kept.

## Reconstruction (fresh machine)

1. **Pagefile first:** C: system-managed + custom **65536/65536 MiB** on the
   model SSD (target commit limit ≳166 GiB with 96 GB RAM). This is the
   #1 lesson of the whole programme — see `OPTIMISATION_PLAN.md`.
2. Clone `mw00/project-maya` @ `f509cbac066915541aa2779a9df7030114a7dbdf`;
   run setup with the model folder (pack is built in place; experts are not copied):
   `START-MAYA.bat --setup --yes --plain --no-start --gguf-dir <model folder> --model Maya-S-v2-IQ2_XXS`
   (needs CUDA 13.3 + VS2026).
3. Copy [`final-config/`](final-config/): use `launch-full.ps1` for ≤128K
   contexts, `launch-safe.ps1` for 256K–512K with the RAM guarantee (it derives a
   config copy with `--max-context 524288` by default; `-MaxContext N` overrides).
4. Verify with the scripts below; expect ~37.7 tok/s stock / ~45 tok/s
   final-config on the locked prompt.

## Verifying the numbers

```powershell
# 0. Gates: pagefile/commit, VRAM, disk
powershell -File tools_prep\preflight.ps1

# 1. Official locked-prompt references (graphs ON, greedy, 512 tok)
powershell -File tools_prep\run_graphs_ref.ps1          # stock: expect ~37.7 tok/s median

# 2. Long-context matrix (8K / 32K / 128K, stock vs combo)
powershell -File tools_prep\run_long_matrix.ps1

# 3. Day-to-day reference
python project-maya\maya.py --bench --bench-wait 1 --config final-config\maya-final-config.json
```

Protocol notes that matter: ≥2 runs per arm, matched VRAM/RAM slot counts,
record free VRAM at engine start, and never compare PROF/direct-mode runs
against graphs-on references (PROF disables CUDA graphs and costs 14–21%).

## Resume optimisation roadmap

In order (see [`RESUME_PLAN.md`](RESUME_PLAN.md) checkpoint section):

1. **Phase 4 copy-engine fetch** prototype — last kernel option, ~5% ceiling,
   surgery on the doorbell/service-thread path; gate ≥3% end-to-end at capped 128K.
2. **True 512K-prompt test** — extend the corpus past the current 412K tokens,
   run the capped preset end-to-end, verify the free-RAM floor at full length.
3. **Cheap config leftovers** — suffix/n-gram drafting on/off, `MAYA_GLM_READ_CHUNKS`
   sweep at capped 128K, `--pool-workers 16`.
4. **KDA fusion only if** profiling at 256K/512K shows KDA >15% of token time
   (currently ~8–10%).

Otherwise: stop at the banked config. Explicitly not worth pursuing on this
hardware: expert-math micro-kernels (~5% ceiling), prefill work (already flat
at ~3.5K tok/s), KV/DSA kernels (<5% combined), MTP drafting, and predictors
without new evidence.

## Caveats

- All numbers are single-machine (RTX 5090 / 9800X3D / 96 GB) with Maya
  v1.2.11 @ `f509cbac`; absolute rates will differ elsewhere, but the
  attribution (fetch-bound decode, flat prefill, pagefile dominance) should transfer.
- Pool-state variance dominates small deltas: slot counts vary with free VRAM
  at load, so ≥2 runs with matched slots are mandatory for any <10% claim.
- The 512K figure is a projection, not a measurement; the custom profile is
  partly in-sample for the code prompt it was measured on (+8.4% there vs
  +6.6% on the held-out-style locked prompt).
- Disk headroom on the experiment machine was tight throughout (C: ~8.7 GB,
  K: ~9–10 GB free at checkpoint); capture-scale work needs space freed first.
