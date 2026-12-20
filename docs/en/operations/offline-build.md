# Build the offline package

The cross-platform builder creates one ZIP with a runnable application projection,
its complete preferred-source archive, Windows and Linux x64 runtimes, and a
branded Windows launcher. Starting
this package does not install Python, uv, pip packages, or Node.js. AI providers,
online metadata and sharing still need their configured external services.

The bundled Linux target requires x86-64 and glibc 2.34 or newer. The exact ELF
version requirements in the bundled cryptography extension establish that floor.
Musl-based distributions and ARM need a different native runtime. Meeting the
glibc floor alone does not certify every distribution or desktop environment.

| Target | Start with | Output and check |
| --- | --- | --- |
| Windows x64 only | [Portable Windows runtime and versioned launcher](#build-a-windows-only-candidate) | `out/ScriptNeko-Windows-x64.zip`, clean Windows extraction and SHA-256 |
| Windows and Linux x64 | [Two locked production environments and a Windows launcher](#inputs) | `ScriptNeko-offline.zip`, [verify on both systems](#verification) |

Run the commands from the source root. The Windows examples use PowerShell. Use a shell on the Linux build host for its runtime. Keep release outputs outside the frozen source tree.

## Inputs

1. Prepare the application source and lockfile. The source manifest is an allowlist.
   Local databases, imported games, secrets and development caches are excluded.
   Build the illustrated website and its in-app help subset before freezing the source. In the separate
   documentation environment, run `python tools/build_manual_site.py` and
   `python tools/build_manual_site.py --profile user`. Repeat both with
   `--check` to detect stale files.
2. Export each runtime from a clean CPython 3.14.8 production environment
   with the desktop, server, MCP, Gemini and game-assets extras. See the
   [runtime export commands](#export-the-runtimes-and-launcher). `tools/offline_runtime.py` copies locked distribution RECORD
   files rather than copying a development virtual environment.
3. Build the Windows launcher with `tools/build_offline_launcher.py`. Its receipt
   binds the executable, logo/icon, splash source, notices and pinned build
   requirements. Normal startup shows a splash instead of a console; explicit
   diagnostics and recovery retain their console/output behavior.

### Export the runtimes and launcher

Build from clean, locked **production-only** environments with all selected
product extras. Never copy a development venv wholesale. `offline_runtime.py`
exports the base interpreter and installed dependency RECORD files, omitting the
editable project shim, base pip, base-interpreter tests and bytecode caches.
Selected dependency RECORD content, including any dependency test files, is
retained. Exact original license metadata and package native hashes remain included.

1. Use the CPython 3.14.8 builds from the Astral python-build-standalone
   20261009 release. For each target check the archive and SHA-256 in
   `tools/vendor/python-runtime/<target>/manifest.json`. Windows uses
   the full build’s installation. The Linux native binaries must match
   the recorded build IDs.
2. In a clean Windows production environment, run:

   ```powershell
   python tools/offline_runtime.py windows-runtime.zip --base-root path/to/official/python/install
   ```

3. In the actual clean Linux environment, run:

   ```sh
   python tools/offline_runtime.py linux-runtime.zip
   ```

4. On Windows, use the pinned build requirements in
   `tools/game-patcher/requirements.txt`, then build the branded Windows launcher:

   ```powershell
   python tools/build_offline_launcher.py launcher-build
   ```

### Assemble the two-platform ZIP

Copy `linux-runtime.zip` from the Linux host next to `windows-runtime.zip` and `launcher-build` on Windows. The example keeps the frozen tree in `frozen-source`. Use a new output path. The builder refuses an existing release file.

```powershell
python tools/build_offline_release.py ScriptNeko-offline.zip `
  --windows-runtime windows-runtime.zip `
  --linux-runtime linux-runtime.zip `
  --launcher launcher-build `
  --source-root frozen-source
```

Use `--include-stock-copy-patcher` if the release needs the optional
installers that rebuild specific games using the player’s original files.
The builder requires the matching installer resources and verification
records. Test the actual package against the intended game profiles.
The ability to import a game alone does not establish installer support.

Omit `--source-root` only when the current checkout is already frozen. The online
source builder, `tools/build_release.py`, remains a separate development path.

### Build a Windows-only candidate

For a Windows x64 candidate, prepare the Windows portable runtime and matching versioned launcher from the same source revision. From the repository root, supply a new ZIP path in an existing folder. Replace the sample input paths with your own.

```powershell
python -B tools/windows_local.py out/ScriptNeko-Windows-x64.zip build/portable.zip build/launcher-versioned
```

The tool checks a clean extraction and writes a sibling SHA-256 file. Add `--check-dir out/windows-check` to keep the extracted copy for a smoke test. Use a new directory. Check `pristine`, the file count and the reported hash before testing. The candidate is unsigned and stays local. This build has no Linux launcher or Linux runtime.

## Layout

The two-platform archive contains the following entries. A Windows-only archive omits `Start.sh` and the Linux runtime.

```text
ScriptNeko.exe
Start.sh
README.txt
SOURCE.txt
LICENSE
THIRD_PARTY_NOTICES.txt
RELEASE.json
system/app/
system/app/ScriptNeko-source.zip
system/app/docs/site/index.html
system/runtime/windows-x86_64/python.exe
system/runtime/linux-x86_64/bin/python3
system/launcher/Start.ps1
system/launcher/
```

Both platforms execute the same `system/app/tools/offline_boot.py`. The Linux
service can use the bundled `system/runtime/linux-x86_64/bin/python3` directly.
Data is stored outside the release tree according to the normal data-directory
configuration. Explicit launcher recovery supports password input. The optional
`system/launcher/Start.ps1` wrapper is for PowerShell automation; daily Windows use
needs only `ScriptNeko.exe`. Source-checkout launch scripts remain separate.

The runnable tree excludes application tests and internal documentation. Its
`docs/site/` contains the overview and the guides selected by
`docs/en/navigation.user.json`. It excludes developer downloads and raw
source reference pages. The source archive next to `app.py` contains the full
allowlisted source closure, including tests, full/developer documentation and
both manual profiles' editable inputs. Extract it to a fresh directory before
running development/build checks.

Offline format 4 records the installed inventory and full source-archive binding
separately. The verifier checks that every projected file matches its declared
archived source, including the deliberate handbook and README mappings.

## Provenance and notices

Inside the source archive, `tools/vendor/python-runtime/` contains the native build metadata, upstream
license texts and exact archive/native bindings. Runtime manifests pin every
distributed file. The builder checks these materials against the source snapshot,
the lockfile, the launcher receipt and the runtime ZIPs before publishing.

The optional Linux BerkeleyDB `_dbm` extension is omitted; ScriptNeko uses SQLite.
Legacy Linux terminal databases are also omitted to avoid case-colliding paths in
a ZIP extracted on Windows. Package license files and the full applicable native
runtime notices remain included. Read the vendor README for the specific upstream
builds and notice recovery. These records establish provenance; they do not
relicense dependencies or constitute a legal guarantee.

The GNU runtime source capsule (`tools/vendor/numpy-gnu-runtime/README.md` in the source archive)
also accompanies the application source. It contains the exact AlmaLinux GCC
source RPM, downstream build specification and patches for the identified Linux
NumPy runtime libraries. Its manifest records the binding to the original RPMs
and wheel-repaired libraries. Do not substitute a similarly named source archive
or treat this Linux evidence as provenance for the Windows OpenBLAS DLL.
The Windows review (`tools/vendor/numpy-gnu-runtime/windows-README.md` in the source archive)
records its separate verified publication, exact static components and eligible
combined-target-code route. The release ledger in `docs/licenses/` inside the source archive
pins the accepted material and both exact runtime manifests. Changed or missing
notices, source material, versions or runtime bytes require a refreshed review;
the builder refuses to silently inherit the previous result.

## Verification

```powershell
.\ScriptNeko.exe --runtime-info
.\ScriptNeko.exe --verify-package
.\ScriptNeko.exe --print-data-dir
```

```sh
sh Start.sh --runtime-info
sh Start.sh --verify-package
sh Start.sh --print-data-dir
```

The full verification option hashes the distribution and may take several minutes
on Windows. Normal startup does not perform that scan. Checks cover the manifest
and safe paths, not authenticity against an independently signed release.

Before distribution, test the exact final ZIP on both native runtimes under an
ordinary account, including a relocated Unicode path, first-run setup, password
recovery, a synthetic project edit/export and backup/upgrade/restore. Validate
the exact source, translations and dependencies supplied in the final ZIP.
