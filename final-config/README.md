# Final config — GLM-5.3-Flash Maya-S-v2 (checkpoint 2026-12-12)

Measured day-to-day configuration for this PC (RTX 5090 32 GB, 96 GB RAM, Windows 11).
All numbers are on this machine with Maya v1.2.11 @ f509cbac.

## Presets
| Preset | Launch | Env vars | Expected (measured) |
|---|---|---|---|
| Full-speed (≤128K ctx) | `launch-full.ps1` | `RAM_RESIDENT=1 RAM_BALANCED=1 PROMOTE_MIN=6` | locked 44.8 tok/s · bench 36.3 tok/s |
| Long-context-safe (256K–512K) | `launch-safe.ps1` | `RAM_GB=54 RAM_HEADROOM=16 PROMOTE_MIN=6` (no resident mode) | 256K decode ~21 tok/s, free-RAM floor ~19–20 GB (cap58 measured 12.3 GB — too thin for 512K) |

Both use `maya-final-config.json` = installed config with `--expert-profile` pointed at the
custom per-PC profile in this folder (`custom-profile.bin`, built from routing captures;
+6.6% locked vs shipped profile, neutral on short chat).

`launch-safe.ps1` writes a derived config copy with `--max-context 524288` by default
(`-MaxContext 262144` to override) so the long-context preset works out of the box; the
banked `maya-final-config.json` itself stays at the stock 32768 cap.

## Optional: long-generation mode
Add `--prefill 8192` to the config args (or the launch args): decode +11% at capped 128K,
prefill −15% (TTFT). Break-even ≈1,100 generated tokens per load. Default (auto) otherwise.

## Prerequisites (already done on this PC)
- Windows pagefile: C: system-managed + K: custom 65536/65536 MiB (commit limit 166.5 GiB). **Do not revert.**
- Maya setup completed (engine `project-maya\build\maya.exe`, pack in the K: model folder).
- Power scheme: High performance (Balanced measured identical; either is fine).

## Revert to stock
Use `project-maya\START-MAYA.bat` (installed config, shipped profile, no env vars).
Stock references: bench 35.7 tok/s, locked graphs 37.7 tok/s.

## Hard rules learned (do not rediscover)
- CUDA graphs ON is worth +14–21%: never run day-to-day with `MAYA_GLM_PROF`, dumps, or
  `MAYA_GLM_PREFETCH_N>0` set (all disable capture).
- MTP drafting (`MAYA_GLM_MTP_DECODE=1`) is −56% on 1×5090. Leave unset.
- Pool size depends on free VRAM at engine start: close other GPU apps for peak numbers;
  record slots in every benchmark.
- Driver/CUDA/VS updates invalidate comparisons — re-run `--bench` after any update.
