<#
.SYNOPSIS
  Nsight Systems capture for one decode run (>=64 tokens), graph-node trace ON.
  Mandatory --cuda-graph-trace=node: without it, graph-captured kernels are invisible
  and kernel times are wildly wrong (Strata s27 errata).
.EXAMPLE
  powershell -File tools_prep\capture_nsys.ps1 -MaxNew 64   # after preflight passes
#>
param([int]$MaxNew = 64)
# Continue, not Stop: nsys writes harmless WARNINGs to stderr (e.g. context-switch trace
# needs admin) and PS treats native stderr as errors under Stop, aborting the capture.
$ErrorActionPreference = 'Continue'
$root = (Get-Location).Path
$pf = Get-Content (Join-Path $root 'baseline\preflight.json') -Raw -ErrorAction SilentlyContinue | ConvertFrom-Json
if ($pf -and -not $pf.ready_for_p2) { throw "Preflight not ready (see baseline\preflight.json); fix gates first." }

$nsys = Get-ChildItem 'C:\Program Files\NVIDIA Corporation\Nsight Systems*\target-windows-x64\nsys.exe' |
    Select-Object -First 1 -ExpandProperty FullName
if (-not $nsys) { throw "nsys.exe not found under Nsight Systems install dir" }

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$outDir = "K:\LM Studio\peasantsmith\glm-baseline\nsys\$stamp"  # C: disk-tight; nsys-rep can be 100s of MB
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$env:MAYA_GLM_PROF = '1'

$eargs = @(
    '--glm-pack', 'K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF\pack',
    '--tokens-file', (Join-Path $root 'baseline\tokens_prompt_b.txt'),
    '--max-new', "$MaxNew",
    '--max-context', '32768',
    '--expert-cache', 'auto', '--prefill', 'auto', '--kv-streaming', 'on',
    '--expert-profile', (Join-Path $root 'project-maya\data\expert-profile-glm.bin'),
    '--ablate', (Join-Path $root 'Maya-data\models\refusal-directions\GLM-5.3-Flash-refusal-direction.gguf'),
    '--ablate-default', 'off'
)
$exe = Join-Path $root 'project-maya\build\maya.exe'
Write-Host "capturing -> $outDir (nsys: $nsys)"
& $nsys profile --trace=cuda,nvtx --cuda-graph-trace=node `
    -o (Join-Path $outDir 'p2_decode') --force-overwrite=true `
    -- $exe @eargs 2>&1 | Tee-Object -FilePath (Join-Path $outDir 'engine.log') | Out-String -Width 250

& $nsys stats --report cuda_gpu_kern_sum --report cuda_gpu_mem_time_sum --report cuda_gpu_mem_size_sum `
    (Join-Path $outDir 'p2_decode.nsys-rep') 2>&1 |
    Tee-Object -FilePath (Join-Path $outDir 'stats.txt') | Out-String -Width 250
Write-Host "done: $outDir"
