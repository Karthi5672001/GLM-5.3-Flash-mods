<#
.SYNOPSIS
  Day-to-day launch (long-context-safe preset): capped RAM tier guarantees >=12 GB free RAM
  for desktop/background work at 256K-512K contexts. Usage:
    powershell -File final-config\launch-safe.ps1   (Ctrl+C stops)
  For contexts >32768 set a larger --max-context in maya-final-config.json first (copy is 32768 stock).
#>
$root = Split-Path $PSScriptRoot -Parent
Remove-Item Env:MAYA_GLM_RAM_RESIDENT, Env:MAYA_GLM_RAM_BALANCED -ErrorAction SilentlyContinue
$env:MAYA_GLM_RAM_GB = '54'   # cap54: 256K floor ~19-20 GB free; cap58 measured 12.3 GB (too thin for 512K)
$env:MAYA_GLM_RAM_HEADROOM_GB = '16'
$env:MAYA_GLM_PROMOTE_MIN = '6'
& (Join-Path $root 'project-maya\.venv\Scripts\python.exe') `
    (Join-Path $root 'project-maya\maya.py') --config (Join-Path $PSScriptRoot 'maya-final-config.json')
