param(
    [string]$FFmpegDirectory,
    [string]$FFmpegNotice,
    [string]$LicenseDirectory,
    [string]$PublicKey,
    [string]$Iscc,
    [switch]$OnlineFFmpeg,
    [switch]$TestInstaller,
    [switch]$Development
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Create .venv and install requirements-build.txt first.' }
$env:PYINSTALLER_CONFIG_DIR = Join-Path $PSScriptRoot 'build\pyinstaller-cache'
if ($OnlineFFmpeg) {
    $env:MAGIC_FFMPEG_MODE = 'online'
} else {
    $env:MAGIC_FFMPEG_MODE = 'bundled'
    if (-not $FFmpegDirectory -or -not $FFmpegNotice) { throw 'Specify FFmpegDirectory and FFmpegNotice for local development builds.' }
    $env:MAGIC_FFMPEG_DIR = (Resolve-Path -LiteralPath $FFmpegDirectory).Path
    $env:MAGIC_FFMPEG_NOTICE = (Resolve-Path -LiteralPath $FFmpegNotice).Path
    foreach ($name in @('bin\ffmpeg.exe','bin\ffprobe.exe','LICENSE')) {
        if (-not (Test-Path -LiteralPath (Join-Path $env:MAGIC_FFMPEG_DIR $name))) { throw "FFmpeg distribution lacks $name" }
    }
}
if ($LicenseDirectory) {
    $env:MAGIC_LICENSE_DIR = (Resolve-Path -LiteralPath $LicenseDirectory).Path
    foreach ($name in @('LGPL-3.0-only.txt','GPL-3.0-only.txt')) {
        if (-not (Test-Path -LiteralPath (Join-Path $env:MAGIC_LICENSE_DIR $name))) { throw "Missing license: $name" }
    }
} elseif (-not $Development) {
    throw 'Specify LicenseDirectory with GNU LGPLv3 and GPLv3 license texts.'
} else {
    Remove-Item Env:MAGIC_LICENSE_DIR -ErrorAction SilentlyContinue
}
if ($PublicKey) {
    $env:MAGIC_UPDATE_PUBLIC_KEY = (Resolve-Path -LiteralPath $PublicKey).Path
    if ((Split-Path -Leaf $env:MAGIC_UPDATE_PUBLIC_KEY) -ne 'release_public_key.pem') { throw 'Expected filename release_public_key.pem.' }
    & $python -c "import os; from cryptography.hazmat.primitives import serialization; from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey; key=serialization.load_pem_public_key(open(os.environ['MAGIC_UPDATE_PUBLIC_KEY'],'rb').read()); assert isinstance(key, Ed25519PublicKey)"
    if ($LASTEXITCODE -ne 0) { throw 'An Ed25519 public key is required.' }
} elseif (-not $Development) { throw 'A trusted public key is mandatory for release builds.' }
else { Remove-Item Env:MAGIC_UPDATE_PUBLIC_KEY -ErrorAction SilentlyContinue }
& $python -m PyInstaller --noconfirm --clean MagicSvetLab.spec
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }
if ($Iscc) {
    if ($Development) { throw 'Development builds cannot produce a release installer.' }
    if (-not $OnlineFFmpeg) { throw 'The distributable installer must obtain verified FFmpeg from its upstream publisher.' }
    $arguments = @('/DOnlineFFmpeg')
    if ($TestInstaller) { $arguments += '/DTestBuild' }
    $arguments += (Join-Path $PSScriptRoot 'MagicSvetLab.iss')
    & $Iscc @arguments
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup failed.' }
}
