# Repository map — mw00/project-maya @ f509cbac (VERSION 1.2.11), verified 2026-12-11

Clone: `project-maya/` in work root. `git rev-parse HEAD` = pinned f509cbac066915541aa2779a9df7030114a7dbdf, tree clean.

## Launcher / setup / build
- `START-MAYA.bat` — Windows entry: finds Python >=3.10 (py -3 first -> 3.14.6 here), creates `.venv`, runs `maya.py`.
- `maya.py` (~957 KB, ~14.8k lines) — setup, build, pack, bench, serve orchestration.
  - `--check` verified: RTX 5090 usable, CUDA 13.3, driver 621.40, VS Build Tools 18, CMake 4.4, RAM 94 GB.
    **Warns pagefile 9 GB too small (issue #20): pinned RAM tier + VRAM charged to RAM+pagefile on Windows;
    cites 2.4-4.1 -> 8.4-11 tok/s on a 5090 from fixing it. Custom >=40 GB required.**
  - `compile_engine()` maya.py:3656 — CMake: `-DMAYA_ENABLE_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=<sm_120 from GPU>
    -DMAYA_NATIVE_EXPERTS=ON -DMAYA_GGML_DIR=<llama checkout>`; Ninja from venv pip if present else default
    generator (VS on Windows). Jobs capped at RAM/4GB. Target `maya`.
  - `tools_step()` maya.py:3602 — pip-installs PY_PACKAGES into .venv, fetches llama.cpp at pinned commit.
- `CMakeLists.txt` (177 KB) — engine build definition; `setup.py`/`setup.sh`/`maya.sh` are the Linux/installer paths.

## Model pack (GGUF stays authoritative, single copy)
- `pack_step()` maya.py:5163 — run by `tools/iq_pack.py --compat-bf16` with `MAYA_GGUF_PY=<llama>/gguf-py`.
  Writes `<gguf-dir>/pack/` (~1 GB: tensor index, small float weights, tokenizer). **Experts stay in the GGUF files.**
  Requires gguf-dir writable; calls `check_sha256(shards)` before packing.
- `src/core/glm_model.cu` — `load_pack`: engine finds GGUF files at `<pack>/..`.
- Model table maya.py:144 `Maya-S-v2-IQ2_XXS` (dense_mib 7088, slot_mib 284.9), DEFAULT_CONTEXT=32768 (maya.py:123).

## GLM engine (src/core + src/kernels/cuda)
- Model/graph: `src/core/glm_model.cu`, `glm_layer_graphs.hpp`, `glm_fast_path.cu`, `glm_fast_state.hpp`,
  `src/kernels/cuda/glmd_graph.cu`, `glmd_fast.cu`, `glmd_dec.cu`, `glmd_batch.cu`.
- Expert tier: `src/core/glm_tier_plan.*`, `glm_tier_lane.*`, `glm_tier_numa.*`, `glm_heat_evict.cpp`,
  `glm_pool_classes.cpp`; CPU lane + PCIe staging + VRAM pool (see docs/SETTINGS.md rows:
  `MAYA_GLM_RAM_GB`, `MAYA_GLM_RAM_HEADROOM_GB` default 6, `MAYA_GLM_EXPERT_CACHE`, `MAYA_GLM_RESERVE_MB`,
  `--expert-cache auto`, `MAYA_GLM_PROF` tier timing lines in engine log).
- FFN/matvec kernels: `src/kernels/cuda/glm_ffn.cu`, `glmd_mv_dots.cuh`, `glmd_mv_ext.cuh`, `glm_batch.cu`, `glm_fast.cu`.
- KDA: `src/kernels/cuda/glm_kda.cu`, `glm_mixer.cu`; DSA/indexer: `glm_dsa.cu`, `glm_dsa_indexer.cuh`, `glm_dsa*.cu`;
  mHC: `glm_hc.cu`; prefill: `glm_prefill.cu`, `glm_prefill_dsa.cu`, `glm_prompt_dsa*.cuh/cu`.
- Drafting: `src/core/glm_mtp.cu`, `glm_mtp_state*`, `glm_dflash.cu`, `glm_ngram_draft.cpp`;
  disable with `MAYA_GLM_NO_MTP=1` (docs/SETTINGS.md:151).
- Platform: `src/platform/memory.cpp`, `direct_file.cpp`, `memory_test.cpp` (Windows memory/file paths live here).
- Reference ggml: `ref/upstream-llama.cpp/ggml.h` — ggml_type enum (IQ2_XXS=16, IQ3_XXS=18, IQ2_S=22, MXFP4=39).

## Bench / report / serve
- `maya.py --bench` (maya_bench.py standard): installed-model speed test, writes `maya-bench.txt`;
  `--bench-smoke` = load+answer check only; `--compare BUILD` = A/B vs another build (alternated, exactness first);
  `--bench-tokens FILE` writes greedy tokens JSON. Requires installed config + Maya stopped + quiet-machine lock.
- `maya.py --report` -> `maya-report.txt`. Dashboard/API serve on :8080 (serve/).
- Config: setup writes `run-maya-<model>` config; engine env knobs via `--env KEY=VALUE` (docs/SETTINGS.md, ~230 rows).

## Tests (existing harness to reuse for fixtures)
- `tests/glm_dsa/` — tier plan/lane/engine, CPU/GPU parity, graph, MTP state, NUMA diag.
- `tests/glm_*_test.cu/.cpp` — moe rows, mmq glu, mv bench, pack graph, memory, layers.
- `tools/glm_cache_sim.py`, `glm_expert_prior.py`, `calibrate_glm.py` — routing/cache analysis starting points.
- `data/glm5-synth.gguf` — synthetic GLM fixture already in repo.

## Windows specifics that matter here
- Pagefile/commit charging (--check warning above) — baseline is invalid until pagefile >=40 GB + reboot.
- CPU lane pinning is Linux-only (`MAYA_GLM_CPU_PIN`: "on Windows the engine pins nothing").
- WDDM-only GeForce: display reserve handled by `--vram-reserve-mib` (default 700) / `MAYA_GLM_RESERVE_MB`.
