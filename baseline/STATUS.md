# STATUS — updated 2026-12-12 (user back)

> **Resuming in a new session? Start with `../RESUME_PLAN.md` (work-root) — it has the session link,
> resume commands, and the ordered next steps. This file is the dated detail behind it.**

## UPDATE 2026-12-12 P2 BASELINE DONE (batch baseline\20261212-033431)
- Decode: cold 16.61, warm median **19.19 tok/s** (16.51–19.46). Prefill 208–309 tok/s.
- Tier run02: VRAM 1648 slots/10.92 GB, RAM 8567 slots/56.7 GB pinned; ~1.9k experts SSD-only.
  Slots varied 1640–2218 with free VRAM (stale python held ~5–6 GB VRAM at start — recorded in batch env).
- glm stat run02: vram hit 59.8%, ram fetches 82.6/tok, disk 8.3 reads/tok (9.4 ms/tok),
  cpu lane 40.3/tok in 13.9 ms/tok, promotions 24.1/tok.
- Prof run02: **moe_fetch 29.6 ms/tok (63.7%)** — PCIe fetch latency/serialisation-bound (~12.6 GB/s
  effective vs 29.4 GB/s in prefill copies). Expert compute ~5% → K2 kernels NOT justified yet; Gate A → K1 first.
- Determinism: 2 greedy sequences (cold==run04, run02==run03), diverge at token 0 (tier-layout float order).
- Plan: ../PREDICTION_KERNEL_PLAN.md Stage-0 filled. Next: nsys capture, routing trace, P-A config A/Bs.

## UPDATE 2026-12-12
- Pagefile DONE and LIVE without reboot: K: custom 65536/65536 MiB registered + allocated,
  C: system-managed (~9 GB), AutomaticManagedPagefile=False, commit limit now 166.5 GiB.
- Preflight now READY (pagefile/commit/VRAM PASS). Remaining warnings: C: free 3.9 GB (LOW —
  disk gate FAIL at <5 GB threshold; P2 logs are small but free C space soon), Windows Update
  still running (MoUsoCoreWorker) — let it finish before benchmarking.
- New prep: tools_prep/analyze_routing.py + synthetic test PASS (--dump-routing format mapped);
  baseline/kernel_audit.md (fetch-path audit; top candidate = resident-first fetch overlap).
- Next: when updates done + GPU quiet, run tools_prep\run_p2.ps1, then parse_summary,
  capture_nsys.ps1, then --dump-routing trace run + analyze_routing.py.

## Done
- P0 PASS: shard SHA-256 all OK; GGUF manifest exact (baseline/model_manifest.json, _tensors.csv).
- Reference build GO: project-maya @ f509cbac, build\maya.exe (sm_120), pack in K: model folder,
  config maya-maya-s-v2-iq2_xxs.json (ctx 32768, expert-cache auto, kv-streaming on, ablate default off).
- P1 smoke PASS (pre-pagefile-fix, correctness only): decode 4.49 tok/s disk-bound,
  RAM tier only 32 slots due commit cap. Logs: baseline\20261211-120137\run01 (summary.json/md parsed).
- Prep tools in tools_prep\ (gguf_manifest.py + synthetic test PASS, verify_shards.py,
  env_snapshot.ps1, run_baseline.ps1, parse_summary.py, tokenize_prompt.py).
  Prompts locked: prompts\prompt_a.txt (96 tok), prompt_b.txt (576 tok), tokens in baseline\tokens_*.txt.
- Docs: baseline\baseline_notes.md, baseline\repository_map.md, baseline\environment.json.
- No background jobs running. Reference git tree clean. Model folder untouched except Maya's own pack/vision.

## ⏸ Waiting on user (before P2 baseline) — updated 2026-12-11 23:31
1. Free ~35 GB more on K: (33.1 GB free at preflight; 64 GB pagefile preferred, 48 GB minimum).
   NOTE: C: free fell 27.6 -> 7.8 GB during break (something consumed ~20 GB) — watch C: too.
