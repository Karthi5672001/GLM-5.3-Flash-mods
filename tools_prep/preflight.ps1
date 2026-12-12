<#
.SYNOPSIS
  P2 baseline preflight: checks pagefile/commit/VRAM/disk gates. Read-only.
  Prints a gate table and writes preflight.json next to this script's work root.
.EXAMPLE
  powershell -File tools_prep\preflight.ps1
#>
$ErrorActionPreference = 'Continue'
$os = Get-CimInstance Win32_OperatingSystem
$pfTotalMB = (Get-CimInstance Win32_PageFileUsage | Measure-Object AllocatedBaseSize -Sum).Sum
$commitLimitGB = [math]::Round($os.TotalVirtualMemorySize / 1MB, 1)
$commitFreeGB = [math]::Round($os.FreeVirtualMemory / 1MB, 1)
$ramFreeGB = [math]::Round($os.FreePhysicalMemory / 1MB, 1)
$vramLine = & nvidia-smi --query-gpu=memory.free,memory.used,utilization.gpu --format=csv,noheader,nounits 2>$null | Select-Object -First 1
$vramParts = if ($vramLine) { $vramLine -split ',\s*' } else { @('?','?','?') }
$vramFreeGB = [math]::Round([double]$vramParts[0] / 1024, 1)
$gpuProcs = & nvidia-smi --query-compute-apps=pid,process_name --format=csv,noheader 2>$null
$bigGpuProcs = @($gpuProcs | Where-Object { $_ -match 'python|maya|docker|steam|firefox|edge' })
$disk = Get-PSDrive C,K | ForEach-Object { @{ drive = $_.Name; free_gb = [math]::Round($_.Free / 1GB, 1) } }

$gates = [ordered]@{
    PAGEFILE_TOTAL_GE_57GB = ($pfTotalMB -ge 58368)   # 9 (C auto) + 48 (K custom) minimum target
    PAGEFILE_TOTAL_GE_40GB = ($pfTotalMB -ge 40960)   # Maya --check hard minimum
    COMMIT_FREE_GE_20GB    = ($commitFreeGB -ge 20)
    VRAM_FREE_GE_15GB      = ($vramFreeGB -ge 15)
    DISK_C_GE_5GB          = ((Get-PSDrive C).Free / 1GB -ge 5)
    DISK_K_GE_5GB          = ((Get-PSDrive K).Free / 1GB -ge 5)
}
$ready = $gates.PAGEFILE_TOTAL_GE_40GB -and $gates.COMMIT_FREE_GE_20GB -and $gates.VRAM_FREE_GE_15GB

$report = [ordered]@{
    timestamp = (Get-Date -Format o)
    pagefile_total_gb = [math]::Round($pfTotalMB / 1024, 1)
    commit_limit_gb = $commitLimitGB; commit_free_gb = $commitFreeGB; ram_free_gb = $ramFreeGB
    vram_free_gb = $vramFreeGB; vram_used_mib = $vramParts[1]; gpu_util_pct = $vramParts[2]
    disk = $disk; gates = $gates; ready_for_p2 = $ready
    noteworthy_gpu_procs = $bigGpuProcs
}
$report | ConvertTo-Json -Depth 4 | Tee-Object -FilePath .\baseline\preflight.json | Out-String -Width 250
Write-Host ""
Write-Host "READY_FOR_P2 = $ready"
foreach ($k in $gates.Keys) { Write-Host ("  {0,-26} {1}" -f $k, $(if ($gates[$k]) { 'PASS' } else { 'FAIL' })) }
if (-not $ready) { Write-Host "Not ready: fix FAIL gates above (pagefile + reboot, finish/stop VRAM holders), then re-run." }
