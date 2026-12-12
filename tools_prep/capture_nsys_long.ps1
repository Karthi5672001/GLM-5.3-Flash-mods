<#
.SYNOPSIS
  nsys capture at long context under capped-RAM config (Phase 1 attribution).
  PROF=1 (direct launches, cleaner kernel attribution), capped envs:
  RAM_GB=54 HEADROOM=16 PROMOTE_MIN=6, prompt 128K tokens, 64 decode tokens.
#>
param([int]$MaxNew = 64)
$ErrorActionPreference = 'Continue'
$root = (Get-Location).Path
$nsys = Get-ChildItem 'C:\Program Files\NVIDIA Corporation\Nsight Systems*\target-windows-x64\nsys.exe' |
    Select-Object -First 1 -ExpandProperty FullName
if (-not $nsys) { throw "nsys not found" }
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$outDir = "K:\LM Studio\peasantsmith\glm-baseline\nsys-long\$stamp"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$env:MAYA_GLM_PROF = '1'
$env:MAYA_GLM_RAM_GB = '54'; $env:MAYA_GLM_RAM_HEADROOM_GB = '16'; $env:MAYA_GLM_PROMOTE_MIN = '6'
Remove-Item Env:MAYA_GLM_RAM_RESIDENT, Env:MAYA_GLM_RAM_BALANCED -ErrorAction SilentlyContinue
$eargs = @(
    '--glm-pack', 'K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF\pack',
    '--tokens-file', (Join-Path $root 'baseline\long_prompt_131072.txt'),
    '--max-new', "$MaxNew",
    '--max-context', '524288',
    '--expert-cache', 'auto', '--prefill', 'auto', '--kv-streaming', 'on',
    '--expert-profile', (Join-Path $root 'project-maya\data\expert-profile-glm.bin'),
    '--ablate', (Join-Path $root 'Maya-data\models\refusal-directions\GLM-5.3-Flash-refusal-direction.gguf'),
    '--ablate-default', 'off'
)
$exe = Join-Path $root 'project-maya\build\maya.exe'
Write-Host "capturing -> $outDir"
& $nsys profile --trace=cuda,nvtx --cuda-graph-trace=node `
    -o (Join-Path $outDir 'long_decode') --force-overwrite=true `
    -- $exe @eargs 2>&1 | Tee-Object -FilePath (Join-Path $outDir 'engine.log') | Out-String -Width 250
& $nsys stats --report cuda_gpu_kern_sum --report cuda_gpu_mem_time_sum --report cuda_gpu_mem_size_sum `
    (Join-Path $outDir 'long_decode.nsys-rep') 2>&1 |
    Tee-Object -FilePath (Join-Path $outDir 'stats.txt') | Out-String -Width 250
Write-Host "done: $outDir"