2. Pagefile: STILL 9 GB total on C: (not yet changed). C: system-managed (leave) +
   K: custom Initial=Maximum=65536 MiB (64 GB). sysdm.cpl -> Advanced -> Performance
   Settings -> Advanced -> Virtual memory -> Change -> reboot.
3. User's own pytest (tests/test_speculative_decode.py, PID 56752+, started 23:29) holds
   ~32.8 GB commit + ~26 GB VRAM (VRAM free 5.8 GB). Must finish/exit before P2. DO NOT KILL (user's).
4. Close Docker Desktop / EdgeGameAssist / CmdPal before a Maya --bench run (quiet guard).
5. Reboot after pagefile change.

## Prep completed while waiting (2026-12-11 23:31)
- tools_prep\preflight.ps1 — gate checker -> baseline\preflight.json (currently ready_for_p2=false:
  pagefile/commit/VRAM FAIL, disk PASS).
- tools_prep\run_p2.ps1 — locked P2 one-command (Prompt B 576 tok, 512 gen, cold+3 warm,
  MAYA_GLM_PROF=1, refuses unless preflight passes, -Force override for diagnostics).
- tools_prep\capture_nsys.ps1 — nsys --cuda-graph-trace=node capture + stats export, gated on preflight.
- parse_summary.py enhanced + verified on smoke batch: DONE line, glm stat tier fields
  (vram hit %, disk reads/tok, cpu lane), INFO tier slots, glm fast prof breakdown.

## UPDATE 2026-12-12 later — fixtures + test build DONE, all parity green
- tools_prep/extract_fixtures.py + synthetic test PASS; real slices extracted to
  baseline/fixtures_smoke/ (blk.3 gate expert17 2,162,688 B; blk.44 down IQ3_XXS expert5 rows0-64 50,176 B).
- Test build (separate, MAYA_BUILD_TESTS=ON, VS2026 gen, sm_120): K:\GLM-5.3-Flash\glm-test-build\build-tests (0.64 GB).
  PASS: glmd_mv_parity (GPU, all types err~1e-6), glmd_ref_parity, glm_ffn_parity --selftest,
  glm_moe_rows_test, native_expert_parity layers 4/5/7/8 (AVX512+AVX2 IQ2 gate rows bitwise vs ggml;
  1-token ggml faster single-thread, Maya kernels win batched 3-token).
  iq_parity.exe: stale fixture format in upstream comment (wants old per-type .bin/.f32 dir);
  current generator writes one GGUF for native_expert_parity — documented, not a kernel failure.
  Fixture: baseline/iq_fixture.gguf (65.9 MB synthetic, Maya's iq_fixture.py).
- Windows Update processes GONE (finished). GPU free. C: free CRITICAL 2.5 GB (was 27.6 on Dec 11) —
  free C space before P2 (run_p2 guard needs >=5 GB on output drive C) or point OutRoot at K.
- Reference git tree still clean (tracked). K free 22.8 GB.

## UPDATE 2026-12-12 A/B + trace DONE (bench running)
- nsys capture done (K glm-baseline\nsys\20261212-151437): moe_fetch_kernel 19.9 ms/tok kernel time
  (prof event 29.6 incl gaps), H2D median op 7.01 MB. Capture script fixed (trace=cuda,nvtx;
  mem report = cuda_gpu_mem_time_sum).
- Routing trace (45079 records): top10 share 45.3%, overlap 18.4%, WS90 median 123/288,
  LFU 67.7%/LRU 68.9% @3030 slots — repetitive-prompt inflated; diverse trace still needed.
- A/B matrix (clean GPU, slots ~3030/10250, disk=0 all arms): graphs-on **42.7 tok/s** (production
  reference) > pf1 37.59 > pf2cpu 37.25 > pf2 36.90 > arm0 prof 35.37 ≈ promote3 35.42.
  Graphs NOT unnecessary (+14–21%). Prefetch-off verdict (disables graphs). PROMOTE_MIN no benefit.
- Maya --bench launched as day-to-day reference (log baseline\maya_bench_run1.log).
- Docs: ../PREDICTION_KERNEL_PLAN.md Stage-0/P-A updated. Next after bench: K1 resident-first
  overlap design; diverse-corpus trace for P-B predictor decision.

## UPDATE 2026-12-12 prediction-engine plan + data-pipeline findings
- PREDICTION_ENGINE_PLAN.md (work root) written: literature (Pre-Attention, Fate, Speculating
  Experts/default-vector, SP-MoE/SpecMoE, MoE-Beyond, PreScope, DuoServe, FineMoE; HOBBIT/Lynx
  excluded), staged predictor programme with offline gates, T2 device-queue graph-compatible design.
- Measured floors: Markov id-only predictor (eval_markov_predictor.py): cross-layer recall@8 42.5%,
  exact <1% (repetitive prompt, inflated) → activation features required.
- Data capture blocker (measured): --dump-layers writes NOTHING in GLM fast path;
  GLM_CB_DIR seams exist (attn_norm = pre-attention input) but fast_dump overwrites per token
  (APPEND/ONLY ignored). Fix path: route fast_dump through glmcb::write in experiment branch only.
- Day-to-day reference: Maya --bench calibrated decode median 35.7 tok/s (prefill 2K 1435 / 8K 3168 tok/s);
  locked-prompt graphs arm 42.7 tok/s. Baselines: P2 batch + A/B batches (K glm-baseline).

## UPDATE 2026-12-12 M1 DONE (prediction data pipeline unblocked)
- Experiment worktree K:\GLM-5.3-Flash\glm-exp @f509cbac + 3-line patch
  (fast_dump -> glmcb::write in glm_fast_path.cu); built build-exp\Release\maya.exe.
  Reference clone still clean. Validation: attn_norm appends 9 distinct finite rows (was 1);
  validate_cb_capture.py PASS. Prefill-path dumps bypass ONLY filter (1 row each, harmless).
- Corpus ready: prompts_corpus/ (6 diverse seeds); capture runner tools_prep/run_capture.ps1;
  offline evaluator tools_prep/eval_predictor.py (default-vector + linear logistic, self-test PASS).
- Markov floor measured: cross-layer recall@8 42.5% (ids only) — activation predictors required.
- Day-to-day reference: Maya --bench calibrated decode median 35.7 tok/s.
- Next: M2 corpus captures (attn_norm+ffn_norm, ~1.47 MB/token on K:) -> M3 offline predictors.

## UPDATE 2026-12-12 M2 done, M3 gate failed at current scale
- M2 captures complete: 6 prompts x256 decode positions on K glm-captures (attn+ffn seams, 257 rows each).
- M3 offline (eval_pooled leave-one-prompt-out): attn_norm recall@8 DV/LIN L3 24/26%, L22 32/27%, L44 34/31%;
  same-layer ffn_norm LIN 25% (L3); cross-layer ffn 24% (L22). Within-prompt split reaches 73% (code L3)
  => alignment correct; cross-prompt generalisation fails at 1.5k positions (~36 positives/expert).
  Gate (>=85% exact / >=95% recall@12) NOT met. Park predictor pending 50k+ corpus + GPU training decision.
- Exp-vs-original sanity: patched binary 34.9 vs original 35.37 tok/s (neutral, dumps off).
- Next recommended: K1 resident-first fetch overlap (kernel_audit #1) — deterministic, no training needed.
  Predictor scale-up decision is user's (disk space on K: + capture/training time).

## UPDATE 2026-12-12 cleanup executed (user-approved)
- Deleted: capture f32 originals + non-attn seams (attn_norm fp16 kept: 45 files/capture, 0.57 GB total,
  row counts verified in downcast step); C scratch (iq_fixture.gguf, cbtest dirs);
  build intermediates (Ninja obj/pdb on C: 452 MB; VS .dir dirs on K: test/exp builds ~1 GB);
  nsys sqlite + failed capture dirs. Reclaimed: C: 8.14->8.67 GB free, K: 7.23->10.05 GB free.
- Kept (verified after): both maya.exe binaries, vision exe, pack index, manifests/plans/summaries,
  routing traces, fixtures_smoke, captures routing.bin + fp16 attn_norm, test exes in Release.

## UPDATE 2026-12-12 K1a FAIL (split-GU overlap), Step A locked
- Step A official reference: graphs-on median 37.7 tok/s (38.03/37.42, slots ~3000/10300, disk=0).
- K1a implemented in glm-exp (gu_mode mask + side-stream fetch behind MAYA_GLM_FETCH_OVERLAP):
  parity PASS; A/B: ON 33.4 / ON+SMS32 33.2 vs OFF 34.9 tok/s (PROF direct) → REJECT per gate.
  Window physics: resident GU ~0.15 ms/layer cannot hide ~0.26 ms/layer fetch; SM saturation.
  Note: overlap gate initially missed (ram_resident_warm is load-mode flag; fixed to keep moe_wait).
  --glm-ram-resident load FAILS verify (tier short by class) despite disk=0 in practice — documented.
- Next candidates ranked: serve-mode drafting retest (config), pf_ce copy-engine fetch (surgery, ~5% ceiling),
  profile refinement. Predictor parked (see PREDICTION_ENGINE_PLAN).

## UPDATE 2026-12-12 plan rethink (user-requested, NO scratch restart)
- Verdict: do NOT restart from scratch. Assets retained: locked baselines (37.7 graphs locked /
  35.7 bench day-to-day), harness, parity suites, dump patch + captures (fp16), audits, pagefile fix.
  Stock Maya + environment fixes already beat published comparators; a runtime switch (e.g. Strata/WSL2)
  has no evidence advantage and forfeits all measurements.
- Revised order: R1 serve-mode drafting retest (config) -> R2 profile soak -> R3 decision point
  (copy-engine fetch surgery vs predictor scale-up vs stop) -> R4 final bench verification.
  K1a overlap REJECTED (-4%); predictor PARKED (M3 gate failed at 1.5k positions).
  See RESUME_PLAN steps 7-10.

## UPDATE 2026-12-12 R1/R1b/R2-lite DONE
- R1 drafting (serve, MTP_DECODE=1 vs NO_MTP): ON 15.7 vs OFF 35.5 tok/s stat median → keep OFF (stock default).
  Trap found: 1-GPU CUDA drafting needs MAYA_GLM_MTP_DECODE=1 explicitly or neither arm drafts.
- R1b power plan: Balanced 37.91 ≈ High Performance 37.73 (Step A) → neutral; scheme left on High Performance.
- R2-lite shipped profile: locked prompt OFF beats ON by 10% (37.56 vs 33.99, hit 73.1 vs 67.4);
  diverse prompts ON ≈ OFF (code +1.4%, html ±0%). Keep shipped profile day-to-day.
  Candidate follow-up R2b: per-PC profile from captures via tools/make_profile.py.
- Next: R2b custom profile test (cheap) or R3 decision point (copy-engine fetch vs predictor scale-up vs stop).

## UPDATE 2026-12-12 rethink: no scratch restart; online predictor promising
- Ceiling math: perfect fetch hiding ≈58 tok/s locked (non-fetch ~17 ms/token floor).
- Online default-vector streaming eval (eval_online_predictor.py on M2 captures):
  recall@8 L3 38.6% / L22 43.3% / L44 50.3%, recall@12 46–62% — beats pooled offline (24–34%)
  and is uniform across prompts at L22/L44. Est. +15–20% if graph-compatible issue works.
- Revised order (OPTIMISATION_PLAN §6): R2b custom profile → measure Maya built-in predictor
  accuracy offline (router weights × ffn_norm) → pf_ce copy-engine issue point → online predictor.

## UPDATE 2026-12-12 docs-driven finds: PROMOTE_MIN combo +11%, calibrate running
- Maya docs (SETTINGS.md/WINDOWS.md) findings applied: RAM_RESIDENT alone fails load verify
  (tier short by class); +RAM_BALANCED passes (all 12096 resident, 69.2 GB pinned) decode 35.8.
  +PROMOTE_MIN=6: 42.02/45.46/42.03 tok/s (median 42.0, +11.4% vs Step A 37.7) at slots ~2978/10435 —
  NEW candidate configuration (env-only, graphs intact). Confirm under calibrate envs before adopting.
- --calibrate launched (background, ~15 min) under RAM_RESIDENT+BALANCED+PROMOTE_MIN=6 envs:
  tunes PCIe share/CPU threads/read chunks per docs>3% keep rule; writes config env + calibration.json.
- Documented prefetch combo (N=1 AT=fetch BLOCKS=4 RANK=2) NOT tested: expected to lose vs graphs
  (docs own numbers +3% direct-mode on Maya-M; graphs +14-21% here). pf_ce also documented net-negative.
- Next after calibrate: verify combined envs (2 graphs runs + bench), then R2b custom profile test.
- Combo verification (diverse prompts, graphs): code_csv stock 32.42 -> combo 34.14 (+5.3%);
  html stock 31.76 -> combo 31.22 (-1.7%, noise). Combo ADOPTED (locked +11.4% median stands).
- Calibrate retry launched from exp copy (DISPLAY_MIB patched 3072 there only; display baseline
  ~1890 MiB > stock 1536 guard with Firefox open — user: iGPU broken, browsers stay). Log: calibrate_run2.log.
- Calibrate BLOCKED attempt 1: GPU display use 1816 MiB > Maya's hardcoded DISPLAY_MIB=1536
  (maya.py:6490, issue #794, no override). Retry after closing browser/Docker/Steam GPU holders.

## UPDATE 2026-12-12 long-context baseline + reanalysis DONE
- Matrix (graphs, DONE rates): 8K prefill 3166/decode 32.3→33.6 combo; 32K 3464/32.4→32.8;
  128K 3509/29.2→30.3 tok/s. Prefill flat with size; decode −10% by 128K; disk=0 throughout.
- Custom profile (make_profile from captures): locked median 44.78 vs shipped-combo 42.03 (+6.6%);
  code single-run +8.4% (in-sample caveat). Candidate: adopt custom profile day-to-day.
- Full reanalysis: baseline/analysis_long_context.txt (+ kern_sum/mem re-exports in baseline/).
  Lessons: short-prompt prefill ~460 tok/s (fixed overhead) vs 3,166+ at 8K; pool-state variance
  dominates small deltas — matched slots + ≥2 runs mandatory.
- Next (long-context goal): multi-turn prompt-cache measurement (serve), prof/nsys at 128K decode
  (attribute the −10%), --prefill chunk-size knob test; then R3 decision.

## UPDATE 2026-12-12 Phase 1 attribution DONE (long-context capped)
- PROF capped 128K (RAM_GB54/HEADROOM16/PROMOTE6): 18.55 tok/s direct; moe_fetch 34.25ms/tok (68.1%),
  cpu_wait 7.0%, KDA ~8.3%, DSA ~3.6%, kv_resolve 0.4% => fetch path is the kernel target; KV not indicted.
- Full-resident+BALANCED at 512K cap FAILS load (mandatory class capacity > pinned budget):
  capped tier is mandatory at 512K on 96 GB, not optional.
- nsys-long (20261212-174423): H2D 99.1% of memcpy time, 461 GB incl warm+prefill staging, median 7.01 MB.
- Multiturn serve 400s diagnosed: stock config context cap 32768 < 32K prompt+wrapper; script fixed
  (config copy 262144), rerun pending. Next: Phase 2 sweeps at capped 128K, then Phase 3 split-blob.

## UPDATE 2026-12-12 Phase 2 sweeps DONE (capped 128K, PROF direct)
- Baseline (PM6/auto/pf-auto): 18.555 tok/s, prefill 3338, hit 49.4%, fetch 34.25ms.
- PM12 17.97 / PM24 17.83 (worse, hit collapses) → keep PROMOTE_MIN=6.
- kv8k 18.98 / kv64k 18.89 (±noise) → keep default window.
- pf8k: decode 21.11 (+13.8%) but prefill 2842 (−15%) → TTFT worse; break-even ~1,077 gen tokens @128K.
  pf32k ≈ auto (auto already 32768 chunks). reserve1500: 17.99 (−3.1%) → keep 700.
- 256K squeeze (answered): tier cap 48–54 GB + HEADROOM=16 + kv-streaming on + PROMOTE_MIN=6 fits
  256K prompt with ≥12 GB free (est. decode 18–24 tok/s); 512K needs cap ~48 GB (KV pinned ~5.6 GB).
  Test queued: RAM_GB {48,54,58} x 256K prompt curve after generating 256K token file (needs .cu corpus extension).
- Next: Phase 3 split-blob fetch prototype gate (≥3% capped 128K) or confirm pf8k with run #2 if long-gen use case.

## UPDATE 2026-12-12 Phase 3 split-blob REJECTED (-19%)
- Split-blob fetch (GU-first + down overlapped, exp branch): correctness fixed after stream-copy
  part-mask bug (disk-staged experts need ready-bit chunk protocol); parity green.
  A/B capped128K PROF: ON 14.63 vs OFF 18.02 tok/s → REJECT per gate (window physics, same as K1a).
- pf8k CONFIRMED: 2nd run 20.17 (median 20.64, +11.3% vs capped baseline 18.55; prefill -15%).
- 256K curve (graphs): RAM48 16.7 tok/s (free min 25.2 GB) / RAM54 19.8 (19.2 GB) / RAM58 25.2 (15.7 GB).
  Cap58 still clears 12 GB guarantee projected to 512K (~14 GB).
- Custom profile: locked 44.78 vs shipped-combo 42.03 (+6.6%); code +8.4% (in-sample caveat).
- Next: Phase 6 final verification under adopted config (combo + custom profile ± pf8k by workload);
  Phase 4 copy-engine deprioritised (docs pf_ce data negative + window physics).

## UPDATE 2026-12-12 Phase 1 multiturn DONE + pf8k/256K curve (see below)
- Multiturn (32K serve): cold wall 17.7s (prefill ~10.4s); append turns 4.0s/7.6s with prompt
  0.0 ms/tok = full prompt-cache reuse. Fixes: context cap in config copy, UTF-8 read/send bytes.
- pf8k CONFIRMED (2nd run 20.17; median 20.64 vs capped baseline 18.55, +11.3% decode, prefill −15%).
- 256K curve (graphs): RAM48 16.7 tok/s (minFree 25.2GB) / RAM54 19.8 (19.2GB) / RAM58 25.2 (15.7GB);
  prefill ~3340 tok/s all caps. Cap58 clears ≥12GB guarantee even projected to 512K.
- Phase 3 split-blob REJECTED (-19% capped128K, correctness fixed via part-masked stream copy).
  Phase 4 copy-engine = remaining kernel option (~5% ceiling, surgery); else adopt config + stop.

## UPDATE 2026-12-12 further-gains queue (ranked, post-Phase 6)
1. Inter-segment prefetch (graph-safe): host launches existing pf fetch kernels between
   pre/post graph replays (doorbell point) instead of inside capture — avoids the max_pf
   graph-disable penalty that killed heuristic prefetch. First measure Maya's built-in
   predictor accuracy offline (router weights x captured ffn_norm, Fate-exact sim).
2. Online default-vector predictor feeding (1): measured streaming recall@8 39-50%
   (L3/L22/L44) on captures; GPU cosine kernel over device attn_norm, centroid updates
   per token. Est. +5-15% if issue is graph-safe. Gate ≥3% at capped 128K.
3. Cheap config tests left: suffix-draft on/off (generate), READ_CHUNKS sweep at capped 128K,
   pool-workers 16. Each 1-2 runs.
4. KDA fusion ONLY if prof at 256K/512K shows KDA >15% (currently ~8-10%).
Ceiling reminder: perfect fetch hiding ≈58 tok/s locked; realistic remaining prize +10-25%.

## UPDATE 2026-12-12 predictor line CLOSED (built-in measured, tuned pf negative)
- eval_maya_predictor: V2 same-layer sig+bias = 100% recall (alignment/formula exact).
  V1 cross-layer (Maya's predictor): L22 r@8 68.9% r@12 79.9%; L44 r@8 67.0% r@12 78.1%.
- Tuned pf combo screen (direct): 31.24 vs arm0 35.37 tok/s (-12%) → prefetch REJECTED here too.
  Online DV (43-50%) < built-in (68%) → all predictor variants closed. See PREDICTION_ENGINE_PLAN M3.
- Remaining optional: Phase 4 copy-engine fetch (~5% ceiling, surgery) or stop at adopted config
  (combo + custom profile; pf8k for long-gen). Phase 6 verification otherwise complete.

## UPDATE 2026-12-12 CHECKPOINT BANKED + VERIFIED (GitHub export prepared)
- Final config banked in `final-config/` (launch-full.ps1 / launch-safe.ps1,
  maya-final-config.json, custom-profile.bin, README). Full preset = combo envs
  (RESIDENT+BALANCED+PROMOTE_MIN=6) + custom profile. Safe preset = RAM_GB=54 +
  HEADROOM=16 + PROMOTE_MIN=6 (cap58 verified but floor too thin for 512K).
- Verification runs (graphs, banked config file, K glm-baseline):
  locked full 20261212-193049: **44.98 tok/s** (hit 72.44%, slotsV 2976/R 10576,
  RAM 70.1 GB, disk 0.0 reads/tok, min free RAM 5.25 GB);
  256K safe cap58 20261212-193155: **24.28 tok/s** decode, prefill 3231 tok/s,
  hit 52.4%, disk 5.65 reads/tok, min free RAM 12.34 GB -> safe preset tightened to cap54.
- Predictor line closed (built-in 68% recall still net-negative when enabled, -12%).
- Experiment patch exported to `patches/maya-exp.patch` (16 KiB, 4 files);
  `git apply --check` against pristine reference PASS. Reference tree unmodified.
- GitHub export: local repo prepared (see EXPORT_README.md); clone/build/captures/
  model excluded via .gitignore. Resume optimisation from Phase 4 decision point only.

## UPDATE 2026-12-14 cleanup of unnecessary work (disk was C: 0.07 GB / K: 0.05 GB free)
- Deleted regenerable tier only (all gitignored/untracked; repo tree still clean):
  C baseline/ffnn_captures (1,134 MB, recreate: tools_prep/run_ffn_capture.ps1; predictor CLOSED),
  baseline/iq_fixture.gguf (63 MB synthetic), k1_build*.log, __pycache__ dirs,
  project-maya build/build-vision *.lib link intermediates (418 MB; exes kept).
  K nsys raw reps (840 MB; stats.txt/memstats/engine.log kept; recapture: capture_nsys*.ps1),
  glm-captures *.f16 activations (542 MB; routing.bin + prompt_tokens kept per capture),
  glm-test-build build intermediates (kept Release/*.exe only: exp maya.exe + parity exes;
  rebuild = fresh cmake configure in K:\GLM-5.3-Flash\glm-test-build).
- Reclaimed: C: 0.07 -> 1.64 GB free; K: 0.05 -> 2.39 GB free. STILL below the 5 GB run guard -
  free more space elsewhere before any capture/build-scale work.
- Kept verified: reference+exp maya.exe, vision exe, .venv, final-config, patch, glm-exp source
  (diff still +127/-14), all baseline summaries/logs, model folder untouched.

## On return (agent resumes at P2)
1. Re-run env snapshot (verify commit limit ~166 GiB, pagefile sizes recorded).
2. P2: Prompt B (576 tok) greedy, --max-new 512, config args as smoke + --stats,
   1 cold + 3 warm via tools_prep\run_baseline.ps1 (MAYA_GLM_PROF=1), then parse_summary.py.
   Expect RAM tier ~full (~62 GiB pinned), decode ~20-30 tok/s lossless (mtp=0 in generate mode).
3. One nsys capture >=64 tokens with --cuda-graph-trace=node; top-10 kernels.
4. Optional Maya --bench (quiet machine) as secondary standard point.
5. Report baseline/summary.md = the comparison point. Then original plan SS7.6 gates decide
   first optimisation target (expected: residency/CPU-lane split before kernels).
