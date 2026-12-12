<#
.SYNOPSIS
  Phase 2 config sweeps at capped 128K (PROF=1 direct, baseline: PROMOTE6/kv-default/prefill-auto
  = 18.55 tok/s, fetch 34.25 ms/tok, batch 20261212-174217). One variable per arm, 1 run each.
#>
$ErrorActionPreference = 'Continue'
$root = (Get-Location).Path
$env:MAYA_GLM_PROF = '1'
$env:MAYA_GLM_RAM_GB = '54'; $env:MAYA_GLM_RAM_HEADROOM_GB = '16'
Remove-Item Env:MAYA_GLM_RAM_RESIDENT, Env:MAYA_GLM_RAM_BALANCED -ErrorAction SilentlyContinue

$tok = (Resolve-Path (Join-Path $root 'baseline\long_prompt_131072.txt')).Path
$prof = (Resolve-Path (Join-Path $root 'project-maya\data\expert-profile-glm.bin')).Path
$abl = (Resolve-Path (Join-Path $root 'Maya-data\models\refusal-directions\GLM-5.3-Flash-refusal-direction.gguf')).Path

function BaseArgs([string]$Prefill) {
    return @('--glm-pack', 'K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF\pack',
        '--tokens-file', $tok, '--max-new', '256', '--max-context', '524288',
        '--expert-cache', 'auto', '--prefill', $Prefill, '--kv-streaming', 'on',
        '--expert-profile', $prof, '--ablate', $abl, '--ablate-default', 'off', '--stats')
}

$arms = @(
    @{ name = 'pm12';       env = @{ MAYA_GLM_PROMOTE_MIN = '12' }; extra = @(); prefill = 'auto' },
    @{ name = 'pm24';       env = @{ MAYA_GLM_PROMOTE_MIN = '24' }; extra = @(); prefill = 'auto' },
    @{ name = 'kv8k';       env = @{ MAYA_GLM_PROMOTE_MIN = '6' };  extra = @('--kv-resident', '8192'); prefill = 'auto' },
    @{ name = 'kv64k';      env = @{ MAYA_GLM_PROMOTE_MIN = '6' };  extra = @('--kv-resident', '65536'); prefill = 'auto' },
    @{ name = 'pf8k';       env = @{ MAYA_GLM_PROMOTE_MIN = '6' };  extra = @(); prefill = '8192' },
    @{ name = 'pf32k';      env = @{ MAYA_GLM_PROMOTE_MIN = '6' };  extra = @(); prefill = '32768' },
    @{ name = 'reserve1500'; env = @{ MAYA_GLM_PROMOTE_MIN = '6' }; extra = @('--vram-reserve-mib', '1500'); prefill = 'auto' }
)
$batches = @('K:\LM Studio\peasantsmith\glm-baseline\20261212-174217')
foreach ($arm in $arms) {
    foreach ($k in $arm.env.Keys) { [Environment]::SetEnvironmentVariable($k, $arm.env[$k], 'Process') }
    Write-Output "=== $($arm.name) env=$($arm.env | ConvertTo-Json -Compress) extra=$($arm.extra -join ' ') prefill=$($arm.prefill)"
    $eargs = (BaseArgs $arm.prefill) + $arm.extra
    $before = Get-ChildItem 'K:\LM Studio\peasantsmith\glm-baseline' -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
    & (Join-Path $root 'tools_prep\run_baseline.ps1') -EngineExe (Join-Path $root 'project-maya\build\maya.exe') `
        -EngineArgs $eargs -PromptFile 'baseline\long_prompt_131072.txt' -Runs 1 -MinFreeGB 5 `
        -OutRoot 'K:\LM Studio\peasantsmith\glm-baseline' -GitCommit 'f509cbac066915541aa2779a9df7030114a7dbdf' 2>&1 | Select-Object -Last 2 | Out-String -Width 200
    $after = Get-ChildItem 'K:\LM Studio\peasantsmith\glm-baseline' -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
    $new = $after | Where-Object { $_ -notin $before } | Select-Object -First 1
    if ($new) { $batches += $new; Write-Output "batch=$new arm=$($arm.name)" }
}
& (Join-Path $root 'project-maya\.venv\Scripts\python.exe') (Join-Path $root 'tools_prep\parse_summary.py') --batch $batches
& (Join-Path $root 'project-maya\.venv\Scripts\python.exe') (Join-Path $root 'tools_prep\ab_compare.py') $batches
Write-Output "order: baseline(pm6) pm12 pm24 kv8k kv64k pf8k pf32k reserve1500"
