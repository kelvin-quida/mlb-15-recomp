# Zero-overhead FPS benchmark suite for MLB 15 Recomp (Windows PowerShell 5.1)
# Features:
#   - Mode 1 (Interactive): play freely; press F5-F9 in-game to tag & record scenes.
#   - Mode 2 (Multi-Res Sweep): automated Royals vs. Giants CPU vs. CPU across 720p/1080p/1440p/4K.
#   - Reads native ps3recomp_d3d12 1 Hz window titlebar stats with NO PERF/FTRACE/WMI overhead.
#   - Captures 1 verification screenshot (preview.png) AFTER each recording finishes (0% FPS impact).
#   - Filters out virtual display adapters (e.g., Parsec) when detecting the physical GPU.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

Add-Type -ReferencedAssemblies @('System.Drawing') -TypeDefinition @"
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Text;

public static class MlbBenchWin32 {
    private delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

    [StructLayout(LayoutKind.Sequential)]
    private struct RECT {
        public int Left, Top, Right, Bottom;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct POINT {
        public int X, Y;
    }

    [DllImport("user32.dll")]
    private static extern bool SetProcessDPIAware();

    [DllImport("user32.dll")]
    private static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);

    [DllImport("user32.dll", CharSet = CharSet.Auto)]
    private static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);

    [DllImport("user32.dll", CharSet = CharSet.Auto)]
    private static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);

    [DllImport("user32.dll")]
    private static extern short GetAsyncKeyState(int vKey);

    [DllImport("user32.dll")]
    private static extern bool GetClientRect(IntPtr hWnd, out RECT lpRect);

    [DllImport("user32.dll")]
    private static extern bool ClientToScreen(IntPtr hWnd, ref POINT lpPoint);

    [DllImport("user32.dll")]
    private static extern bool IsIconic(IntPtr hWnd);

    public static void InitDpi() {
        try { SetProcessDPIAware(); } catch {}
    }

    public static IntPtr FindD3D12Window(uint targetPid) {
        IntPtr found = IntPtr.Zero;
        EnumWindows((hWnd, lParam) => {
            uint pid;
            GetWindowThreadProcessId(hWnd, out pid);
            if (pid == targetPid) {
                var cls = new StringBuilder(64);
                GetClassName(hWnd, cls, cls.Capacity);
                if (cls.ToString() == "ps3recomp_d3d12") {
                    found = hWnd;
                    return false;
                }
            }
            return true;
        }, IntPtr.Zero);
        return found;
    }

    public static string ReadTitle(IntPtr hWnd) {
        if (hWnd == IntPtr.Zero) return "";
        var sb = new StringBuilder(512);
        GetWindowText(hWnd, sb, sb.Capacity);
        return sb.ToString();
    }

    public static bool IsKeyDown(int vk) {
        return (GetAsyncKeyState(vk) & 0x8000) != 0;
    }

    public static bool CaptureWindowPng(IntPtr hWnd, string outPath) {
        try {
            if (hWnd == IntPtr.Zero || IsIconic(hWnd)) return false;
            RECT rc;
            if (!GetClientRect(hWnd, out rc)) return false;
            int w = rc.Right - rc.Left;
            int h = rc.Bottom - rc.Top;
            if (w <= 0 || h <= 0) return false;
            POINT pt = new POINT { X = 0, Y = 0 };
            if (!ClientToScreen(hWnd, ref pt)) return false;
            using (var bmp = new Bitmap(w, h, PixelFormat.Format32bppArgb)) {
                using (var g = Graphics.FromImage(bmp)) {
                    g.CopyFromScreen(pt.X, pt.Y, 0, 0, new Size(w, h), CopyPixelOperation.SourceCopy);
                }
                bmp.Save(outPath, ImageFormat.Png);
            }
            return true;
        } catch {
            return false;
        }
    }
}
"@

[MlbBenchWin32]::InitDpi()

function Detect-PhysicalGpu {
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
        if ($picked -and $picked.Name) { return (($picked.Name -replace '\s+', ' ').Trim()) }
    } catch {}
    return 'Unknown'
}

function Detect-Cpu {
    try {
        $c = Get-CimInstance -ClassName Win32_Processor -ErrorAction Stop | Select-Object -First 1
        if ($c -and $c.Name) { return (($c.Name -replace '\s+', ' ').Trim()) }
    } catch {}
    return 'Unknown'
}

function Read-IniValue {
    param([string]$Path, [string]$Key)
    if (-not (Test-Path -LiteralPath $Path)) { return '' }
    $prefix = "$Key="
    foreach ($line in Get-Content -LiteralPath $Path -ErrorAction SilentlyContinue) {
        $trimmed = $line.Trim()
        if ($trimmed.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
            return $trimmed.Substring($prefix.Length).Trim().Trim('"')
        }
    }
    return ''
}

function Read-Choice {
    param([string]$Title, [array]$Options, [int]$DefaultIndex = 1)
    Write-Host ""
    Write-Host $Title -ForegroundColor Cyan
    for ($i = 0; $i -lt $Options.Count; $i++) {
        $num = $i + 1
        $mark = if ($num -eq $DefaultIndex) { ' (default)' } else { '' }
        Write-Host ("  [{0}] {1}{2}" -f $num, $Options[$i].Label, $mark)
    }
    while ($true) {
        $raw = Read-Host ("Select [1-{0}] (Enter = {1})" -f $Options.Count, $DefaultIndex)
        if ([string]::IsNullOrWhiteSpace($raw)) { return $Options[$DefaultIndex - 1] }
        $n = 0
        if ([int]::TryParse($raw.Trim(), [ref]$n) -and $n -ge 1 -and $n -le $Options.Count) {
            return $Options[$n - 1]
        }
        Write-Host ("Invalid choice. Enter a number between 1 and {0}." -f $Options.Count) -ForegroundColor Yellow
    }
}

