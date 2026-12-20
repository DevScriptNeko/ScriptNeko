# SPDX-License-Identifier: GPL-3.0-only
param(
    [string]$DataDir,
    [ValidateSet('local', 'team')][string]$Profile = 'local',
    [string]$BindHost = '127.0.0.1',
    [int]$Port = 20134
)
$ErrorActionPreference = 'Stop'
$applicationLauncher = Join-Path $PSScriptRoot 'system/app/Start.ps1'
if (-not (Test-Path -LiteralPath $applicationLauncher -PathType Leaf)) {
    throw 'ScriptNeko application files are missing. Extract the entire ZIP before starting.'
}
& $applicationLauncher @PSBoundParameters
exit $LASTEXITCODE
