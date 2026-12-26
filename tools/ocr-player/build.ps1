# SPDX-License-Identifier: GPL-3.0-only
[CmdletBinding()]
param(
    [string] $OutDir = (Join-Path $PSScriptRoot 'bin'),
    [string] $Csc,
    [string] $Sdk = '10.0.22621.0',
    [string] $Test
)
$ErrorActionPreference = 'Stop'
if (!$Csc) {
    $locator = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Microsoft Visual Studio\Installer\vswhere.exe'
    $Csc = & $locator -latest -products '*' -requires Microsoft.Component.MSBuild -find 'MSBuild\Current\Bin\Roslyn\csc.exe' | Select-Object -First 1
}
if (!$Csc -or !(Test-Path -LiteralPath $Csc)) { throw 'Set -Csc to the VS Roslyn csc.exe path.' }
$net = Join-Path $env:windir 'Microsoft.NET\Framework64\v4.0.30319'
$winmd = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) "Windows Kits\10\UnionMetadata\$Sdk\Windows.winmd"
if (!(Test-Path -LiteralPath $winmd)) { throw 'Install Windows SDK or specify the Windows SDK version with -Sdk.' }
$icon = Join-Path $PSScriptRoot '..\launcher_assets\scriptneko.ico'
$null = New-Item -ItemType Directory -Path $OutDir -Force
$opts = @('/nologo','/langversion:7.3','/codepage:65001','/deterministic+','/optimize+','/warnaserror+',
          '/platform:x64','/r:System.Drawing.dll','/r:System.Windows.Forms.dll','/r:System.Runtime.Serialization.dll',
          "/r:$net\System.Runtime.dll","/r:$net\System.Runtime.WindowsRuntime.dll","/r:$winmd",
          "/win32manifest:$PSScriptRoot\player.manifest","/win32icon:$icon")
$files = @('CaptionAppearance.cs','CaptionPanel.cs','CaptionPosition.cs','CaptionSurface.cs','CaptureOutline.cs','ChoiceReader.cs','LiveReader.cs','ModelStore.cs','ModelPanel.cs','AutoAreas.cs','GameSetup.cs','RecentLines.cs','Dialogue.cs','Editor.cs','Inline.cs','JapaneseText.cs','Playback.cs','Program.cs','QuickStart.cs','Regions.cs','RegionPanel.cs','ScreenReader.cs','SingleInstance.cs','TesseractReader.cs','Windows.cs') |
    ForEach-Object {Join-Path $PSScriptRoot $_}
$files += Join-Path $PSScriptRoot 'TesseractSetup.cs'
$files += Join-Path $PSScriptRoot 'SetupPanel.cs'
if ($Test) {
    if ($Test -notmatch '^[A-Za-z]+Test$') { throw 'Invalid test name' }
    $files += Join-Path $PSScriptRoot "tests\$Test.cs"
    $opts += @('/target:exe',"/main:ScriptNeko.Ocr.$Test","/out:$OutDir\$Test.exe")
} else {
    $opts += @('/target:winexe',"/out:$OutDir\ScriptNekoOCR.exe")
}
& $Csc @opts @files
if ($LASTEXITCODE -ne 0) { throw 'Compilation failed.' }
