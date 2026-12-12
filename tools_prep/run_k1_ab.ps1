<#
.SYNOPSIS
  K1a A/B: experiment binary, MAYA_GLM_FETCH_OVERLAP off vs on, PROF=1 (direct-launch
  ceiling test, baseline/k1_design.md). 2 runs per arm, Prompt B greedy 512 tok.
  Batches -> K:\LM Studio\peasantsmith\glm-baseline\<stamp>. Compare via ab_compare.py.
#>
param([int]$RunsPerArm = 2)
$ErrorActionPreference = 'Stop'
$root = (Get-Location).Path
$expExe = 'K:\LM Studio\peasantsmith\glm-test-build\build-exp\Release\maya.exe'
if (-not (Test-Path $expExe)) { throw "experiment maya.exe not found: $expExe" }
$env:MAYA_GLM_PROF = '1'
Remove-Item Env:GLM_CB_DIR, Env:GLM_CB_APPEND, Env:GLM_CB_ONLY, Env:MAYA_GLM_PREFETCH_N -ErrorAction SilentlyContinue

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
$arms = @(
    @{ name = 'k1_off'; overlap = $false },
    @{ name = 'k1_on';  overlap = $true }
)
$batches = @()
foreach ($arm in $arms) {
    if ($arm.overlap) { $env:MAYA_GLM_FETCH_OVERLAP = '1' } else { Remove-Item Env:MAYA_GLM_FETCH_OVERLAP -ErrorAction SilentlyContinue }
    Write-Host "=== $($arm.name) overlap=$($arm.overlap)"
    $before = Get-ChildItem 'K:\LM Studio\peasantsmith\glm-baseline' -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
    & (Join-Path $root 'tools_prep\run_baseline.ps1') -EngineExe $expExe -EngineArgs $eargs `
        -PromptFile (Join-Path $root 'prompts\prompt_b.txt') -Runs $RunsPerArm -MinFreeGB 5 `
        -OutRoot 'K:\LM Studio\peasantsmith\glm-baseline' -GitCommit 'f509cbac066915541aa2779a9df7030114a7dbdf'
    $after = Get-ChildItem 'K:\LM Studio\peasantsmith\glm-baseline' -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
    $new = $after | Where-Object { $_ -notin $before } | Select-Object -First 1
    if ($new) { $batches += $new; Write-Host "batch: $new" }
}
Remove-Item Env:MAYA_GLM_FETCH_OVERLAP -ErrorAction SilentlyContinue
if ($batches.Count -gt 0) {
    & (Join-Path $root 'project-maya\.venv\Scripts\python.exe') (Join-Path $root 'tools_prep\parse_summary.py') --batch $batches
    Write-Host "batches: $($batches -join '; ')"
}
