param(
    [Parameter(Mandatory = $true)]
    [string]$Version,
    [string]$BuildDir = "build",
    [string]$LauncherBuildDir = "build_launcher",
    [string]$DistRoot = "dist"
)

$ErrorActionPreference = "Stop"

$pkgName = "MLB15Recomp-$Version-win64"
$pkgDir  = Join-Path $DistRoot $pkgName
$zipPath = Join-Path $DistRoot "$pkgName.zip"

$recompExe = Join-Path $BuildDir "MLB15Recomp.exe"
if (-not (Test-Path $recompExe)) {
    throw "Missing $recompExe. Build the main project first."
}

if (Test-Path $pkgDir) { Remove-Item -Recurse -Force $pkgDir }
if (Test-Path $zipPath) { Remove-Item -Force $zipPath }

New-Item -ItemType Directory -Force (Join-Path $pkgDir "gamedata\trophies") | Out-Null
New-Item -ItemType Directory -Force (Join-Path $pkgDir "vfs\dev_hdd0") | Out-Null
New-Item -ItemType Directory -Force (Join-Path $pkgDir "vfs\dev_hdd1") | Out-Null
New-Item -ItemType Directory -Force (Join-Path $pkgDir "vfs\game") | Out-Null

Copy-Item $recompExe $pkgDir -Force
$launcherExe = Join-Path $LauncherBuildDir "MLB15Launcher.exe"
if (Test-Path $launcherExe) {
    Copy-Item $launcherExe $pkgDir -Force
}

Copy-Item "recomplauncher.json", "LICENSE", "README.md", "RELEASE_NOTES.md", "THIRD_PARTY_NOTICES.md" $pkgDir -Force
Copy-Item "Play_MLB15*.bat" $pkgDir -Force

python -c @"
import os, sys, zipfile
root, zip_path = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    for cur, dirs, files in os.walk(root):
        rel_dir = os.path.relpath(cur, root)
        if not dirs and not files and rel_dir != '.':
            zf.writestr(zipfile.ZipInfo(rel_dir.replace('\\', '/') + '/'), '')
        for f in sorted(files):
            fp = os.path.join(cur, f)
            zf.write(fp, os.path.relpath(fp, root).replace('\\', '/'))
print(f'Packaged {zip_path} ({os.path.getsize(zip_path)} bytes)')
"@ $pkgDir $zipPath
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
