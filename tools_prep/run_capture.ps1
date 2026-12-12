<#
.SYNOPSIS
  M2 capture (experiment build only): one prompt -> decode positions with
  GLM_CB seam dumps (attn_norm + ffn_norm, append mode) + --dump-routing labels.
  Requires the M1-patched experiment maya.exe (build-exp). Reference build untouched.
.EXAMPLE
  powershell -File tools_prep\run_capture.ps1 -PromptTxt prompts_corpus\q1.txt -MaxNew 256 -Tag q1
.NOTES
  Sizes: attn+ffn seams = 45 layers x 2 x 16 KB per position ≈ 1.47 MB/token.
  256 generated ≈ 380 MB per prompt. Watch K: free space (captures go to K:).
  Dumps synchronise per seam (slow capture run — offline data generation only).
#>
param(
    [Parameter(Mandatory = $true)][string]$PromptTxt,
    [int]$MaxNew = 256,
    [Parameter(Mandatory = $true)][string]$Tag
)
$ErrorActionPreference = 'Stop'
$root = (Get-Location).Path
$expExe = 'K:\LM Studio\peasantsmith\glm-test-build\build-exp\Release\maya.exe'
if (-not (Test-Path $expExe)) { throw "experiment maya.exe not found: $expExe (build M1 first)" }

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$capDir = "K:\LM Studio\peasantsmith\glm-captures\$Tag-$stamp"
$cbDir = Join-Path $capDir 'cb'
New-Item -ItemType Directory -Force -Path $cbDir | Out-Null
$tokensFile = Join-Path $capDir 'prompt_tokens.txt'
& (Join-Path $root 'project-maya\.venv\Scripts\python.exe') (Join-Path $root 'tools_prep\tokenize_prompt.py') `
    --in $PromptTxt --out $tokensFile
if ($LASTEXITCODE -ne 0) { throw "tokenize failed" }

$env:GLM_CB_DIR = $cbDir
$env:GLM_CB_APPEND = '1'
$env:GLM_CB_ONLY = 'attn_norm,ffn_norm'
$routePath = Join-Path $capDir 'routing.bin'

$eargs = @(
    '--glm-pack', 'K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF\pack',
    '--tokens-file', $tokensFile,
    '--max-new', "$MaxNew",
    '--max-context', '32768',
    '--expert-cache', 'auto',
    '--prefill', 'auto',
    '--kv-streaming', 'on',
    '--expert-profile', (Join-Path $root 'project-maya\data\expert-profile-glm.bin'),
    '--ablate', (Join-Path $root 'Maya-data\models\refusal-directions\GLM-5.3-Flash-refusal-direction.gguf'),
    '--ablate-default', 'off',
    '--dump-routing', $routePath
)
& (Join-Path $root 'tools_prep\run_baseline.ps1') `
    -EngineExe $expExe `
    -EngineArgs $eargs `
    -PromptFile $PromptTxt `
    -Runs 1 -MinFreeGB 5 `
    -OutRoot 'K:\LM Studio\peasantsmith\glm-baseline' `
    -GitCommit 'f509cbac066915541aa2779a9df7030114a7dbdf'
Remove-Item Env:GLM_CB_DIR, Env:GLM_CB_APPEND, Env:GLM_CB_ONLY -ErrorAction SilentlyContinue
Write-Host "capture: $capDir"
Get-ChildItem $cbDir -File | Measure-Object Length -Sum | ForEach-Object {
    Write-Host ("seam files: {0} total {1:N1} MiB" -f $_.Count, ($_.Sum / 1MB)) }