function Read-IntPrompt {
    param([string]$Prompt, [int]$DefaultValue, [int]$Min, [int]$Max)
    while ($true) {
        $raw = Read-Host ("{0} (Enter = {1})" -f $Prompt, $DefaultValue)
        if ([string]::IsNullOrWhiteSpace($raw)) { return $DefaultValue }
        $v = 0
        if ([int]::TryParse($raw.Trim(), [ref]$v) -and $v -ge $Min -and $v -le $Max) { return $v }
        Write-Host ("Enter a number between {0} and {1}." -f $Min, $Max) -ForegroundColor Yellow
    }
}

function Get-Median {
    param([double[]]$Values)
    if (-not $Values -or $Values.Count -eq 0) { return 0.0 }
    $sorted = @($Values | Sort-Object)
    $mid = [int][math]::Floor($sorted.Count / 2)
    if (($sorted.Count % 2) -eq 1) { return $sorted[$mid] }
    return ($sorted[$mid - 1] + $sorted[$mid]) / 2.0
}

function Detect-GameSource {
    $launcherIni = Join-Path $env:APPDATA 'MLB15Launcher\launcher.ini'
    $cfgCandidates = @((Join-Path $root 'mlb15_config.ini'), (Join-Path $root 'build\mlb15_config.ini'))
    $src = Read-IniValue -Path $launcherIni -Key 'source'
    if ($src -and (Test-Path -LiteralPath $src)) { return $src }
    foreach ($cfg in $cfgCandidates) {
        $iso = Read-IniValue -Path $cfg -Key 'iso_path'
        if ($iso -and (Test-Path -LiteralPath $iso)) { return $iso }
        $dump = Read-IniValue -Path $cfg -Key 'dump_dir'
        if ($dump -and (Test-Path -LiteralPath $dump)) { return $dump }
    }
    return ''
}

function Detect-Eboot {
    $launcherIni = Join-Path $env:APPDATA 'MLB15Launcher\launcher.ini'
    $cfgCandidates = @((Join-Path $root 'mlb15_config.ini'), (Join-Path $root 'build\mlb15_config.ini'))
    $eboot = Read-IniValue -Path $launcherIni -Key 'eboot'
    if ($eboot -and (Test-Path -LiteralPath $eboot)) { return $eboot }
    foreach ($cfg in $cfgCandidates) {
        $eboot = Read-IniValue -Path $cfg -Key 'eboot_path'
        if ($eboot -and (Test-Path -LiteralPath $eboot)) { return $eboot }
    }
    foreach ($cand in @((Join-Path $root 'gamedata\decrypted\EBOOT.elf'), (Join-Path $root 'input\EBOOT.ELF'))) {
        if (Test-Path -LiteralPath $cand) { return $cand }
    }
    return ''
}

