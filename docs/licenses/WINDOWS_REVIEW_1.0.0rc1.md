# Windows x64 technical review for ScriptNeko 1.0.0rc1

The local release candidate includes its source in `system/app/ScriptNeko-source.zip`.
The corresponding machine-readable inventory is
[WINDOWS_DEPENDENCY_REVIEW_1.0.0rc1.json](WINDOWS_DEPENDENCY_REVIEW_1.0.0rc1.json).
It applies only to the Windows runtime identified below. The dual-platform ledger
remains historical and unchanged. This check covers evidence and integrity. It
does not establish ownership, certify legal compliance, clear public distribution
or grant rights to any game files. No Linux build or signature is claimed.

## Checked material

* The production environment uses CPython 3.14.8 x64 with all application extras.
  All 67 installed distributions match locked versions. The extra dependency
  `httpx2-jsfetch` in the all-platform selection is restricted to Emscripten.
  The runtime contains 5,854 files plus its manifest. Its 112 package license
  entries and 115 package native-file entries match actual bytes. Native
  interpreter build evidence remains under `tools/vendor/python-runtime/windows-x86_64/`.
* The 139 required Windows files from the earlier review retain their original
  digests. The 66 previously listed package versions are unchanged. The new
  Windows ledger also binds the new package, native binaries, notices, build
  inputs and exact runtime manifest. The prior review's Linux-only decisions
  are outside this scope.
* The new component is `siglus-ssu` 0.5.10. The lock lists the CPython 3.14 x64
  wheel under SHA-256 `e421113b3495af5a3001831bf5718c961dd9463a3ed51b4b8768c16fce510ce1`.
  The installed wheel metadata, license (Unlicense or 0BSD and Unicode-3.0),
  CycloneDX component list and `native_accel.cp314-win_amd64.pyd` are bound
  separately in the runtime inventory. The PE extension targets AMD64. Its
  imports include the bundled `python314.dll` and `vcruntime140.dll` plus
  Windows APIs. The 14 components in the native component list carry SPDX
  expressions, including the LLVM exception for target-lexicon. That metadata
  does not replace an independent review of downstream attribution obligations.
  Original package notices are retained under
  `Lib/site-packages/siglus_ssu-0.5.10.dist-info/`.
* The asset register changed after the historical review. Each of its 21
  entries matches the listed path, byte length and digest. This includes
  `appearance/neko/nekogif4.gif`. For records of provenance and limitations
  see [assets.json](assets.json) and [ASSETS.md](ASSETS.md).
* All commands below operate on local files. The application executable is
  unsigned. Verify the origin of the ZIP separately from its file hashes.
  No publisher certificate or private key is included.

## Rebuilding from the supplied source

Extract the source into a short, clean directory. Use Windows x64 and a local
copy of uv 0.13.15. Prepare two CPython 3.14.8 x64 interpreters matching the
runtime and launcher build records. The production interpreter uses the full
python-build-standalone 20261009 build and the launcher uses the
install_only_stripped build pinned by the Windows build tooling. Set
`$runtimePython` and `$launcherPython` to their respective executable paths.
Use an offline cache with the locked wheels if building without internet.
Run from the root of the extracted source in PowerShell, with a new sibling
output directory and no existing destination ZIP.

```powershell
$env:UV_PROJECT_ENVIRONMENT = (Join-Path $PWD '..\build\prod')
uv sync --locked --all-extras --no-dev --no-install-project --python $runtimePython
& ..\build\prod\Scripts\python.exe -B tools\offline_runtime.py --windows-portable ..\build\portable.zip
uv venv --python $launcherPython ..\build\launcher-env
uv pip install --python ..\build\launcher-env\Scripts\python.exe -r tools\game-patcher\requirements.txt
& ..\build\launcher-env\Scripts\python.exe -B tools\build_offline_launcher.py ..\build\launcher
& ..\build\prod\Scripts\python.exe -B tools\windows_local.py ..\build\ScriptNeko-1.0.0rc1-Windows-x64.zip ..\build\portable.zip ..\build\launcher --check-dir ..\build\verified
& ..\build\verified\ScriptNeko.exe --verify-package
```

The Windows-only export excludes the hashes of 20 console wrappers already
omitted from the portable package. Their generated shebangs depend on the
temporary virtual environment. Installed wheel records retain all other
entries. The original build environment is unchanged. Two exports from
separate virtual environment paths produced identical runtime ZIP files.

* Runtime ZIP SHA-256 is `f34699a90bd11a5523e457340fba091928ce0c07b21025d5b1edb1d9dd019992`.
* Runtime manifest SHA-256 is `e6bcc99a4bd6fb0e23f8fbb275cb870e9e379830d7840cb74ed4ded211bf2f17`.

The launcher build embeds the version from `pyproject.toml` and checks the
frozen resource. A fresh PyInstaller build can change EXE and package hashes.
The builder requires the launcher receipt and verifies the extracted package
before retaining the requested ZIP and SHA-256 file. A changed runtime needs a
new review of the affected files and dependencies.
