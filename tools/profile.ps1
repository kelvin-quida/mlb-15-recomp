# Run the existing runtime profilers and collect Windows per-process counters.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Game,
    [string]$Data,
    [string]$Exe,
    [string]$Eboot,
    [ValidateRange(0, 3600)][int]$StartSecond = 120,
    [ValidateRange(1, 600)][int]$Seconds = 240,
    [ValidateSet('on', 'cpu', 'off')][string]$EdgeHle,
    [ValidateSet('720p', '900p', '1080p', '1440p', '4k')][string]$Resolution,
    [switch]$Fullscreen,
    [ValidateRange(0, 16)][int]$Aniso = 8,
    [switch]$Online,
    [string]$ModeLabel,
    [switch]$Preview,
    [switch]$NoVsync,
    [switch]$UnlockFps,
    [switch]$Deep,
    [switch]$Hidden
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$exePath = if ($Exe) { $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Exe) } else { Join-Path $root 'build/MLB15Recomp.exe' }
if (!$Eboot) {
    $Eboot = Join-Path $root 'gamedata/decrypted/EBOOT.elf'
    if (!(Test-Path -LiteralPath $Eboot)) { $Eboot = Join-Path $root 'input/EBOOT.ELF' }
}
$Eboot = (Resolve-Path -LiteralPath $Eboot).Path
$gamePath = (Resolve-Path -LiteralPath $Game).Path
if (!(Test-Path -LiteralPath $exePath)) { throw "Executável não encontrado em $exePath" }
$python = (Get-Command python -CommandType Application -ErrorAction Stop).Source
$captureName = (Get-Date -Format 'yyyyMMdd-HHmmss-fff') + '-' + $PID
$capture = Join-Path $root "build/profiling/$captureName"
New-Item -ItemType Directory -Path $capture | Out-Null
if (!$Data) { $Data = Join-Path $root 'build/userdata' }
$dataPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Data)
if ($gamePath.EndsWith('\')) { $gamePath += '.' }
if ($dataPath.EndsWith('\')) { $dataPath += '.' }
$timeline = Join-Path $capture 'timeline.txt'
$padPath = Join-Path $capture 'pad.txt'
New-Item -ItemType File -Path $padPath | Out-Null

$settings = @{
    PERF = '1'
    PS3_VERBOSE = '0'
    PS3_FTRACE = "${StartSecond}:${Seconds}:$timeline"
    PAD_FILE = $padPath
}
if ($Preview) {
    $settings.CELLMARK_DUMP = '100'
    $settings.CELLMARK_DUMP_EVERY = '180'
    $settings.CELLMARK_DUMP_DIR = $capture
}
if ($Deep) {
    $settings.PS3_SAMPLE = '5'
    $settings.PS3_SAMPLE_RVAS = (Join-Path $capture 'rvas.txt')
    $settings.PS3_SCBLOCK_PROF = '1'
    $settings.VTX_STATS = '1'
    $settings.FRAME_BUDGET = '1'
    $settings.SPU_INTERP_STATS = '5'
    $settings.SPURS_EF_STATS = '1'
    $settings.EDGE_HLE_STATS = '1'
}
$winFlag = if ($Fullscreen) { '--fullscreen' } else { '--windowed' }
$arguments = '--eboot "{0}" --game "{1}" --data "{2}" {3} --aniso={4}' -f $eboot, $gamePath, $dataPath, $winFlag, $Aniso
if ($Resolution) { $arguments += " --resolution=$Resolution" }
if ($Online) { $arguments += ' --online' }
if ($UnlockFps) { $arguments += ' --unlock-fps' }
elseif ($NoVsync) { $arguments += ' --vsync off --flip-pacing adaptive' }
if ($EdgeHle) {
    $arguments += " --edge-hle $EdgeHle"
    $settings.EDGE_HLE_STATS = '1'
}

$fpsModeLabel = if ($UnlockFps) { 'Unlocked FPS (--unlock-fps)' } elseif ($NoVsync) { '60 FPS Cap (VSync Off)' } else { '60 FPS Cap (VSync On)' }
$edgeLabel = if ($EdgeHle -eq 'off') { 'Off (SPU VM)' } elseif ($EdgeHle -eq 'cpu') { 'CPU Only (AVX2)' } else { 'GPU + AVX2' }
$resLabel = if ($Resolution) { $Resolution } else { '720p' }
$winLabel = if ($Fullscreen) { 'Borderless Fullscreen' } else { 'Windowed' }
$cpuName = 'Unknown'
$gpuName = 'Unknown'
try {
    $cpuObj = Get-CimInstance -ClassName Win32_Processor -ErrorAction Stop | Select-Object -First 1
    if ($cpuObj -and $cpuObj.Name) { $cpuName = ($cpuObj.Name -replace '\s+', ' ').Trim() }
} catch {}
try {
    $allGpus = @(Get-CimInstance -ClassName Win32_VideoController -ErrorAction Stop)
    $virtRx = 'Parsec|Virtual|Basic|Microsoft|Remote|RDP|Citrix|Meta|Idd|Spacedesk|Sunshine'
    $igpuRx = 'Radeon\(TM\) Graphics|UHD Graphics|Iris|Vega'
    $pciPhysical = @($allGpus | Where-Object { $_.PNPDeviceID -like 'PCI\*' -and $_.Name -notmatch $virtRx })
    $discrete = @($pciPhysical | Where-Object { $_.Name -notmatch $igpuRx })
    $picked = if ($discrete.Count -gt 0) { $discrete[0] }
              elseif ($pciPhysical.Count -gt 0) { $pciPhysical[0] }
              else {
                  $nonVirt = @($allGpus | Where-Object { $_.Name -notmatch $virtRx })
                  if ($nonVirt.Count -gt 0) { $nonVirt[0] } elseif ($allGpus.Count -gt 0) { $allGpus[0] } else { $null }
              }
    if ($picked -and $picked.Name) { $gpuName = ($picked.Name -replace '\s+', ' ').Trim() }
} catch {}
@(
    "Timestamp: $((Get-Date).ToString('yyyy-MM-dd HH:mm:ss'))"
    "Executable: $exePath"
    "CPU: $cpuName"
    "GPU: $gpuName"
    "GameMode: $(if ($ModeLabel) { $ModeLabel } else { 'Unspecified' })"
    "Resolution: $resLabel"
    "WindowMode: $winLabel"
    "FpsMode: $fpsModeLabel"
    "EdgeHLE: $edgeLabel"
    "Aniso: ${Aniso}x"
    "Online: $([bool]$Online)"
    "StartSecond: $StartSecond"
    "Seconds: $Seconds"
) | Set-Content -LiteralPath (Join-Path $capture 'bench_meta.txt') -Encoding utf8
$previous = @{}
$windowStyle = if ($Hidden) { 'Hidden' } else { 'Normal' }
$clock = [Diagnostics.Stopwatch]::StartNew()
try {
    foreach ($name in $settings.Keys) {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name)
        [Environment]::SetEnvironmentVariable($name, $settings[$name])
    }
    $gameProcess = Start-Process -FilePath $exePath -ArgumentList $arguments -WorkingDirectory $root `
        -WindowStyle $windowStyle -PassThru -RedirectStandardOutput "$capture/stdout.log" `
        -RedirectStandardError "$capture/stderr.log"
} finally {
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name])
    }
}

