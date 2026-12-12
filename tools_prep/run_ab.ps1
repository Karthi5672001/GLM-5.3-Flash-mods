<#
.SYNOPSIS
  P-A config A/B matrix (PREDICTION_KERNEL_PLAN Stage P-A1/P-A3), config-only, one run per arm.
  Arms: default | PREFETCH_N=1 | PREFETCH_N=2 | PREFETCH_N=2+PREFETCH_AT=cpu | PROMOTE_MIN=3
  Each arm: fresh engine start, Prompt B greedy 512 tok, MAYA_GLM_PROF=1.
  Batches go to K:\LM Studio\peasantsmith\glm-baseline\<stamp_ab-arm>\ via run_baseline stamps;
  afterwards script runs parse_summary on every arm batch and prints a comparison table.
  NOTE: runs are sequential separate engine starts (like P2). Compare decode_tok_s + glm stat
  (vram hit, disk reads, cpu lane) + tier slots recorded per run. Slot-count variance with free
  VRAM is the main confound — keep the GPU otherwise idle during the matrix.
#>
$ErrorActionPreference = 'Stop'
$root = (Get-Location).Path
# NOTE: MAYA_GLM_PROF presence disables CUDA-graph decode (glm_fast_path.cu:7873-7875),
# and PREFETCH_N>0 disables graphs too. arm0b_graphs therefore unsets PROF (production
# graphed speed, measured via DONE-line decode_ms); all other arms keep PROF=1 for
# glm stat / prof breakdowns and are direct-launch by construction.

$baseArgs = @(
    '--glm-pack', 'K:\LM Studio\peasantsmith\GLM-5.3-Flash-Maya-GGUF\pack',
    '--tokens-file', (Join-Path $root 'baseline\tokens_prompt_b.txt'),
    '--max-new', '512',
    '--max-context', '32768',
    '--expert-cache', 'auto',
    '--prefill', 'auto',
    '--kv-streaming', 'on',
    '--expert-profile', (Join-Path $root 'project-maya\data\expert-profile-glm.bin'),
    '--ablate', (Join-Path $root 'Maya-data\models\refusal-directions\GLM-5.3-Flash-refusal-direction.gguf'),
    '--ablate-default', 'off',
    '--stats'
)

$arms = @(
    @{ name = 'arm0_default';   env = @{ MAYA_GLM_PROF = '1' } },
    @{ name = 'arm0b_graphs';   env = @{} },
    @{ name = 'arm1_pf1';       env = @{ MAYA_GLM_PROF = '1'; MAYA_GLM_PREFETCH_N = '1' } },
    @{ name = 'arm2_pf2';       env = @{ MAYA_GLM_PROF = '1'; MAYA_GLM_PREFETCH_N = '2' } },
    @{ name = 'arm3_pf2cpu';    env = @{ MAYA_GLM_PROF = '1'; MAYA_GLM_PREFETCH_N = '2'; MAYA_GLM_PREFETCH_AT = 'cpu' } },
    @{ name = 'arm4_promote3';  env = @{ MAYA_GLM_PROF = '1'; MAYA_GLM_PROMOTE_MIN = '3' } }
)
$managed = @('MAYA_GLM_PROF', 'MAYA_GLM_PREFETCH_N', 'MAYA_GLM_PREFETCH_AT', 'MAYA_GLM_PROMOTE_MIN')
$saved = @{}
foreach ($m in $managed) { $saved[$m] = [Environment]::GetEnvironmentVariable($m, 'Process') }

$batches = @()
try {
    foreach ($arm in $arms) {
        foreach ($m in $managed) { [Environment]::SetEnvironmentVariable($m, $null, 'Process') }
        foreach ($k in $arm.env.Keys) { [Environment]::SetEnvironmentVariable($k, $arm.env[$k], 'Process') }
        Write-Host "=== $($arm.name) env=$($arm.env | ConvertTo-Json -Compress)"
        $before = Get-ChildItem 'K:\LM Studio\peasantsmith\glm-baseline' -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
        & (Join-Path $root 'tools_prep\run_baseline.ps1') `
            -EngineExe (Join-Path $root 'project-maya\build\maya.exe') `
            -EngineArgs $baseArgs `
            -PromptFile (Join-Path $root 'prompts\prompt_b.txt') `
            -Runs 1 -MinFreeGB 5 `
            -OutRoot 'K:\LM Studio\peasantsmith\glm-baseline' `
            -GitCommit 'f509cbac066915541aa2779a9df7030114a7dbdf'
        $after = Get-ChildItem 'K:\LM Studio\peasantsmith\glm-baseline' -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
        $new = $after | Where-Object { $_ -notin $before } | Select-Object -First 1
        if ($new) { $batches += $new; Write-Host "arm batch: $new" }
    }
} finally {
    foreach ($m in $managed) { [Environment]::SetEnvironmentVariable($m, $saved[$m], 'Process') }
}

if ($batches.Count -gt 0) {
    & (Join-Path $root 'project-maya\.venv\Scripts\python.exe') (Join-Path $root 'tools_prep\parse_summary.py') --batch $batches
    Write-Host "batches parsed: $($batches -join '; ')"
}
