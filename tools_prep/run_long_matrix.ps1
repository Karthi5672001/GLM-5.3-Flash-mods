<#
.SYNOPSIS
  Long-context baseline matrix: prompt sizes 8K/32K/128K x {stock, combo envs},
  graphs mode (no PROF), 256 decode tokens each. Combo = RAM_RESIDENT+BALANCED+PROMOTE_MIN=6.
  Results parsed at end (parse_summary + ab_compare over all batches).
#>
$ErrorActionPreference = 'Continue'
$root = (Get-Location).Path
Remove-Item Env:MAYA_GLM_PROF, Env:GLM_CB_DIR -ErrorAction SilentlyContinue
$sizes = @(8192, 32768, 131072)
$batches = @()
foreach ($sz in $sizes) {
    foreach ($combo in @($false, $true)) {
        if ($combo) {
            $env:MAYA_GLM_RAM_RESIDENT = '1'; $env:MAYA_GLM_RAM_BALANCED = '1'; $env:MAYA_GLM_PROMOTE_MIN = '6'
        } else {
            Remove-Item Env:MAYA_GLM_RAM_RESIDENT, Env:MAYA_GLM_RAM_BALANCED, Env:MAYA_GLM_PROMOTE_MIN -ErrorAction SilentlyContinue
        }
        Write-Output "=== size=$sz combo=$combo ==="
        $ctx = $sz + 2048
        $eargs = @(
            '--glm-pack', 'K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF\pack',
            '--tokens-file', (Join-Path $root "baseline\long_prompt_$sz.txt"),
            '--max-new', '256',
            '--max-context', "$ctx",
            '--expert-cache', 'auto',
            '--prefill', 'auto',
            '--kv-streaming', 'on',
            '--expert-profile', (Join-Path $root 'project-maya\data\expert-profile-glm.bin'),
            '--ablate', (Join-Path $root 'Maya-data\models\refusal-directions\GLM-5.3-Flash-refusal-direction.gguf'),
            '--ablate-default', 'off',
            '--stats'
        )
        $before = Get-ChildItem 'K:\LM Studio\peasantsmith\glm-baseline' -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
        & (Join-Path $root 'tools_prep\run_baseline.ps1') -EngineExe (Join-Path $root 'project-maya\build\maya.exe') `
            -EngineArgs $eargs -PromptFile "baseline\long_prompt_$sz.txt" -Runs 1 -MinFreeGB 5 `
            -OutRoot 'K:\LM Studio\peasantsmith\glm-baseline' -GitCommit 'f509cbac066915541aa2779a9df7030114a7dbdf' 2>&1 | Select-Object -Last 2 | Out-String -Width 200
        $after = Get-ChildItem 'K:\LM Studio\peasantsmith\glm-baseline' -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
        $new = $after | Where-Object { $_ -notin $before } | Select-Object -First 1
        if ($new) { $batches += $new; Write-Output "batch=$new size=$sz combo=$combo" }
    }
}
Remove-Item Env:MAYA_GLM_RAM_RESIDENT, Env:MAYA_GLM_RAM_BALANCED, Env:MAYA_GLM_PROMOTE_MIN -ErrorAction SilentlyContinue
& (Join-Path $root 'project-maya\.venv\Scripts\python.exe') (Join-Path $root 'tools_prep\parse_summary.py') --batch $batches
& (Join-Path $root 'project-maya\.venv\Scripts\python.exe') (Join-Path $root 'tools_prep\ab_compare.py') $batches
