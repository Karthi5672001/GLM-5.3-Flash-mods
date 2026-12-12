<#
.SYNOPSIS
  R1 serve-mode drafting A/B: Maya dashboard server, drafting ON vs OFF
  (MAYA_GLM_NO_MTP=1), 1 warmup + 3 timed greedy chat requests (bench topics) per arm.
  Per-arm isolated config copies (separate engine log). Server stopped by launched PID only.
.EXAMPLE
  powershell -File tools_prep\run_serve_ab.ps1
#>
$ErrorActionPreference = 'Continue'
$root = (Get-Location).Path
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$topics = @(
    'Write a Python function that parses a CSV file into a list of dictionaries, with type hints and a docstring.',
    'Explain how photosynthesis works, step by step, for a high-school student.',
    'Write a complete HTML page with a canvas that draws a bouncing ball animation in JavaScript.'
)
$baseCfg = Get-Content (Join-Path $root 'project-maya\maya-maya-s-v2-iq2_xxs.json') -Raw | ConvertFrom-Json
if (Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue) {
    throw "port 8080 already in use -- stop the existing Maya server first"
}

function Invoke-Arm([string]$Name, [bool]$NoMtp) {
    $armDir = Join-Path $root "baseline\serve_ab\$stamp-$Name"
    New-Item -ItemType Directory -Force -Path $armDir | Out-Null
    $cfgCopy = $baseCfg | ConvertTo-Json -Depth 6 | ConvertFrom-Json
    $cfgCopy.log = (Join-Path $armDir 'engine.log')
    $cfgPath = Join-Path $armDir 'config.json'
    $cfgCopy | ConvertTo-Json -Depth 6 | Set-Content $cfgPath -Encoding UTF8

    # CUDA 1-GPU drafting needs MAYA_GLM_MTP_DECODE=1 explicitly (glm_mtp.cu mtp_decode_wanted);
    # without it neither arm loads the MTP block (bench also shows mtp=0).
    if ($NoMtp) {
        $env:MAYA_GLM_NO_MTP = '1'; Remove-Item Env:MAYA_GLM_MTP_DECODE -ErrorAction SilentlyContinue
    } else {
        Remove-Item Env:MAYA_GLM_NO_MTP -ErrorAction SilentlyContinue; $env:MAYA_GLM_MTP_DECODE = '1'
    }
    Remove-Item Env:MAYA_GLM_PROF, Env:GLM_CB_DIR -ErrorAction SilentlyContinue

    $py = Join-Path $root 'project-maya\.venv\Scripts\python.exe'
    $mayaPy = Join-Path $root 'project-maya\maya.py'
    Write-Host "=== arm $Name (no_mtp=$NoMtp) starting server..."
    $proc = Start-Process -FilePath $py -ArgumentList @($mayaPy, '--config', $cfgPath) -NoNewWindow -PassThru `
        -RedirectStandardOutput (Join-Path $armDir 'server_stdout.log') `
        -RedirectStandardError (Join-Path $armDir 'server_stderr.log')
    try {
        $healthy = $false
        for ($i = 0; $i -lt 90; $i++) {
            try { $null = Invoke-RestMethod 'http://127.0.0.1:8080/health' -TimeoutSec 3; $healthy = $true; break }
            catch { Start-Sleep -Seconds 2 }
        }
        if (-not $healthy) { throw "server did not become healthy in 180 s (see $armDir\server_stderr.log)" }
        Write-Host "    healthy. running requests..."

        $results = @()
        $plan = @(@{ topic = $topics[0]; max = 32; warmup = $true }) + @($topics | ForEach-Object { @{ topic = $_; max = 256; warmup = $false } })
        foreach ($p in $plan) {
            $body = @{
                model = 'glm-5.3-flash'
                messages = @(@{ role = 'user'; content = $p.topic })
                max_tokens = $p.max
                temperature = 0
                reasoning_effort = 'low'
            } | ConvertTo-Json -Depth 5
            $sw = [System.Diagnostics.Stopwatch]::StartNew()
            try {
                $resp = Invoke-RestMethod 'http://127.0.0.1:8080/v1/chat/completions' -Method Post `
                    -ContentType 'application/json' -Body $body -TimeoutSec 600
                $sw.Stop()
                $comp = if ($resp.usage) { [int]$resp.usage.completion_tokens } else { $null }
                $results += @{ topic = $p.topic.Substring(0, [Math]::Min(40, $p.topic.Length)); warmup = $p.warmup;
                               wall_s = [math]::Round($sw.Elapsed.TotalSeconds, 2); completion_tokens = $comp;
                               finish = $resp.choices[0].finish_reason }
                Write-Host ("    {0} wall={1}s comp={2}" -f $(if ($p.warmup) { 'warmup' } else { 'timed ' }), [math]::Round($sw.Elapsed.TotalSeconds,1), $comp)
            } catch {
                $sw.Stop()
                $results += @{ topic = $p.topic.Substring(0, 40); warmup = $p.warmup; wall_s = [math]::Round($sw.Elapsed.TotalSeconds, 2);
                               completion_tokens = $null; error = $_.Exception.Message }
                Write-Host "    REQUEST FAILED: $($_.Exception.Message)"
            }
        }
        $results | ConvertTo-Json -Depth 4 | Set-Content (Join-Path $armDir 'requests.json') -Encoding UTF8
        Start-Sleep -Seconds 2
        return $armDir
    } finally {
        if ($proc -and -not $proc.HasExited) {
            Write-Host "    stopping server pid=$($proc.Id)"
            Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
        }
        Remove-Item Env:MAYA_GLM_NO_MTP, Env:MAYA_GLM_MTP_DECODE -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 3
    }
}

$onDir = Invoke-Arm 'draft_on' $false
$offDir = Invoke-Arm 'draft_off' $true
& (Join-Path $root 'project-maya\.venv\Scripts\python.exe') (Join-Path $root 'tools_prep\parse_serve_log.py') $onDir $offDir
Write-Host "arms: $onDir ; $offDir"
