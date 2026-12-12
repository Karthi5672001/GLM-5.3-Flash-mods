<#
.SYNOPSIS
  Routing-trace capture: one engine run (Prompt B, 512 greedy) with --dump-routing.
  Trace lands in baseline\traces\trace_promptb_<stamp>.bin (derived data, ~3 MB).
  Analyse after: python tools_prep\analyze_routing.py <trace> --manifest baseline\model_manifest_tensors.csv --slots <vram_slots from P2 summary> --out baseline\routing_report.json
#>
$ErrorActionPreference = 'Stop'
$root = (Get-Location).Path
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$traceDir = Join-Path $root 'baseline\traces'
New-Item -ItemType Directory -Force -Path $traceDir | Out-Null
$tracePath = Join-Path $traceDir "trace_promptb_$stamp.bin"

$env:MAYA_GLM_PROF = '1'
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
    '--dump-routing', $tracePath
)
& (Join-Path $root 'tools_prep\run_baseline.ps1') `
    -EngineExe (Join-Path $root 'project-maya\build\maya.exe') `
    -EngineArgs $eargs `
    -PromptFile (Join-Path $root 'prompts\prompt_b.txt') `
    -Runs 1 -MinFreeGB 5 `
    -OutRoot 'K:\LM Studio\peasantsmith\glm-baseline' `
    -GitCommit 'f509cbac066915541aa2779a9df7030114a7dbdf'
Write-Host "trace: $tracePath"
