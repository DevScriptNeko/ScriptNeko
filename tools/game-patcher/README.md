# Standalone ScriptNeko patcher source

This archive contains the editable source corresponding to the ScriptNeko
patcher executable that supplied it. Original ScriptNeko code is GPL-3.0-only;
see `LICENSE`, `LICENSING.md` and `THIRD_PARTY_LICENSES.txt`. It contains no game
archive, translation payload, personal settings or application database.

## Obtain the source without a server

Open the patcher's **Info → Save patcher source**. Alternatively:

```powershell
.\ScriptNekoPatcher.exe --extract-source .\ScriptNekoPatcher-source.zip
```

The destination must be new. Saving the archive does not install a patch, read a
game directory or contact a server. The source also exists as a standard ZIP in
the public PyInstaller CArchive format: using the free PyInstaller
`pyi-archive_viewer ScriptNekoPatcher.exe`, choose `X` and extract the
`ScriptNekoPatcher-source.zip` entry under `scriptneko-source`. Copy the exact
entry name displayed by the viewer; Windows archives use backslashes.
This alternative works without
running the Windows program, including on Linux. No password or private key is
required. `SOURCE_MANIFEST.json` lists each source file's SHA-256 and build
versions; it does not claim to prove the distributor's identity.

## Run and modify

Extract this ZIP into a new folder. Use 64-bit Windows and CPython **3.14.8** with
Tkinter. From the extracted root:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r tools/game-patcher/requirements.txt
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
.\.venv\Scripts\python.exe tools/game_patcher_entry.py --verify PATH_TO_PATCH_EXE
.\.venv\Scripts\python.exe tools/build_game_patcher.py --output dist/patcher
```

The lock above pins all Windows PyInstaller build-tool dependencies. The build
records the interpreter and dependency versions in `SOURCE_MANIFEST.json`.
It checks the bundled OpenSSL, libffi and zlib-ng versions/DLLs against the
versioned vendor manifest. The original build used the Windows x86-64 Python
build described there. A different Python distribution may require reviewing
and updating those notices and DLL fingerprints first; do not disable the
checks. Compiler timestamps and paths may differ, so this is source
rebuildability rather than a byte-identical binary claim.

## Executable and window artwork

The installer uses the same `tools/launcher_assets/scriptneko.ico` and
`scriptneko-icon.png` as the main ScriptNeko executable. The supplied source
archive retains the original logo SVG, its display/mascot vector derivatives,
all shared renderer inputs, exact conversion helpers, `PROVENANCE.json`,
`docs/licenses/ASSETS.md` and `assets.json`. Their conditional GPL terms and
trademark limitations remain applicable. The separate web-header artwork is
not an installer icon input.

Rebuilding the patcher uses the included reviewed ICO/PNG directly and requires
only the Python toolchain above. To modify or independently recreate the
artwork, use Node **24.19.0**, pnpm **11.19.0**, the included `pnpm-lock.yaml`,
Playwright **1.63.0** with Chromium **153.0.8010.12**, and a Python interpreter
with Pillow **12.3.0** for the shared renderer's alpha-only mascot crop. Point
`SCRIPTNEKO_ASSET_PYTHON` at that interpreter if it is not `.venv/Scripts/python.exe`.
The image tools run only at build time; the installer uses Tk's existing image
support and adds no image library. From the extracted root:

```powershell
python -B tools/derive_brand_logo.py --check
python -B tools/derive_brand_logo.py --variant mascot --check
node tools/build_launcher_assets.cjs --check
```

Omit `--check` to regenerate a derivative after deliberately reviewing its
source and provenance. The original SVG is never overwritten. The shared
renderer also verifies its mascot output, which is why the source archive
retains that SVG/PNG even though the patcher displays only the icon.

The output is a generic patcher runtime. Translation deltas are separate data
inserted by ScriptNeko's package builder; they are not required to modify and
rebuild this program. The runtime has no signing key, activation requirement,
installation secret or network dependency. You can run your rebuilt executable
directly; replacing a local application's trusted runtime also requires
regenerating its matching `runtime.json` and source archive through this build.

Python, its standard libraries and the unmodified PyInstaller tools retain
their own licenses. The archive includes their applicable bundled notices.
PyInstaller's bootloader distribution exception is preserved. Source references:

- [CPython 3.14.8](https://github.com/python/cpython/tree/v3.14.8)
- [Pinned Windows Python build](https://github.com/astral-sh/python-build-standalone/tree/20261009)
- [PyInstaller 6.22.3](https://github.com/pyinstaller/pyinstaller/tree/v6.22.3)
- [GNU GPLv3 source definition and distribution](https://www.gnu.org/licenses/gpl-3.0.en.html)

Redistributing a modified executable requires supplying its corresponding
modified source and preserving the applicable notices. Do not present this
original archive as the source of a different build. Game content and
user-supplied extras remain separate rights questions.