Set-Content -LiteralPath "$capture/pid.txt" -Value $gameProcess.Id
Write-Host "Captura em $capture"
Write-Host "Trace por $Seconds s a partir de $StartSecond s no relógio do runtime. Feche o jogo para gerar o resumo."
$gpuAvailable = $true
$gpuMemAvailable = $true
$processCountersAvailable = $true
$hostFile = Join-Path $capture 'host.csv'
while (!$gameProcess.HasExited) {
    $gameProcess.Refresh()
    if ($gameProcess.HasExited) { break }
    $sampleTime = $clock.Elapsed.TotalSeconds
    $process = $null
    $engines = $null
    $gpuMem = $null
    if ($processCountersAvailable) {
        try {
            $process = Get-CimInstance -ClassName Win32_PerfFormattedData_PerfProc_Process `
                -Filter "IDProcess = $($gameProcess.Id)"
        } catch {
            Write-Warning "Contadores de I/O do processo indisponíveis. $_"
            $processCountersAvailable = $false
        }
    }
    if ($gpuAvailable) {
        try {
            $engines = @(Get-CimInstance -ClassName Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine `
                -Filter "Name LIKE 'pid_$($gameProcess.Id)_%'")
        } catch {
            Write-Warning "Contadores da GPU indisponíveis. $_"
            $gpuAvailable = $false
        }
    }
    if ($gpuMemAvailable) {
        try {
            $gpuMem = @(Get-CimInstance -ClassName Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory `
                -Filter "Name LIKE 'pid_$($gameProcess.Id)_%'")
        } catch {
            Write-Warning "Contadores de memória da GPU indisponíveis. $_"
            $gpuMemAvailable = $false
        }
    }
    if ($gameProcess.HasExited) { break }
    $enginePrefix = "pid_$($gameProcess.Id)_"
    $gpu3d = $engines | Where-Object { $_.Name.StartsWith($enginePrefix) -and $_.Name.EndsWith('_3D') }
    $gpuCopy = $engines | Where-Object { $_.Name.StartsWith($enginePrefix) -and $_.Name.EndsWith('_Copy') }
    $vramDedMb = if ($gpuMem) { [math]::Round((($gpuMem | Measure-Object -Property DedicatedUsage -Sum).Sum) / 1MB, 2) } else { $null }
    $vramShrMb = if ($gpuMem) { [math]::Round((($gpuMem | Measure-Object -Property SharedUsage -Sum).Sum) / 1MB, 2) } else { $null }
    [pscustomobject]@{
        launch_elapsed_s = $sampleTime.ToString('F3', [Globalization.CultureInfo]::InvariantCulture)
        cpu_s = $gameProcess.TotalProcessorTime.TotalSeconds.ToString('F3', [Globalization.CultureInfo]::InvariantCulture)
        working_set_bytes = $gameProcess.WorkingSet64
        io_read_bytes_per_s = $process.IOReadBytesPersec
        gpu_3d_max_pct = ($gpu3d | Measure-Object -Property UtilizationPercentage -Maximum).Maximum
        gpu_copy_max_pct = ($gpuCopy | Measure-Object -Property UtilizationPercentage -Maximum).Maximum
        vram_ded_mb = $vramDedMb
        vram_shr_mb = $vramShrMb
    } | Export-Csv -Path $hostFile -Append -NoTypeInformation
    Start-Sleep -Seconds 1
}

if (Test-Path -LiteralPath $timeline) {
    & $python (Join-Path $PSScriptRoot 'summarize_profile.py') $timeline --csv "$capture/frames.csv" |
        Tee-Object -FilePath "$capture/summary.txt"
    if ($LASTEXITCODE -ne 0) { throw "Falha ao analisar o trace em $timeline." }
    $ftraceReport = Join-Path $root 'ps3recomp/tools/ftrace_report.py'
    if (Test-Path -LiteralPath $ftraceReport) {
        try {
            $prevEap = $ErrorActionPreference
            $ErrorActionPreference = 'Continue'
            & $python $ftraceReport $timeline --frames 2 --ms-per-col 1.0 > "$capture/ftrace_report.txt"
        } catch {
            Write-Warning "ftrace_report.py falhou: $_"
        } finally {
            $ErrorActionPreference = $prevEap
        }
    }
} else {
    Write-Warning "O runtime encerrou sem gravar o trace. Consulte $capture/stderr.log."
}
if (Test-Path -LiteralPath "$capture/stderr.log") {
    $gpuLines = @(Select-String -LiteralPath "$capture/stderr.log" -Pattern '^\[D3D12-GPU\]')
    if ($gpuLines.Count -gt 0) {
        $gpuLines | ForEach-Object { $_.Line } | Set-Content -LiteralPath "$capture/d3d12_gpu.txt"
        Write-Host "Resumo [D3D12-GPU] ($($gpuLines.Count) janelas) salvo em $capture/d3d12_gpu.txt"
    }
}
if ($Deep) {
    $deepReport = Join-Path $PSScriptRoot 'deep_profile_report.py'
    if (Test-Path -LiteralPath $deepReport) {
        & $python $deepReport $capture --exe $exePath --out "$capture/deep_report.md"
        if ($LASTEXITCODE -ne 0) { throw "Falha ao gerar o relatório em $capture." }
    }
    if (Test-Path -LiteralPath $timeline) {
        & $python (Join-Path $PSScriptRoot 'critical_path.py') $capture
        if ($LASTEXITCODE -ne 0) { throw "Falha ao analisar o caminho crítico em $capture." }
    }
}
Write-Host "Código de saída do jogo $($gameProcess.ExitCode). Captura em $capture"
