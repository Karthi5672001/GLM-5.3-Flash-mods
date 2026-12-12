<#
.SYNOPSIS
  Baseline run driver: snapshot env, run engine N times with fixed args,
  sample GPU + memory every second, archive raw logs per run. Never overwrites.
  Kills only the process it launched. Warns (never closes) if GPU busy / RAM low.
.EXAMPLE
  powershell -File tools_prep\run_baseline.ps1 -EngineExe <maya-binary> `
      -EngineArgs @('--model','K:\...\00001-of-00003.gguf','--prompt-file','prompts\prompt_b.txt',...) `
      -PromptFile prompts\prompt_b.txt -Runs 4 -ColdFirst
.NOTES
  EngineArgs are finalized after repository_map (engine CLI unknown until then).
  Run folders: baseline\<yyyyMMdd-HHmmss>\runNN[_cold]\{engine_run.json,stdout.txt,stderr.txt,samples.csv}
#>
param(
    [Parameter(Mandatory = $true)][string]$EngineExe,
    [string[]]$EngineArgs = @(),
    [string]$PromptFile,
    [int]$Runs = 1,
    [switch]$ColdFirst,
    [string]$OutRoot = 'baseline',
    [double]$MinFreeGB = 20,
    [string]$GitCommit = 'unknown'
)
$ErrorActionPreference = 'Stop'
$root = (Get-Location).Path
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$outBase = if ([System.IO.Path]::IsPathRooted($OutRoot)) { $OutRoot } else { Join-Path $root $OutRoot }
$batchDir = Join-Path $outBase $stamp
New-Item -ItemType Directory -Force -Path $batchDir | Out-Null

# Disk guard
$drv = (Split-Path -Qualifier $batchDir).TrimEnd(':')
$freeGB = [math]::Round((Get-PSDrive $drv).Free / 1GB, 2)
Write-Host "output drive $drv free=${freeGB}GB (guard ${MinFreeGB}GB)"
if ($freeGB -lt $MinFreeGB) { throw "DISK GUARD: only ${freeGB}GB free on $drv, aborting" }

# Env snapshot for this batch
& (Join-Path $root 'tools_prep\env_snapshot.ps1') -OutFile (Join-Path $batchDir 'environment.json') | Out-Null

# Warnings only: busy GPU / low RAM (user closes apps manually)
try {
    $g = & nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader 2>$null
    Write-Host "GPU before runs: $g"
} catch { Write-Warning 'nvidia-smi not queryable' }
$os0 = Get-CimInstance Win32_OperatingSystem
$freeRAM = [math]::Round($os0.FreePhysicalMemory / 1MB, 1)
Write-Host "free RAM before runs: ${freeRAM}GB"
if ($freeRAM -lt 20) { Write-Warning "free RAM low (${freeRAM}GB); close apps or accept paging risk" }

$promptHash = if ($PromptFile) { (Get-FileHash $PromptFile -Algorithm SHA256).Hash.ToLower() } else { $null }
$smi = (Get-Command nvidia-smi -ErrorAction SilentlyContinue).Source
if (-not $smi) { $smi = 'C:\Windows\System32\nvidia-smi.exe' }

for ($i = 1; $i -le $Runs; $i++) {
    $tag = if ($ColdFirst -and $i -eq 1) { 'run01_cold' } else { 'run{0:D2}' -f $i }
    $runDir = Join-Path $batchDir $tag
    New-Item -ItemType Directory -Force -Path $runDir | Out-Null
    $meta = [ordered]@{
        run_id = $tag; git_commit = $GitCommit; engine_exe = $EngineExe; engine_args = $EngineArgs
        prompt_file = $PromptFile; prompt_sha256 = $promptHash
        started = (Get-Date -Format o); cold = [bool]($ColdFirst -and $i -eq 1)
    }
    Write-Host "=== $tag : $EngineExe $($EngineArgs -join ' ')"
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $argLine = ($EngineArgs | ForEach-Object { if ($_ -match '[\s"]') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ } }) -join ' '
    $proc = Start-Process -FilePath $EngineExe -ArgumentList $argLine -NoNewWindow -PassThru `
        -RedirectStandardOutput (Join-Path $runDir 'stdout.txt') `
        -RedirectStandardError (Join-Path $runDir 'stderr.txt')
    $samples = Join-Path $runDir 'samples.csv'
    'elapsed_s,gpu_util_pct,vram_used_mib,gpu_power_w,gpu_temp_c,sm_clock_mhz,free_phys_gb,commit_free_gb' |
        Set-Content $samples -Encoding UTF8
    while (-not $proc.HasExited) {
        $line = $null
        try { $line = (& $smi --query-gpu=utilization.gpu,memory.used,power.draw,temperature.gpu,clocks.sm --format=csv,noheader,nounits 2>$null | Select-Object -First 1).Trim() } catch { }
        $osN = Get-CimInstance Win32_OperatingSystem
        $vals = if ($line) { ($line -split ',\s*') -join ',' } else { ',,,,,' }
        '{0:F1},{1},{2:F2},{3:F2}' -f $sw.Elapsed.TotalSeconds, $vals,
            ($osN.FreePhysicalMemory / 1MB), ($osN.FreeVirtualMemory / 1MB) | Add-Content $samples -Encoding UTF8
        Start-Sleep -Seconds 1
        $proc.Refresh()
    }
    $proc.WaitForExit()
    $sw.Stop()
    try { $proc.Refresh(); $meta.exit_code = $proc.ExitCode } catch { $meta.exit_code = $null }
    $meta.wall_s = [math]::Round($sw.Elapsed.TotalSeconds, 2)
    $meta.ended = (Get-Date -Format o)
    $meta | ConvertTo-Json -Depth 4 | Set-Content (Join-Path $runDir 'engine_run.json') -Encoding UTF8
    Write-Host "    exit=$($proc.ExitCode) wall=$($meta.wall_s)s -> $runDir"
}
Write-Host "batch complete: $batchDir"
