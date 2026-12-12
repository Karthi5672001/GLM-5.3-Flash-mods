<#
.SYNOPSIS
  Step A: official graphs-on comparison point. Prompt B greedy 512 tok x2 runs,
  production config (NO MAYA_GLM_PROF -> CUDA graphs ON, prefetch off).
  Speed from DONE-line decode_ms (parse_summary decode_tok_s_from_done).
  Requires clean GPU start (preflight VRAM gate) — pool size depends on free VRAM.
#>
param([int]$Runs = 2)
$ErrorActionPreference = 'Stop'
$root = (Get-Location).Path
foreach ($v in @('MAYA_GLM_PROF', 'MAYA_GLM_PREFETCH_N', 'MAYA_GLM_PREFETCH_AT', 'GLM_CB_DIR', 'GLM_CB_APPEND', 'GLM_CB_ONLY', 'MAYA_GLM_PROMOTE_MIN')) {
    Remove-Item "Env:$v" -ErrorAction SilentlyContinue
}
$eargs = @(
    '--glm-pack', 'K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF\pack',
    '--tokens-file', (Join-Path $root 'baseline\tokens_prompt_b.txt'),
    '--max-new', '512',
    '--max-context', '32768',
    '--expert-cache', 'auto',
    '--prefill', 'auto',
    '--kv-streaming', 'on',
    '--expert-profile', (Join-Path $root 'project-maya\data\expert-profile-glm.bin'),
    '--ablate', (Join-Path $root 'Maya-data\models\refusal-directions\GLM-5.3-Flash-refusal-direction.gguf'),
    '--ablate-default', 'off',
    '--stats'
)
& (Join-Path $root 'tools_prep\run_baseline.ps1') `
    -EngineExe (Join-Path $root 'project-maya\build\maya.exe') `
    -EngineArgs $eargs `
    -PromptFile (Join-Path $root 'prompts\prompt_b.txt') `
    -Runs $Runs -MinFreeGB 5 `
    -OutRoot 'K:\LM Studio\peasantsmith\glm-baseline' `
    -GitCommit 'f509cbac066915541aa2779a9df7030114a7dbdf'
Write-Host "Parse with: python tools_prep\parse_summary.py --batch <batch above>"
