<#
.SYNOPSIS
  Day-to-day launch (full-speed preset): combo envs + custom profile config.
  Usage: powershell -File final-config\launch-full.ps1   (Ctrl+C stops)
  Stock fallback: project-maya\START-MAYA.bat (installed config, shipped profile, no envs).
#>
$root = Split-Path $PSScriptRoot -Parent
$env:MAYA_GLM_RAM_RESIDENT = '1'
$env:MAYA_GLM_RAM_BALANCED = '1'
$env:MAYA_GLM_PROMOTE_MIN = '6'
Remove-Item Env:MAYA_GLM_RAM_GB, Env:MAYA_GLM_RAM_HEADROOM_GB -ErrorAction SilentlyContinue
& (Join-Path $root 'project-maya\.venv\Scripts\python.exe') `
    (Join-Path $root 'project-maya\maya.py') --config (Join-Path $PSScriptRoot 'maya-final-config.json')
