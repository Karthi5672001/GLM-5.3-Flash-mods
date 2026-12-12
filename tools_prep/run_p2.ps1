<#
.SYNOPSIS
  Locked P2 baseline: Prompt B (576 tok), greedy, --max-new 512, 1 cold + 3 warm.
  Same engine args as the P1 smoke (config-identical), MAYA_GLM_PROF=1.
  Refuses to run unless preflight gates pass (pagefile/commit/VRAM/disk), unless -Force.
.EXAMPLE
  powershell -File tools_prep\run_p2.ps1            # after pagefile fix + reboot, GPU free
  powershell -File tools_prep\run_p2.ps1 -Force     # override gates (e.g. diagnostic re-run)
#>
param(
    [int]$Runs = 4,
    [switch]$ColdFirst = $true,
    [switch]$Force
)
$ErrorActionPreference = 'Stop'
$root = (Get-Location).Path

& (Join-Path $root 'tools_prep\preflight.ps1') | Out-Null
$pf = Get-Content (Join-Path $root 'baseline\preflight.json') -Raw | ConvertFrom-Json
if (-not $pf.ready_for_p2 -and -not $Force) {
    throw "PREFLIGHT NOT READY (see baseline\preflight.json). Fix pagefile/reboot/VRAM holders, or re-run with -Force."
}
if ($Force) { Write-Warning "PREFLIGHT OVERRIDDEN with -Force: results are NOT a valid baseline." }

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
    '--stats'
)
# P2 logs are small (stdout/stderr/samples); 5 GB guard is sufficient here. Builds use 20 GB.
& (Join-Path $root 'tools_prep\run_baseline.ps1') `
    -EngineExe (Join-Path $root 'project-maya\build\maya.exe') `
    -EngineArgs $eargs `
    -PromptFile (Join-Path $root 'prompts\prompt_b.txt') `
    -Runs $Runs -ColdFirst:$ColdFirst -MinFreeGB 5 `
    -GitCommit 'f509cbac066915541aa2779a9df7030114a7dbdf'

Write-Host "Parse with: python tools_prep\parse_summary.py --batch baseline\<stamp>"
