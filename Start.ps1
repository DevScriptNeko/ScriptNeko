param(
    [string]$DataDir,
    [ValidateSet('local', 'team')][string]$Profile = 'local',
    [string]$BindHost = '127.0.0.1',
    [int]$Port = 20134,
    [switch]$NoBrowser
)
$ErrorActionPreference = 'Stop'
$pythonExe = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $pythonExe)) { & (Join-Path $PSScriptRoot 'Install.ps1') }
# Check the interpreter before application imports, bootstrap or .pth hooks.
& $pythonExe -I -S (Join-Path $PSScriptRoot 'src/scriptneko/platform_requirements.py')
if ($LASTEXITCODE -ne 0) { throw 'Unsupported Python runtime. Run Install.ps1 to rebuild the locked environment before starting ScriptNeko.' }
$env:PYTHONIOENCODING = 'utf-8'
$OutputEncoding = [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding
# Resolve once in Python, then pin the same absolute path for both processes.
$pathArgs = @('--print-data-dir')
if ($PSBoundParameters.ContainsKey('DataDir')) {
    if ([string]::IsNullOrWhiteSpace($DataDir)) { throw 'Data directory must not be empty.' }
    $pathArgs += @('--data-dir', $DataDir)
}
$DataDir = & $pythonExe (Join-Path $PSScriptRoot 'app.py') @pathArgs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$startArgs = @('--data-dir', $DataDir, '--profile', $Profile, '--host', $BindHost, '--port', $Port)
if ($NoBrowser) { $startArgs += '--no-browser' }
& $pythonExe (Join-Path $PSScriptRoot 'app.py') @startArgs
exit $LASTEXITCODE
