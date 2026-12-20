param(
    [ValidateSet('server', 'desktop')][string]$Profile = 'desktop',
    [switch]$Gemini,
    [switch]$MCP,
    [switch]$GameAssets
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$releaseRoot = $PSScriptRoot
$runtimeRoot = Join-Path $releaseRoot '.runtime'
New-Item -ItemType Directory -Force -Path $runtimeRoot | Out-Null
$arch = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
$assets = @{
    'X64' = @('uv-x86_64-pc-windows-msvc.zip', '088962f9e7b7bd9ea740c04c650b2a21c8928c345bd99ac24350dc924dba656c')
    'Arm64' = @('uv-aarch64-pc-windows-msvc.zip', 'cb54028b59aa87f11cf6dec293ce000420043a49a8aea522e822a671321f8932')
}
if (-not $assets.ContainsKey($arch)) { throw 'Supported Windows architectures: X64 and Arm64.' }
$asset = $assets[$arch]
$zipPath = Join-Path $runtimeRoot ('uv-0.13.0-' + $asset[0])
$uvRoot = Join-Path $runtimeRoot 'uv-0.13.0'
$downloadPath = $null
try {
    $archivePath = $zipPath
    if (-not (Test-Path -LiteralPath $zipPath)) {
        $downloadPath = Join-Path $runtimeRoot ('.uv-download-' + [guid]::NewGuid().ToString('N') + '.zip')
        $archivePath = $downloadPath
        Write-Output 'Downloading uv 0.13.0 (timeout: 120 seconds)...'
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -UseBasicParsing -Uri ('https://github.com/astral-sh/uv/releases/download/0.13.0/' + $asset[0]) -OutFile $downloadPath -TimeoutSec 120
    }
    $archiveStream = [System.IO.File]::OpenRead($archivePath)
    $archiveHasher = [System.Security.Cryptography.SHA256]::Create()
    try {
        $archiveHash = [System.BitConverter]::ToString($archiveHasher.ComputeHash($archiveStream)).Replace('-', '').ToLowerInvariant()
    } finally {
        $archiveStream.Dispose()
        $archiveHasher.Dispose()
    }
    if ($archiveHash -ne $asset[1]) {
        throw 'uv archive verification failed. Installation stopped.'
    }
    if ($downloadPath) {
        Move-Item -LiteralPath $downloadPath -Destination $zipPath
        $downloadPath = $null
    }
} finally {
    if ($downloadPath -and (Test-Path -LiteralPath $downloadPath)) {
        Remove-Item -LiteralPath $downloadPath -Force
    }
}
# Always extract from verified bytes; do not execute a previously replaced uv.exe.
Expand-Archive -LiteralPath $zipPath -DestinationPath $uvRoot -Force
$uvExe = Join-Path $uvRoot 'uv.exe'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $runtimeRoot 'python'
$env:UV_CACHE_DIR = Join-Path $runtimeRoot 'cache'
$env:UV_PROJECT_ENVIRONMENT = Join-Path $releaseRoot '.venv'
$env:UV_PYTHON_PREFERENCE = 'only-managed'
$env:PYTHONIOENCODING = 'utf-8'
Push-Location -LiteralPath $releaseRoot
try {
    $syncArgs = @('sync', '--locked', '--no-dev', '--python', '3.14.8', '--extra', $Profile)
    if ($Gemini) { $syncArgs += @('--extra', 'gemini') }
    if ($MCP) { $syncArgs += @('--extra', 'mcp') }
    if ($GameAssets) { $syncArgs += @('--extra', 'game-assets') }
    & $uvExe @syncArgs
    if ($LASTEXITCODE -ne 0) { throw 'Locked environment installation failed.' }
    if ($Profile -eq 'desktop') {
        & (Join-Path $releaseRoot '.venv/Scripts/python.exe') -I (Join-Path $releaseRoot 'tools/check_desktop_runtime.py')
        if ($LASTEXITCODE -ne 0) { throw 'This Python runtime cannot provide the desktop overlay.' }
    }
    Write-Output 'V3 installation complete. Run Start.ps1 (port 20134). Data: -DataDir, then SCRIPTNEKO_DATA_DIR, then LocalAppData/ScriptNekoV3/data. To upgrade, explicitly select a copied or restored data directory.'
} finally { Pop-Location }
