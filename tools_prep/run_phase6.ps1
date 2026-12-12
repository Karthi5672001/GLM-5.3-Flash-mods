<#
.SYNOPSIS
  Phase 6 final verification (generate mode, graphs): final candidate config =
  combo envs + custom profile. Arms:
    A locked_full x2 (ctx 32768, resident+balanced+promote6)
    C 128k_full    (ctx 133120, resident+balanced+promote6)
    D 128k_safe    (ctx 524288, RAM_GB=54 HEADROOM=16 PROMOTE6, no resident)
    E 128k_safe_pf8k (D + --prefill 8192)
    F 256k_safe    (ctx 524288, safe envs, prompt 262144)
  Prints per-batch min free RAM from harness samples at the end.
#>
$ErrorActionPreference = 'Continue'
$root = (Get-Location).Path
Remove-Item Env:MAYA_GLM_PROF, Env:GLM_CB_DIR, Env:MAYA_GLM_FETCH_OVERLAP, Env:MAYA_GLM_FETCH_SPLIT -ErrorAction SilentlyContinue
& (Join-Path $root 'tools_prep\preflight.ps1') | Out-Null
$pfReady = (Get-Content (Join-Path $root 'baseline\preflight.json') -Raw | ConvertFrom-Json).ready_for_p2
Write-Host "preflight ready_for_p2=$pfReady"

$pack = 'K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF\pack'
$prof = (Resolve-Path (Join-Path $root 'baseline\custom-profile.bin')).Path
$abl = (Resolve-Path (Join-Path $root 'Maya-data\models\refusal-directions\GLM-5.3-Flash-refusal-direction.gguf')).Path
$exe = Join-Path $root 'project-maya\build\maya.exe'

function Run-Arm([string]$Name, [string]$Tokens, [string]$Ctx, [string]$MaxNew, [string]$Prefill, [int]$Runs) {
    $eargs = @('--glm-pack', $pack, '--tokens-file', $Tokens, '--max-new', $MaxNew,
        '--max-context', $Ctx, '--expert-cache', 'auto', '--prefill', $Prefill, '--kv-streaming', 'on',
        '--expert-profile', $prof, '--ablate', $abl, '--ablate-default', 'off', '--stats')
    $before = Get-ChildItem 'K:\LM Studio\peasantsmith\glm-baseline' -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
    & (Join-Path $root 'tools_prep\run_baseline.ps1') -EngineExe $exe -EngineArgs $eargs `
        -PromptFile $Tokens -Runs $Runs -MinFreeGB 5 `
        -OutRoot 'K:\LM Studio\peasantsmith\glm-baseline' -GitCommit 'f509cbac066915541aa2779a9df7030114a7dbdf' 2>&1 | Select-Object -Last 1 | Out-String -Width 200
    $after = Get-ChildItem 'K:\LM Studio\peasantsmith\glm-baseline' -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
    $new = $after | Where-Object { $_ -notin $before } | Select-Object -First 1
    Write-Output "arm=$Name batch=$new"
    return $new
}

$batches = @()
# Full preset: resident+balanced, no RAM cap
$env:MAYA_GLM_RAM_RESIDENT = '1'; $env:MAYA_GLM_RAM_BALANCED = '1'; $env:MAYA_GLM_PROMOTE_MIN = '6'
Remove-Item Env:MAYA_GLM_RAM_GB, Env:MAYA_GLM_RAM_HEADROOM_GB -ErrorAction SilentlyContinue
$batches += Run-Arm 'A_locked_full' (Join-Path $root 'baseline\tokens_prompt_b.txt') '32768' '512' 'auto' 2
$batches += Run-Arm 'C_128k_full' (Join-Path $root 'baseline\long_prompt_131072.txt') '133120' '256' 'auto' 1
# Safe preset: capped tier + headroom, no resident mode
Remove-Item Env:MAYA_GLM_RAM_RESIDENT, Env:MAYA_GLM_RAM_BALANCED -ErrorAction SilentlyContinue
$env:MAYA_GLM_RAM_GB = '54'; $env:MAYA_GLM_RAM_HEADROOM_GB = '16'
$batches += Run-Arm 'D_128k_safe' (Join-Path $root 'baseline\long_prompt_131072.txt') '524288' '256' 'auto' 1
$batches += Run-Arm 'E_128k_safe_pf8k' (Join-Path $root 'baseline\long_prompt_131072.txt') '524288' '256' '8192' 1
$batches += Run-Arm 'F_256k_safe' (Join-Path $root 'baseline\long_prompt_262144.txt') '524288' '256' 'auto' 1

& (Join-Path $root 'project-maya\.venv\Scripts\python.exe') (Join-Path $root 'tools_prep\parse_summary.py') --batch $batches
& (Join-Path $root 'project-maya\.venv\Scripts\python.exe') (Join-Path $root 'tools_prep\ab_compare.py') $batches
foreach ($b in $batches) {
    $s = Import-Csv (Join-Path $b 'run01\samples.csv') -ErrorAction SilentlyContinue
    if ($s) { $minFree = ($s | Measure-Object -Property free_phys_gb -Minimum).Minimum; Write-Output "minFreeRAM $b = $([math]::Round($minFree,1)) GB" }
}
Write-Output "order: A_locked_full C_128k_full D_128k_safe E_128k_safe_pf8k F_256k_safe"
