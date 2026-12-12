<#
.SYNOPSIS
  Recapture ffn_norm seams only (for Maya-predictor accuracy simulation).
  Same prompts/tokens as M2 captures; exp binary (append patch); ONLY=ffn_norm.
  Output: baseline\ffnn_captures\<tag>\cb\ffn_norm-<L>.f32 + routing.bin
#>
$ErrorActionPreference = 'Continue'
$root = (Get-Location).Path
$expExe = 'K:\LM Studio\peasantsmith\glm-test-build\build-exp\Release\maya.exe'
$env:GLM_CB_APPEND = '1'
$env:GLM_CB_ONLY = 'ffn_norm'
Remove-Item Env:MAYA_GLM_PROF -ErrorAction SilentlyContinue

$capRoot = 'K:\LM Studio\peasantsmith\glm-captures'
foreach ($cap in (Get-ChildItem $capRoot -Directory | Sort-Object Name)) {
    $tag = ($cap.Name -split '-2026')[0]
    $outDir = Join-Path $root "baseline\ffnn_captures\$tag"
    $cbDir = Join-Path $outDir 'cb'
    New-Item -ItemType Directory -Force -Path $cbDir | Out-Null
    $env:GLM_CB_DIR = $cbDir
    $routePath = Join-Path $outDir 'routing.bin'
    $eargs = @(
        '--glm-pack', 'K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF\pack',
        '--tokens-file', (Join-Path $cap.FullName 'prompt_tokens.txt'),
        '--max-new', '256', '--max-context', '32768',
        '--expert-cache', 'auto', '--prefill', 'auto', '--kv-streaming', 'on',
        '--expert-profile', (Join-Path $root 'project-maya\data\expert-profile-glm.bin'),
        '--ablate', (Join-Path $root 'Maya-data\models\refusal-directions\GLM-5.3-Flash-refusal-direction.gguf'),
        '--ablate-default', 'off',
        '--dump-routing', $routePath
    )
    Write-Output "=== ffn capture $tag ==="
    & (Join-Path $root 'tools_prep\run_baseline.ps1') -EngineExe $expExe -EngineArgs $eargs `
        -PromptFile "prompts_corpus\$tag.txt" -Runs 1 -MinFreeGB 5 `
        -OutRoot 'K:\LM Studio\peasantsmith\glm-baseline' -GitCommit 'f509cbac066915541aa2779a9df7030114a7dbdf' 2>&1 | Select-Object -Last 2 | Out-String -Width 200
    $f3 = Get-Item (Join-Path $cbDir 'ffn_norm-3.f32') -ErrorAction SilentlyContinue
    if ($f3) { Write-Output "  ffn_norm-3 rows=$([math]::Round($f3.Length/16384))" }
}
Remove-Item Env:GLM_CB_DIR, Env:GLM_CB_APPEND, Env:GLM_CB_ONLY -ErrorAction SilentlyContinue
Write-Output "ffn captures done -> baseline\ffnn_captures"
