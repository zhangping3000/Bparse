$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$ffmpegDir = Get-ChildItem -Directory -Filter "ffmpeg-*" |
    Sort-Object Name -Descending |
    Select-Object -First 1
if (-not $ffmpegDir) {
    throw "No ffmpeg-* directory found. Prepare the FFmpeg binaries first."
}

$ffmpeg = Join-Path $ffmpegDir.FullName "bin\ffmpeg.exe"
$ffprobe = Join-Path $ffmpegDir.FullName "bin\ffprobe.exe"
if (-not (Test-Path $ffmpeg) -or -not (Test-Path $ffprobe)) {
    throw "ffmpeg.exe or ffprobe.exe is missing."
}
$assetsDir = Join-Path $root "assets"
$icon = Join-Path $assetsDir "bparse.ico"
if (-not (Test-Path $icon)) {
    throw "assets\bparse.ico is missing."
}

# 直接调用 python.exe，避免部分环境里的 python.cmd 包装器吞掉真实退出码。
$pythonExe = (Get-Command python.exe -ErrorAction Stop | Select-Object -First 1).Source

$pyInstallerArgs = @(
    "-m", "PyInstaller",
    "--noconfirm", "--clean", "--onefile", "--windowed",
    "--name", "Bparse",
    "--icon", $icon,
    "--add-data", "$assetsDir;assets",
    "--add-binary", "$ffmpeg;.",
    "--add-binary", "$ffprobe;.",
    "bparse_gui.py"
)

& $pythonExe @pyInstallerArgs
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE"
}

$exe = Join-Path $root "dist\Bparse.exe"
if (-not (Test-Path $exe)) {
    throw "Build finished but dist\Bparse.exe was not created."
}
Write-Host "Built: $exe"
