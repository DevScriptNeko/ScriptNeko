# SPDX-License-Identifier: GPL-3.0-only
param(
    [ValidateSet('server', 'desktop')][string]$Profile = 'desktop',
    [switch]$Gemini,
    [switch]$MCP,
    [switch]$GameAssets
)
$ErrorActionPreference = 'Stop'
$applicationInstaller = Join-Path $PSScriptRoot 'system/app/Install.ps1'
if (-not (Test-Path -LiteralPath $applicationInstaller -PathType Leaf)) {
    throw 'ScriptNeko application files are missing. Extract the entire ZIP before installing.'
}
& $applicationInstaller @PSBoundParameters
exit $LASTEXITCODE