function Start-CleanGameProcess {
    param(
        [string]$ExePath,
        [string]$ArgString,
        [string]$WorkDir,
        [hashtable]$ExtraEnv = @{}
    )
    $clearVars = @(
        'PERF', 'PS3_FTRACE', 'PS3_FTRACE_CAP', 'EDGE_HLE_STATS', 'FRAME_BUDGET',
        'VTX_STATS', 'PS3_SAMPLE', 'PS3_SAMPLE_RVAS', 'PS3_SCBLOCK_PROF',
        'SPU_INTERP_STATS', 'SPURS_EF_STATS', 'PAD_FILE', 'GCM_FLIPCOUNT',
        'CELLMARK_DUMP', 'CELLMARK_DUMP_EVERY', 'CELLMARK_DUMP_DIR',
        'PS3RECOMP_RENDER_WIDTH', 'PS3RECOMP_RES_SCALE', 'PS3_WINDOW_WIDTH', 'PS3_WINDOW_HEIGHT'
    )
    $savedEnv = @{}
    try {
        foreach ($name in $clearVars) {
            $savedEnv[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
            [Environment]::SetEnvironmentVariable($name, $null, 'Process')
        }
        $savedEnv['PS3_VERBOSE'] = [Environment]::GetEnvironmentVariable('PS3_VERBOSE', 'Process')
        [Environment]::SetEnvironmentVariable('PS3_VERBOSE', '0', 'Process')
        foreach ($k in $ExtraEnv.Keys) {
            if (-not $savedEnv.ContainsKey($k)) {
                $savedEnv[$k] = [Environment]::GetEnvironmentVariable($k, 'Process')
            }
            [Environment]::SetEnvironmentVariable($k, [string]$ExtraEnv[$k], 'Process')
        }
        return Start-Process -FilePath $ExePath -ArgumentList $ArgString -WorkingDirectory $WorkDir -PassThru
    } finally {
        foreach ($name in $savedEnv.Keys) {
            [Environment]::SetEnvironmentVariable($name, $savedEnv[$name], 'Process')
        }
    }
}

function Save-RunResult {
    param(
        [string]$OutDir,
        [System.Collections.Generic.List[object]]$Samples,
        [string]$CpuName,
        [string]$GpuName,
        [string]$ModeLabel,
        [string]$SceneLabel,
        [string]$FpsModeLabel,
        [string]$ResLabel,
        [string]$WinLabel,
        [string]$EdgeLabel,
        [string]$AnisoLabel,
        [bool]$UseOnline,
        [bool]$AbortedEarly,
        [bool]$ScreenshotSaved
    )
    $csvPath = Join-Path $OutDir 'fps.csv'
    $Samples | Export-Csv -Path $csvPath -NoTypeInformation -Encoding utf8

    $fpsArr = [double[]]@($Samples | ForEach-Object { $_.fps })
    $msArr  = [double[]]@($Samples | ForEach-Object { $_.frame_ms })
    $avgFps = ($fpsArr | Measure-Object -Average).Average
    $minFps = ($fpsArr | Measure-Object -Minimum).Minimum
    $maxFps = ($fpsArr | Measure-Object -Maximum).Maximum
    $medFps = Get-Median -Values $fpsArr
    $avgMs  = ($msArr | Measure-Object -Average).Average
    $actualRes = ($Samples | Select-Object -Last 1).resolution
    $resDisplay = $ResLabel -replace 'x', ([char]0x00D7)
    $readmeRow = ("| **{0}** | {1} | {2} | ``{3}`` | **``{4:F2} FPS``** |" -f $ModeLabel, $SceneLabel, $FpsModeLabel, $resDisplay, $avgFps)

    $summaryLines = @(
        "Timestamp: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
        "CPU: $CpuName"
        "GPU: $GpuName"
        "GameMode: $ModeLabel"
        "Scene: $SceneLabel"
        "FpsMode: $FpsModeLabel"
        "ResolutionSelected: $ResLabel"
        "ResolutionActual: $actualRes"
        "WindowMode: $WinLabel"
        "EdgeHLE: $EdgeLabel"
        "Aniso: $AnisoLabel"
        "Online: $UseOnline"
        "MeasurementMethod: Native ps3recomp_d3d12 1 Hz titlebar (zero profiler overhead)"
        "Screenshot: $(if ($ScreenshotSaved) { 'preview.png' } else { 'none' })"
        "StoppedEarly: $AbortedEarly"
        "Samples: $($Samples.Count)"
        ("AverageFPS: {0:F2}" -f $avgFps)
        ("MedianFPS: {0:F2}" -f $medFps)
        ("MinFPS: {0:F2}" -f $minFps)
        ("MaxFPS: {0:F2}" -f $maxFps)
        ("AverageFrameMs: {0:F2}" -f $avgMs)
        ""
        "README table row:"
        $readmeRow
    )
    $summaryPath = Join-Path $OutDir 'summary.txt'
    $summaryLines | Set-Content -LiteralPath $summaryPath -Encoding utf8

    return [pscustomobject]@{
        GameMode   = $ModeLabel
        Scene      = $SceneLabel
        FpsMode    = $FpsModeLabel
        Resolution = $ResLabel
        ActualRes  = $actualRes
        AvgFps     = [math]::Round($avgFps, 2)
        MedFps     = [math]::Round($medFps, 2)
        MinFps     = [math]::Round($minFps, 2)
        MaxFps     = [math]::Round($maxFps, 2)
        AvgMs      = [math]::Round($avgMs, 2)
        Samples    = $Samples.Count
        Screenshot = if ($ScreenshotSaved) { 'preview.png' } else { 'none' }
        Summary    = $summaryPath
        ReadmeRow  = $readmeRow
    }
}

$titleRegex = [regex]'FPS:\s*([0-9]+(?:\.[0-9]+)?)\s*\(([0-9]+(?:\.[0-9]+)?)\s*ms\)\s*\|\s*draws:\s*(\d+)\s*\|\s*(\d+x\d+)'

Clear-Host
Write-Host "========================================================" -ForegroundColor Green
Write-Host "  MLB 15 Recomp - Zero-Overhead FPS Benchmark Suite" -ForegroundColor Green
Write-Host "========================================================" -ForegroundColor Green
Write-Host "  Reads native 1 Hz titlebar FPS (NO PERF / FTRACE / WMI)." -ForegroundColor DarkGray

$exePath = Join-Path $root 'build\MLB15Recomp.exe'
if (-not (Test-Path -LiteralPath $exePath)) { $exePath = Join-Path $root 'MLB15Recomp.exe' }
if (-not (Test-Path -LiteralPath $exePath)) {
    throw "MLB15Recomp.exe not found in $root or $root\build."
}

# Hardware detection ONCE before launch
$cpuName = Detect-Cpu
$gpuName = Detect-PhysicalGpu
Write-Host ("  CPU: {0}" -f $cpuName) -ForegroundColor DarkGray
Write-Host ("  GPU: {0}" -f $gpuName) -ForegroundColor DarkGray

# 0. Benchmark Type
$benchType = Read-Choice -Title "0. Benchmark Type:" -DefaultIndex 1 -Options @(
    @{ Label = 'Interactive Mode (play freely; press F5-F9 in-game to tag & record scenes)'; Value = 'interactive' },
    @{ Label = 'Automated Multi-Resolution Sweep (Royals vs. Giants CPU vs. CPU)';           Value = 'sweep'       }
)

# 1. Game source
$detectedGame = Detect-GameSource
Write-Host ""
if ($detectedGame) {
    Write-Host ("Game source detected: {0}" -f $detectedGame) -ForegroundColor DarkGray
    $gameInput = Read-Host "Game .iso or PS3_GAME folder (Enter = use detected)"
    $gamePath = if ([string]::IsNullOrWhiteSpace($gameInput)) { $detectedGame } else { $gameInput.Trim().Trim('"') }
} else {
    $gamePath = (Read-Host "Game .iso or PS3_GAME folder path").Trim().Trim('"')
}
if (-not $gamePath -or -not (Test-Path -LiteralPath $gamePath)) {
    throw "Game source not found: $gamePath"
}

# 2. Decrypted EBOOT.ELF
$detectedEboot = Detect-Eboot
Write-Host ""
if ($detectedEboot) {
    Write-Host ("Decrypted EBOOT detected: {0}" -f $detectedEboot) -ForegroundColor DarkGray
    $ebootInput = Read-Host "Decrypted EBOOT.ELF path (Enter = use detected)"
    $ebootPath = if ([string]::IsNullOrWhiteSpace($ebootInput)) { $detectedEboot } else { $ebootInput.Trim().Trim('"') }
} else {
    $ebootPath = (Read-Host "Decrypted EBOOT.ELF path").Trim().Trim('"')
}
if (-not $ebootPath -or -not (Test-Path -LiteralPath $ebootPath)) {
    throw "Decrypted EBOOT.ELF not found: $ebootPath"
}

$benchRoot = Join-Path $root 'build\bench_fps'
$allResOptions = @(
    @{ Label = '720p (1280x720)';   Value = '720p'  },
    @{ Label = '900p (1600x900)';   Value = '900p'  },
    @{ Label = '1080p (1920x1080)'; Value = '1080p' },
    @{ Label = '1440p (2560x1440)'; Value = '1440p' },
    @{ Label = '4K (3840x2160)';    Value = '4k'    }
)

if ($benchType.Value -eq 'interactive') {
    $modeChoice = Read-Choice -Title "1. Game Mode to benchmark:" -DefaultIndex 1 -Options @(
        @{ Label = 'Exhibition (Play Now)';          Value = 'Exhibition (Play Now)';          Online = $false },
        @{ Label = 'Franchise';                      Value = 'Franchise';                      Online = $false },
        @{ Label = 'Road to the Show (RTTS)';        Value = 'Road to the Show (RTTS)';        Online = $false },
        @{ Label = 'Season';                         Value = 'Season';                         Online = $false },
        @{ Label = 'Diamond Dynasty (Local Server)'; Value = 'Diamond Dynasty (Local Server)'; Online = $true  },
        @{ Label = 'Custom';                         Value = 'Custom';                         Online = $false }
    )
    $modeLabel = $modeChoice.Value
    $useOnline = [bool]$modeChoice.Online
    if ($modeLabel -eq 'Custom') {
        $custom = Read-Host "Enter custom mode label (Enter = Custom)"
        if (-not [string]::IsNullOrWhiteSpace($custom)) { $modeLabel = $custom.Trim() }
    }

    $resChoice = Read-Choice -Title "2. Resolution:" -DefaultIndex 3 -Options $allResOptions
    $winChoice = Read-Choice -Title "3. Window Mode:" -DefaultIndex 1 -Options @(
        @{ Label = 'Windowed';              Fullscreen = $false },
        @{ Label = 'Borderless Fullscreen'; Fullscreen = $true  }
    )
    $fpsChoice = Read-Choice -Title "4. FPS Mode:" -DefaultIndex 1 -Options @(
        @{ Label = 'Unlocked FPS (--unlock-fps)'; Unlock = $true;  NoVsync = $false },
        @{ Label = '60 FPS Cap (VSync Off)';      Unlock = $false; NoVsync = $true  },
        @{ Label = '60 FPS Cap (VSync On)';       Unlock = $false; NoVsync = $false }
    )
    $edgeChoice = Read-Choice -Title "5. Edge Geometry HLE:" -DefaultIndex 1 -Options @(
        @{ Label = 'GPU + AVX2 (Default)'; Value = 'on'  },
        @{ Label = 'CPU Only (AVX2)';      Value = 'cpu' },
        @{ Label = 'Off (SPU VM)';         Value = 'off' }
    )
    $anisoChoice = Read-Choice -Title "6. Anisotropic Filtering:" -DefaultIndex 4 -Options @(
        @{ Label = 'Off (0x)'; Value = 0  },
        @{ Label = '2x';       Value = 2  },
        @{ Label = '4x';       Value = 4  },
        @{ Label = '8x';       Value = 8  },
        @{ Label = '16x';      Value = 16 }
    )
    Write-Host ""
    Write-Host "7. Recording Duration:" -ForegroundColor Cyan
    $durationSec = Read-IntPrompt -Prompt "Seconds to record after pressing F5-F9" -DefaultValue 30 -Min 5 -Max 600

    Write-Host ""
    Write-Host "========================================================" -ForegroundColor Cyan
    Write-Host "  Interactive Benchmark Summary" -ForegroundColor Cyan
    Write-Host "========================================================" -ForegroundColor Cyan
    Write-Host ("  CPU        : {0}" -f $cpuName)
    Write-Host ("  GPU        : {0}" -f $gpuName)
    Write-Host ("  Mode       : {0}" -f $modeLabel)
    Write-Host ("  Online     : {0}" -f $(if ($useOnline) { 'Enabled (local server)' } else { 'Off' }))
    Write-Host ("  Resolution : {0}" -f $resChoice.Label)
    Write-Host ("  Window     : {0}" -f $winChoice.Label)
    Write-Host ("  FPS Mode   : {0}" -f $fpsChoice.Label)
    Write-Host ("  Edge HLE   : {0}" -f $edgeChoice.Label)
    Write-Host ("  Aniso      : {0}" -f $anisoChoice.Label)
    Write-Host ("  Duration   : {0}s per capture (+ 1 preview.png after)" -f $durationSec)
    Write-Host "  Overhead   : ZERO (no PERF / FTRACE / WMI in-game)"
    Write-Host "========================================================" -ForegroundColor Cyan
    Write-Host "  Scene Hotkeys:" -ForegroundColor Yellow
    Write-Host "    F5 = Broadcast / Presentation"
    Write-Host "    F6 = Pitching"
    Write-Host "    F7 = Batting"
    Write-Host "    F8 = Fielding / In-Play"
    Write-Host "    F9 = Mixed / Full Inning"
    Write-Host "========================================================" -ForegroundColor Cyan
    Write-Host ""

    $confirm = Read-Host "Press Enter to launch game (or type Q to cancel)"
    if ($confirm -match '^[qQ]$') {
        Write-Host "Benchmark cancelled." -ForegroundColor Yellow
        exit 0
    }

    $winFlag = if ($winChoice.Fullscreen) { '--fullscreen' } else { '--windowed' }
    $argList = @(
        "--game `"$gamePath`"",
        "--eboot `"$ebootPath`"",
        "--resolution=$($resChoice.Value)",
        $winFlag,
        "--aniso=$($anisoChoice.Value)",
        "--edge-hle=$($edgeChoice.Value)"
    )
    if ($useOnline) { $argList += '--online' }
    if ($fpsChoice.Unlock) { $argList += '--unlock-fps' }
    elseif ($fpsChoice.NoVsync) { $argList += '--vsync=off --flip-pacing=adaptive' }

    $gameProc = Start-CleanGameProcess -ExePath $exePath -ArgString ($argList -join ' ') -WorkDir $root
    Write-Host ""
    Write-Host ("Game launched (PID {0}). Waiting for game window..." -f $gameProc.Id) -ForegroundColor Cyan

    $hwnd = [IntPtr]::Zero
    while (-not $gameProc.HasExited -and $hwnd -eq [IntPtr]::Zero) {
        $hwnd = [MlbBenchWin32]::FindD3D12Window([uint32]$gameProc.Id)
        if ($hwnd -eq [IntPtr]::Zero) { Start-Sleep -Milliseconds 250 }
    }
    if ($gameProc.HasExited) {
        Write-Host ("Game exited before window opened (exit code {0})." -f $gameProc.ExitCode) -ForegroundColor Red
        exit $gameProc.ExitCode
    }

    $sceneHotkeys = @(
        @{ Vk = 0x74; Key = 'F5'; Label = 'Broadcast / Presentation'; Slug = 'broadcast' },
        @{ Vk = 0x75; Key = 'F6'; Label = 'Pitching';                 Slug = 'pitching'  },
        @{ Vk = 0x76; Key = 'F7'; Label = 'Batting';                  Slug = 'batting'   },
        @{ Vk = 0x77; Key = 'F8'; Label = 'Fielding / In-Play';       Slug = 'fielding'  },
        @{ Vk = 0x78; Key = 'F9'; Label = 'Mixed / Full Inning';      Slug = 'mixed'     }
    )
    $keyWasDown = @{}
    foreach ($hk in $sceneHotkeys) { $keyWasDown[$hk.Vk] = $false }

    $results = New-Object System.Collections.Generic.List[object]
    $sessionStamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $runCount = 0

    Write-Host ""
    Write-Host "Ready! Press F5/F6/F7/F8/F9 in-game to record that scene." -ForegroundColor Green
    Write-Host "Press any of F5-F9 again to stop early. Close the game for the consolidated summary." -ForegroundColor DarkGray

    while (-not $gameProc.HasExited) {
        $triggered = $null
        foreach ($hk in $sceneHotkeys) {
            $down = [MlbBenchWin32]::IsKeyDown($hk.Vk)
            if ($down -and (-not $keyWasDown[$hk.Vk])) {
                $triggered = $hk
            }
            $keyWasDown[$hk.Vk] = $down
        }
        if (-not $triggered) {
            Start-Sleep -Milliseconds 100
            continue
        }

        $runCount++
        $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
        $outDir = Join-Path $benchRoot ("{0}_{1}_run{2}" -f $stamp, $triggered.Slug, $runCount)
        New-Item -ItemType Directory -Path $outDir -Force | Out-Null

        try { [console]::Beep(880, 120) } catch {}
        Write-Host ""
        Write-Host ("[Run {0} | {1}] Recording '{2}' for {3}s..." -f $runCount, $triggered.Key, $triggered.Label, $durationSec) -ForegroundColor Yellow

        $samples = New-Object System.Collections.Generic.List[object]
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        $nextSampleMs = 1000
        $abortedEarly = $false

        while (-not $gameProc.HasExited -and $sw.Elapsed.TotalSeconds -lt $durationSec) {
            Start-Sleep -Milliseconds 100
            foreach ($hk in $sceneHotkeys) {
                $curDown = [MlbBenchWin32]::IsKeyDown($hk.Vk)
                if ($curDown -and (-not $keyWasDown[$hk.Vk])) {
                    $keyWasDown[$hk.Vk] = $true
                    $abortedEarly = $true
                } else {
                    $keyWasDown[$hk.Vk] = $curDown
                }
            }
            if ($abortedEarly) { break }

            if ($sw.ElapsedMilliseconds -ge $nextSampleMs) {
                $title = [MlbBenchWin32]::ReadTitle($hwnd)
                $m = $titleRegex.Match($title)
                if ($m.Success) {
                    $samples.Add([pscustomobject]@{
                        second     = [int][math]::Round($sw.Elapsed.TotalSeconds)
                        fps        = [double]::Parse($m.Groups[1].Value, [Globalization.CultureInfo]::InvariantCulture)
                        frame_ms   = [double]::Parse($m.Groups[2].Value, [Globalization.CultureInfo]::InvariantCulture)
                        draws      = [int]$m.Groups[3].Value
                        resolution = $m.Groups[4].Value
                    })
                }
                $nextSampleMs += 1000
            }
        }
        $sw.Stop()

        # Screenshot taken ONLY AFTER the last FPS sample (zero impact on FPS measurement)
        $shotSaved = $false
        if (-not $gameProc.HasExited) {
            $shotSaved = [MlbBenchWin32]::CaptureWindowPng($hwnd, (Join-Path $outDir 'preview.png'))
        }

        try {
            [console]::Beep(1046, 90)
            Start-Sleep -Milliseconds 60
            [console]::Beep(1046, 90)
        } catch {}

        if ($samples.Count -eq 0) {
            Write-Host ("[Run {0}] No FPS samples captured from titlebar." -f $runCount) -ForegroundColor Red
            continue
        }

        $resObj = Save-RunResult -OutDir $outDir -Samples $samples `
            -CpuName $cpuName -GpuName $gpuName -ModeLabel $modeLabel -SceneLabel $triggered.Label `
            -FpsModeLabel $fpsChoice.Label -ResLabel $resChoice.Label -WinLabel $winChoice.Label `
            -EdgeLabel $edgeChoice.Label -AnisoLabel $anisoChoice.Label -UseOnline $useOnline `
            -AbortedEarly $abortedEarly -ScreenshotSaved $shotSaved
        $results.Add($resObj)

        Write-Host ("  [{0}] {1} | Avg: {2:F2} FPS ({3:F2} ms) | Med: {4:F2} | Min/Max: {5:F2}/{6:F2} | Shot: {7}" -f `
            $triggered.Key, $triggered.Label, $resObj.AvgFps, $resObj.AvgMs, $resObj.MedFps, $resObj.MinFps, $resObj.MaxFps, $resObj.Screenshot) -ForegroundColor Green
        Write-Host ("  README row: {0}" -f $resObj.ReadmeRow) -ForegroundColor Cyan
        Write-Host ("  Saved to  : {0}" -f $outDir) -ForegroundColor DarkGray
    }

    if ($results.Count -gt 0) {
        Write-Host ""
        Write-Host "========================================================" -ForegroundColor Green
        Write-Host "  Consolidated Session Summary" -ForegroundColor Green
        Write-Host "========================================================" -ForegroundColor Green
        $lines = New-Object System.Collections.Generic.List[string]
        $lines.Add("MLB 15 Recomp - Benchmark Session Summary")
        $lines.Add("CPU: $cpuName")
        $lines.Add("GPU: $gpuName")
        $lines.Add("GameMode: $modeLabel")
        $lines.Add("Resolution: $($resChoice.Label) | Window: $($winChoice.Label) | FPS Mode: $($fpsChoice.Label)")
        $lines.Add("EdgeHLE: $($edgeChoice.Label) | Aniso: $($anisoChoice.Label)")
        $lines.Add("")
        $lines.Add("| Game Mode | Scene | FPS Mode | Resolution | Average FPS |")
        $lines.Add("| --- | --- | --- | --- | ---: |")
        foreach ($r in $results) { $lines.Add($r.ReadmeRow) }
        foreach ($l in $lines) { Write-Host ("  {0}" -f $l) }
        if ($results.Count -gt 1) {
            $sessPath = Join-Path $benchRoot ("session_{0}_summary.txt" -f $sessionStamp)
            $lines | Set-Content -LiteralPath $sessPath -Encoding utf8
            Write-Host ""
            Write-Host ("  Session summary saved to: {0}" -f $sessPath) -ForegroundColor Cyan
        }
        Write-Host "========================================================" -ForegroundColor Green
    } else {
        Write-Host ""
        Write-Host "Game closed. No benchmark samples were recorded." -ForegroundColor Yellow
    }
    exit 0
}

# =============================================================================
# Mode 2: Automated Multi-Resolution Sweep (Exhibition Royals vs. Giants)
# =============================================================================
$presetChoice = Read-Choice -Title "1. Resolutions to sweep:" -DefaultIndex 2 -Options @(
    @{ Label = '720p + 1080p';                    Res = @('720p', '1080p') },
    @{ Label = '720p + 1080p + 1440p + 4K';       Res = @('720p', '1080p', '1440p', '4k') },
    @{ Label = '1080p + 1440p + 4K';              Res = @('1080p', '1440p', '4k') },
    @{ Label = 'Custom (comma-separated list)';   Res = @() }
)
$selectedResValues = $presetChoice.Res
if ($selectedResValues.Count -eq 0) {
    $rawList = Read-Host "Enter resolutions separated by commas (valid: 720p,900p,1080p,1440p,4k)"
    $valid = @('720p', '900p', '1080p', '1440p', '4k')
    $selectedResValues = @($rawList.Split(',') | ForEach-Object { $_.Trim().ToLower() } | Where-Object { $valid -contains $_ } | Select-Object -Unique)
    if ($selectedResValues.Count -eq 0) { throw "No valid resolutions entered." }
}

$fpsChoice = Read-Choice -Title "2. FPS Mode:" -DefaultIndex 1 -Options @(
    @{ Label = 'Unlocked FPS (--unlock-fps)'; Unlock = $true;  NoVsync = $false },
    @{ Label = '60 FPS Cap (VSync Off)';      Unlock = $false; NoVsync = $true  },
    @{ Label = '60 FPS Cap (VSync On)';       Unlock = $false; NoVsync = $false }
)
$edgeChoice = Read-Choice -Title "3. Edge Geometry HLE:" -DefaultIndex 1 -Options @(
    @{ Label = 'GPU + AVX2 (Default)'; Value = 'on'  },
    @{ Label = 'CPU Only (AVX2)';      Value = 'cpu' },
    @{ Label = 'Off (SPU VM)';         Value = 'off' }
)
$anisoChoice = Read-Choice -Title "4. Anisotropic Filtering:" -DefaultIndex 4 -Options @(
    @{ Label = 'Off (0x)'; Value = 0  },
    @{ Label = '2x';       Value = 2  },
    @{ Label = '4x';       Value = 4  },
    @{ Label = '8x';       Value = 8  },
    @{ Label = '16x';      Value = 16 }
)
Write-Host ""
Write-Host "5. Recording Duration per Resolution:" -ForegroundColor Cyan
$durationSec = Read-IntPrompt -Prompt "Seconds to record in-match (starts at ~96s)" -DefaultValue 30 -Min 10 -Max 300

$sweepStamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$sweepDir = Join-Path $benchRoot ("sweep_{0}" -f $sweepStamp)

Write-Host ""
Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "  Automated Multi-Resolution Sweep Summary" -ForegroundColor Cyan
Write-Host "========================================================" -ForegroundColor Cyan
Write-Host ("  CPU         : {0}" -f $cpuName)
Write-Host ("  GPU         : {0}" -f $gpuName)
Write-Host ("  Scene       : Exhibition (Royals vs. Giants, CPU vs. CPU, AT&T Park)" )
Write-Host ("  Resolutions : {0}" -f ($selectedResValues -join ', '))
Write-Host ("  Window      : Windowed (required for automated capture)")
Write-Host ("  FPS Mode    : {0}" -f $fpsChoice.Label)
Write-Host ("  Edge HLE    : {0}" -f $edgeChoice.Label)
Write-Host ("  Aniso       : {0}" -f $anisoChoice.Label)
Write-Host ("  Duration    : {0}s per resolution (+ 1 preview.png after)" -f $durationSec)
Write-Host ("  Data Dir    : shared (_sweep_data reused to avoid cache/AV churn)")
Write-Host ("  Overhead    : ZERO during FPS window (PAD_FILE used only during menus)")
Write-Host "========================================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Close heavy background apps and do not touch keyboard/mouse during the sweep (~96s per resolution)." -ForegroundColor Yellow

$confirm = Read-Host "Press Enter to start sweep (or type Q to cancel)"
if ($confirm -match '^[qQ]$') {
    Write-Host "Sweep cancelled." -ForegroundColor Yellow
    exit 0
}

New-Item -ItemType Directory -Path $sweepDir -Force | Out-Null
$sharedDataDir = Join-Path $benchRoot '_sweep_data'
New-Item -ItemType Directory -Path $sharedDataDir -Force | Out-Null
$navActions = @{
    14 = '4000'; 18 = '0008'; 24 = '4000'; 28 = '0008'; 31 = '4000'; 34 = '4000';
    38 = '0008'; 41 = '4000'; 44 = '4000'; 47 = '4000'; 50 = '0080'; 52 = '4000';
    54 = '4000'; 56 = '4000'; 58 = '0008'; 60 = '4000'; 62 = '0040'; 64 = '0020';
    66 = '4000'; 80 = '4000'; 83 = '4000'; 86 = '4000'; 89 = '4000'
}
$sweepStartSec = 96
$sweepResults = New-Object System.Collections.Generic.List[object]

foreach ($resVal in $selectedResValues) {
    $resMeta = $allResOptions | Where-Object { $_.Value -eq $resVal } | Select-Object -First 1
    $resOutDir = Join-Path $sweepDir $resVal
    $padPath = Join-Path $resOutDir 'pad.txt'
    New-Item -ItemType Directory -Path $resOutDir -Force | Out-Null
    Set-Content -LiteralPath $padPath -Value '' -Encoding ascii

    # Clear only user savedata between runs so menu navigation stays identical while
    # keeping staged BCUS00236_R/UserYells/dev_hdd1 caches warm (avoids AV rescan spikes).
    $sharedHomeDir = Join-Path $sharedDataDir 'gamedata\dev_hdd0\home'
    if (Test-Path -LiteralPath $sharedHomeDir) {
        Remove-Item -LiteralPath $sharedHomeDir -Recurse -Force -ErrorAction SilentlyContinue
    }

    Write-Host ""
    Write-Host ("--- Running {0} ---" -f $resMeta.Label) -ForegroundColor Cyan

    $argList = @(
        "--game `"$gamePath`"",
        "--eboot `"$ebootPath`"",
        "--data `"$sharedDataDir`"",
        "--resolution=$resVal",
        '--windowed',
        "--aniso=$($anisoChoice.Value)",
        "--edge-hle=$($edgeChoice.Value)"
    )
    if ($fpsChoice.Unlock) { $argList += '--unlock-fps' }
    elseif ($fpsChoice.NoVsync) { $argList += '--vsync=off --flip-pacing=adaptive' }

    $gameProc = Start-CleanGameProcess -ExePath $exePath -ArgString ($argList -join ' ') -WorkDir $root -ExtraEnv @{
        PS3_MUTE = '1'
        PAD_FILE = $padPath
    }

    $hwnd = [IntPtr]::Zero
    $navSw = [System.Diagnostics.Stopwatch]::StartNew()
    foreach ($t in ($navActions.Keys | Sort-Object)) {
        while (-not $gameProc.HasExited -and $navSw.Elapsed.TotalSeconds -lt $t) {
            if ($hwnd -eq [IntPtr]::Zero) { $hwnd = [MlbBenchWin32]::FindD3D12Window([uint32]$gameProc.Id) }
            Start-Sleep -Milliseconds 100
        }
        if ($gameProc.HasExited) { break }
        Set-Content -LiteralPath $padPath -Value ("0x{0} 5" -f $navActions[$t]) -Encoding ascii
    }

    while (-not $gameProc.HasExited -and $navSw.Elapsed.TotalSeconds -lt $sweepStartSec) {
        if ($hwnd -eq [IntPtr]::Zero) { $hwnd = [MlbBenchWin32]::FindD3D12Window([uint32]$gameProc.Id) }
        Start-Sleep -Milliseconds 100
    }

    $samples = New-Object System.Collections.Generic.List[object]
    $shotSaved = $false
    if (-not $gameProc.HasExited) {
        Write-Host ("  Recording {0}s of FPS at {1}..." -f $durationSec, $resMeta.Label) -ForegroundColor Yellow
        $recSw = [System.Diagnostics.Stopwatch]::StartNew()
        $nextSampleMs = 1000
        while (-not $gameProc.HasExited -and $recSw.Elapsed.TotalSeconds -lt $durationSec) {
            Start-Sleep -Milliseconds 100
            if ($recSw.ElapsedMilliseconds -ge $nextSampleMs) {
                if ($hwnd -eq [IntPtr]::Zero) { $hwnd = [MlbBenchWin32]::FindD3D12Window([uint32]$gameProc.Id) }
                $title = [MlbBenchWin32]::ReadTitle($hwnd)
                $m = $titleRegex.Match($title)
                if ($m.Success) {
                    $samples.Add([pscustomobject]@{
                        second     = [int][math]::Round($recSw.Elapsed.TotalSeconds)
                        fps        = [double]::Parse($m.Groups[1].Value, [Globalization.CultureInfo]::InvariantCulture)
                        frame_ms   = [double]::Parse($m.Groups[2].Value, [Globalization.CultureInfo]::InvariantCulture)
                        draws      = [int]$m.Groups[3].Value
                        resolution = $m.Groups[4].Value
                    })
                }
                $nextSampleMs += 1000
            }
        }
        $recSw.Stop()

        if (-not $gameProc.HasExited -and $hwnd -ne [IntPtr]::Zero) {
            $shotSaved = [MlbBenchWin32]::CaptureWindowPng($hwnd, (Join-Path $resOutDir 'preview.png'))
        }
        try {
            $gameProc.Kill()
            $gameProc.WaitForExit(5000) | Out-Null
        } catch {}
        Start-Sleep -Seconds 3
    }

    if ($samples.Count -gt 0) {
        $resObj = Save-RunResult -OutDir $resOutDir -Samples $samples `
            -CpuName $cpuName -GpuName $gpuName -ModeLabel 'Exhibition (Play Now)' -SceneLabel 'CPU vs. CPU (AT&T Park)' `
            -FpsModeLabel $fpsChoice.Label -ResLabel $resMeta.Label -WinLabel 'Windowed' `
            -EdgeLabel $edgeChoice.Label -AnisoLabel $anisoChoice.Label -UseOnline $false `
            -AbortedEarly $false -ScreenshotSaved $shotSaved
        $sweepResults.Add($resObj)
        Write-Host ("  Done: Avg {0:F2} FPS ({1:F2} ms) | Med {2:F2} | Shot: {3}" -f $resObj.AvgFps, $resObj.AvgMs, $resObj.MedFps, $resObj.Screenshot) -ForegroundColor Green
    } else {
        Write-Host ("  FAILED: No FPS samples captured for {0}." -f $resMeta.Label) -ForegroundColor Red
    }
}

Write-Host ""
Write-Host "========================================================" -ForegroundColor Green
Write-Host "  Multi-Resolution Sweep Summary" -ForegroundColor Green
Write-Host "========================================================" -ForegroundColor Green
$sLines = New-Object System.Collections.Generic.List[string]
$sLines.Add("MLB 15 Recomp - Automated Multi-Resolution Sweep")
$sLines.Add("CPU: $cpuName")
$sLines.Add("GPU: $gpuName")
$sLines.Add("Scene: Exhibition (Royals vs. Giants, CPU vs. CPU, AT&T Park)")
$sLines.Add("FPS Mode: $($fpsChoice.Label) | Edge HLE: $($edgeChoice.Label) | Aniso: $($anisoChoice.Label) | Duration: ${durationSec}s")
$sLines.Add("")
$sLines.Add("| Game Mode | Scene | FPS Mode | Resolution | Average FPS |")
$sLines.Add("| --- | --- | --- | --- | ---: |")
foreach ($r in $sweepResults) { $sLines.Add($r.ReadmeRow) }
foreach ($l in $sLines) { Write-Host ("  {0}" -f $l) }
$sweepSummaryPath = Join-Path $sweepDir 'sweep_summary.txt'
$sLines | Set-Content -LiteralPath $sweepSummaryPath -Encoding utf8
Write-Host ""
Write-Host ("  Saved to: {0}" -f $sweepSummaryPath) -ForegroundColor Cyan
Write-Host "========================================================" -ForegroundColor Green
