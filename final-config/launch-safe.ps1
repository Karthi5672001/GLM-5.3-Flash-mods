<#
.SYNOPSIS
  Day-to-day launch (long-context-safe preset): capped RAM tier guarantees >=12 GB free RAM
  for desktop/background work at 256K-512K contexts. Usage:
    powershell -File final-config\launch-safe.ps1              (max-context 524288)
    powershell -File final-config\launch-safe.ps1 -MaxContext 262144
  The banked maya-final-config.json is left untouched: a derived copy with the requested
  context cap is written to the temp dir and passed to Maya.
#>
param([int]$MaxContext = 524288)
$root = Split-Path $PSScriptRoot -Parent
Remove-Item Env:MAYA_GLM_RAM_RESIDENT, Env:MAYA_GLM_RAM_BALANCED -ErrorAction SilentlyContinue
$env:MAYA_GLM_RAM_GB = '54'   # cap54: 256K floor ~19-20 GB free; cap58 measured 12.3 GB (too thin for 512K)
$env:MAYA_GLM_RAM_HEADROOM_GB = '16'
$env:MAYA_GLM_PROMOTE_MIN = '6'

$cfg = Get-Content (Join-Path $PSScriptRoot 'maya-final-config.json') -Raw | ConvertFrom-Json
$argsList = @($cfg.args)
$mcIdx = [array]::IndexOf($argsList, '--max-context')
if ($mcIdx -ge 0) { $argsList[$mcIdx + 1] = "$MaxContext" } else { $argsList += @('--max-context', "$MaxContext") }
$cfg.args = $argsList
$safeCfg = Join-Path ([System.IO.Path]::GetTempPath()) 'maya-safe-config.json'
$cfg | ConvertTo-Json -Depth 6 | Set-Content $safeCfg -Encoding UTF8
Write-Host "safe preset: RAM_GB=54 HEADROOM=16 PROMOTE_MIN=6 max-context=$MaxContext (config: $safeCfg)"

& (Join-Path $root 'project-maya\.venv\Scripts\python.exe') `
    (Join-Path $root 'project-maya\maya.py') --config $safeCfg
