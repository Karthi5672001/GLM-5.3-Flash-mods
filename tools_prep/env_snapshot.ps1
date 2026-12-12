<#
.SYNOPSIS
  Read-only environment snapshot -> JSON (environment.json for the baseline).
  Captures OS/CPU/mobo/BIOS/RAM/GPU/disks/pagefile/commit, tool versions, top processes.
.EXAMPLE
  powershell -File tools_prep\env_snapshot.ps1 -OutFile baseline\environment.json
#>
param(
    [Parameter(Mandatory = $true)][string]$OutFile
)
$ErrorActionPreference = 'Continue'

function Cim1($cls) { try { Get-CimInstance $cls -ErrorAction Stop | Select-Object -First 1 } catch { $null } }
function CimAll($cls) { try { @(Get-CimInstance $cls -ErrorAction Stop) } catch { @() } }
function ToolVersion($name, $cmdline) {
    try { $o = & $cmdline 2>$null | Out-String; return @{ tool = $name; output = ($o.Trim() -split "`n")[0].Trim() } }
    catch { return @{ tool = $name; output = 'NOT FOUND' } }
}

$os = Cim1 Win32_OperatingSystem
$cpu = Cim1 Win32_Processor
$board = Cim1 Win32_BaseBoard
$bios = Cim1 Win32_BIOS
$nsys = Get-ChildItem 'C:\Program Files\NVIDIA Corporation\Nsight Systems*\target-windows-x64\nsys.exe' -ErrorAction SilentlyContinue |
    Select-Object -First 1 -ExpandProperty FullName

$gpuRows = @()
try {
    $smi = if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) { 'nvidia-smi' }
           elseif ($nsys) { Join-Path (Split-Path $nsys) '..\..\..\..\..\NVIDIA Corporation\NVSMI\nvidia-smi.exe' }
           else { $null }
    if ($smi -and (Test-Path $smi -ErrorAction SilentlyContinue -PathType Leaf -ErrorAction SilentlyContinue)) { }
    $smiPath = (Get-Command nvidia-smi -ErrorAction SilentlyContinue).Source
    if (-not $smiPath) { $smiPath = 'C:\Windows\System32\nvidia-smi.exe' }
    if (Test-Path $smiPath) {
        $gpuRows = (& $smiPath --query-gpu=name,driver_version,memory.total,pci.bus_id,pcie.link.gen.current,pcie.link.gen.max,pcie.link.width.current,pcie.link.width.max,power.limit --format=csv,noheader | ForEach-Object { $_.Trim() })
    }
} catch { }

$snap = [ordered]@{
    timestamp           = (Get-Date -Format o)
    computer            = $env:COMPUTERNAME
    os_caption          = $os.Caption
    os_version          = $os.Version
    os_build            = $os.BuildNumber
    cpu_name            = $cpu.Name
    cpu_cores           = $cpu.NumberOfCores
    cpu_logical         = $cpu.NumberOfLogicalProcessors
    motherboard         = if ($board) { "$($board.Manufacturer) $($board.Product)" } else { $null }
    bios_version        = $bios.SMBIOSBIOSVersion
    bios_release_date   = $bios.ReleaseDate
    ram_modules         = @(CimAll Win32_PhysicalMemory | ForEach-Object {
            @{ manufacturer = $_.Manufacturer; capacity_gb = [math]::Round($_.Capacity / 1GB, 1)
               speed_rated = $_.Speed; configured_mhz = $_.ConfiguredClockSpeed; locator = $_.DeviceLocator } })
    phys_total_gb       = [math]::Round($os.TotalVisibleMemorySize / 1MB, 2)
    phys_free_gb        = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
    commit_limit_gb     = [math]::Round($os.TotalVirtualMemorySize / 1MB, 2)
    commit_free_gb      = [math]::Round($os.FreeVirtualMemory / 1MB, 2)
    pagefile_usage      = @(CimAll Win32_PageFileUsage | ForEach-Object {
            @{ name = $_.Name; allocated_mb = $_.AllocatedBaseSize; current_mb = $_.CurrentUsage } })
    pagefile_setting    = @(CimAll Win32_PageFileSetting | ForEach-Object {
            @{ name = $_.Name; initial_mb = $_.InitialSize; maximum_mb = $_.MaximumSize } })
    volumes             = @(Get-PSDrive -PSProvider FileSystem | ForEach-Object {
            @{ drive = $_.Name; root = $_.Root; free_gb = [math]::Round($_.Free / 1GB, 2); used_gb = [math]::Round($_.Used / 1GB, 2) } })
    physical_disks      = @(CimAll Win32_DiskDrive | ForEach-Object {
            @{ model = $_.Model; interface = $_.InterfaceType; size_gb = [math]::Round($_.Size / 1GB, 1) } })
    gpu_query_csv       = $gpuRows
    tools               = @(
        (ToolVersion 'cmake' { cmake --version }),
        (ToolVersion 'git' { git --version }),
        (ToolVersion 'nvcc' { nvcc --version | Select-Object -Last 1 }),
        (ToolVersion 'ncu' { ncu --version | Select-Object -First 2 }),
        (ToolVersion 'nsys' { if ($nsys) { & $nsys --version } else { 'NOT FOUND' } }),
        (ToolVersion 'py-launcher' { py -0p }),
        (ToolVersion 'python-3.11' { & 'C:\Users\Karthi\AppData\Local\Programs\Python\Python311\python.exe' --version }),
        (ToolVersion 'python-3.14' { & 'C:\Users\Karthi\AppData\Local\Python\pythoncore-3.14-64\python.exe' --version })
    )
    vs_root             = (Get-Item 'C:\Program Files\Microsoft Visual Studio\18\Community' -ErrorAction SilentlyContinue).FullName
    cuda_path           = $env:CUDA_PATH
    top_processes_by_ws = @(Get-Process -ErrorAction SilentlyContinue | Sort-Object WorkingSet64 -Descending |
        Select-Object -First 15 | ForEach-Object { @{ name = $_.ProcessName; id = $_.Id; ws_mb = [math]::Round($_.WorkingSet64 / 1MB, 1) } })
}

$dir = Split-Path $OutFile -Parent
if ($dir) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
$snap | ConvertTo-Json -Depth 5 | Set-Content -Path $OutFile -Encoding UTF8
Write-Host "wrote $OutFile"
