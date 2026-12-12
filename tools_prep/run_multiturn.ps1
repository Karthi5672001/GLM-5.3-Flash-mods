<#
.SYNOPSIS
  Multi-turn prompt-cache measurement (long-context track): serve mode, combo envs.
  Turn1: 32K-token document + question (cold prefill). Turn2/3: append-only follow-ups
  (full history resent; server prompt cache should reuse the prefix).
  Records client wall per turn + completion tokens; engine glm-stat lines in engine.log.
.EXAMPLE
  powershell -File tools_prep\run_multiturn.ps1
#>
$ErrorActionPreference = 'Continue'
$root = (Get-Location).Path
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$mtDir = Join-Path $root "baseline\multiturn\$stamp"
New-Item -ItemType Directory -Force -Path $mtDir | Out-Null

$env:MAYA_GLM_RAM_RESIDENT = '1'; $env:MAYA_GLM_RAM_BALANCED = '1'; $env:MAYA_GLM_PROMOTE_MIN = '6'
Remove-Item Env:MAYA_GLM_PROF, Env:GLM_CB_DIR -ErrorAction SilentlyContinue
if (Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue) {
    throw "port 8080 busy -- stop existing server first"
}

$baseCfg = Get-Content (Join-Path $root 'project-maya\maya-maya-s-v2-iq2_xxs.json') -Raw | ConvertFrom-Json
$cfgCopy = $baseCfg | ConvertTo-Json -Depth 6 | ConvertFrom-Json
$cfgCopy.log = (Join-Path $mtDir 'engine.log')
# Raise context cap in the copy (stock config caps at 32768 -> 400 on a 32768-token prompt)
$argsList = @($cfgCopy.args)
$mcIdx = [array]::IndexOf($argsList, '--max-context')
if ($mcIdx -ge 0) { $argsList[$mcIdx + 1] = '262144' }
$epIdx = [array]::IndexOf($argsList, '--expert-profile')
if ($epIdx -ge 0) { $argsList[$epIdx + 1] = (Join-Path $root 'baseline\custom-profile.bin') }
$cfgCopy.args = $argsList
$cfgPath = Join-Path $mtDir 'config.json'
$cfgCopy | ConvertTo-Json -Depth 6 | Set-Content $cfgPath -Encoding UTF8

$longText = Get-Content (Join-Path $root 'baseline\long_prompt_32768_text.txt') -Raw -Encoding UTF8
$q1 = $longText + "`n`nBased on the documentation above, answer concisely: how does Maya size its expert pool on Windows?"
$q2 = 'Follow-up: what pagefile size do you recommend for a 32 GB GPU? Answer in one or two sentences.'
$q3 = 'Another follow-up: name the two env knobs that most affect decode speed on this setup, and why.'

$py = Join-Path $root 'project-maya\.venv\Scripts\python.exe'
$proc = Start-Process -FilePath $py -ArgumentList @((Join-Path $root 'project-maya\maya.py'), '--config', $cfgPath) -NoNewWindow -PassThru `
    -RedirectStandardOutput (Join-Path $mtDir 'server_stdout.log') `
    -RedirectStandardError (Join-Path $mtDir 'server_stderr.log')
$results = @()
try {
    $healthy = $false
    for ($i = 0; $i -lt 90; $i++) {
        try { $null = Invoke-RestMethod 'http://127.0.0.1:8080/health' -TimeoutSec 3; $healthy = $true; break }
        catch { Start-Sleep -Seconds 2 }
    }
    if (-not $healthy) { throw "server not healthy in 180 s (see $mtDir\server_stderr.log)" }
    Write-Host "healthy. running turns..."

    $history = @()
    $turns = @(
        @{ name = 'turn1_cold32k'; user = $q1 },
        @{ name = 'turn2_append';  user = $q2 },
        @{ name = 'turn3_append';  user = $q3 }
    )
    foreach ($t in $turns) {
        $history += @{ role = 'user'; content = $t.user }
        $body = @{ model = 'glm-5.3-flash'; messages = $history; max_tokens = 256; temperature = 0; reasoning_effort = 'low' } | ConvertTo-Json -Depth 6
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        try {
            $bodyBytes = [System.Text.Encoding]::UTF8.GetBytes($body)
            $resp = Invoke-RestMethod 'http://127.0.0.1:8080/v1/chat/completions' -Method Post `
                -ContentType 'application/json; charset=utf-8' -Body $bodyBytes -TimeoutSec 900
            $sw.Stop()
            $content = $resp.choices[0].message.content
            $comp = if ($resp.usage) { [int]$resp.usage.completion_tokens } else { $null }
            $promptTok = if ($resp.usage) { [int]$resp.usage.prompt_tokens } else { $null }
            $results += @{ turn = $t.name; wall_s = [math]::Round($sw.Elapsed.TotalSeconds, 2);
                           completion_tokens = $comp; prompt_tokens = $promptTok;
                           finish = $resp.choices[0].finish_reason }
            Write-Host ("{0}: wall={1}s prompt_tok={2} comp={3} finish={4}" -f $t.name, [math]::Round($sw.Elapsed.TotalSeconds,1), $promptTok, $comp, $resp.choices[0].finish_reason)
            $history += @{ role = 'assistant'; content = $content }
        } catch {
            $sw.Stop()
            $detail = if ($_.ErrorDetails -and $_.ErrorDetails.Message) { $_.ErrorDetails.Message } else { $_.Exception.Message }
            $results += @{ turn = $t.name; wall_s = [math]::Round($sw.Elapsed.TotalSeconds, 2); error = $detail }
            Write-Host "$($t.name) FAILED: $detail"
        }
    }
    $results | ConvertTo-Json -Depth 4 | Set-Content (Join-Path $mtDir 'requests.json') -Encoding UTF8
} finally {
    if ($proc -and -not $proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }
    Remove-Item Env:MAYA_GLM_RAM_RESIDENT, Env:MAYA_GLM_RAM_BALANCED, Env:MAYA_GLM_PROMOTE_MIN -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 3
}
Write-Host "--- engine glm stat lines ---"
Select-String -Path (Join-Path $mtDir 'engine.log') -Pattern 'glm stat:' | ForEach-Object { $_.Line.Trim() }
Write-Host "dir: $mtDir"
