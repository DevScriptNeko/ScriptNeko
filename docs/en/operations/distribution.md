# One product, Windows and Linux

[Manual index](../README.md) · [Licensing](../reference/licenses.md)

## Two packaging paths, one application

| Package | Launch | Dependency installation |
|---|---|---|
| Offline bundled ZIP | `ScriptNeko.exe` on Windows; `sh Start.sh` on Linux | Already included; no startup download |
| Online source-bootstrap ZIP | `Install.ps1` / `Start.ps1`, or a locked Linux environment | Explicit installation step needs internet/cache |

Both compact packages execute the shared application under `system/app/`.
The optional flat source layout places the code at the archive root.
Choose the local or team profile at startup. A combined offline ZIP includes
native x64 runtimes for both Windows and Linux. A [Windows-only candidate](offline-build.md#build-a-windows-only-candidate)
ships just the Windows runtime. Look for the entry points below before following platform-specific instructions.

```text
ScriptNeko.exe                 Windows logo/splash launcher
Start.sh                      Linux entry point
README.txt / SOURCE.txt        Operation and source instructions
LICENSE / THIRD_PARTY_NOTICES.txt
system/app/                   Runnable application, resources and user handbook
system/app/ScriptNeko-source.zip  Complete preferred source and developer docs
system/runtime/windows-x86_64/python.exe
system/runtime/linux-x86_64/bin/python3
system/launcher/Start.ps1      Optional PowerShell automation wrapper
system/launcher/              Exact launcher build/notice receipt
RELEASE.json                  Installed/runtime hashes and source-archive binding
```

User databases, configuration, projects and downloaded plugins remain in the
selected data directory. The release builder excludes personal installation
data. Stop the application and [preserve downloaded plugins separately](backups-and-updates.md#what-to-keep-separately)
before changing installations. The first browser wizard and local password-recovery procedure are
shared by both packaging paths.

AI services, research, Cloudflare and repository downloads are optional network
features. The offline distribution removes the dependency installation step; it
does not make a remote model work without its server or API credentials.

## Start your copy

1. Extract the entire archive into a new folder. Keep `system/` next to the launcher.
2. **Windows x64** — double-click `ScriptNeko.exe`. **Linux x86-64** — check for `Start.sh` and the Linux runtime, then follow [Linux and team servers](server.md#start-the-offline-zip). If you only see `Install.ps1` and `Start.ps1`, follow the source package’s installation instructions.
3. Expect the setup page on a new installation or sign-in on an existing one. If the browser stays closed, use [launcher diagnostics](diagnostics.md#when-the-browser-does-not-open).

## Build the offline package

For a new release, [choose a build target](offline-build.md), then [export the runtimes and launcher](offline-build.md#export-the-runtimes-and-launcher) for a combined ZIP or follow the [Windows-only build](offline-build.md#build-a-windows-only-candidate). The online source package uses `tools/build_release.py`. Its `--layout source` option places editable files at the root.

## Integrity and acceptance

After extraction, run `ScriptNeko.exe --verify-package` or
`sh Start.sh --verify-package`. For dependency checks use `--runtime-info`.
Hashes detect changed bytes, not publisher identity or trust. The package must be
obtained from a trusted release channel; no signing guarantee is invented.

Acceptance results apply only to their recorded source and artifact fingerprints.
After freezing changed source, validate the exact final ZIP on both native
runtimes: Unicode extraction paths, selected extras, first setup, password
recovery, synthetic editing/export, backup/upgrade/restore and ordinary-user
Linux execution. Validate changes to source, artwork, documentation and package
layout against the exact final ZIP.

The bundled target is Windows x64 and Linux x86-64 with **glibc 2.34 or newer**.
Linux runtime compatibility also depends on the distribution and its system
libraries. Musl/Alpine, ARM, other desktop integrations and
arbitrary game branches require their own native runtime or acceptance. The Linux runtime omits the optional
Sleepycat-linked `_dbm` backend, which ScriptNeko does not use; SQLite remains the
application database. Legacy terminal-emulation catalogs are also omitted to
avoid case-colliding files when the common ZIP is extracted on Windows.

## Source and license material

The same ZIP carries the complete editable application, tests, developer and
security documentation, launcher/build sources, locks and retained dependency
source in `system/app/ScriptNeko-source.zip`, next to `app.py`. The runnable
projection has no `tests/` directory and includes only the selected user HTML
handbook plus the exact license originals needed by the patcher. Raw guide
Markdown, internal source material and the full manual stay archived.
Extract the source archive to a new directory for development or rebuilding.

Offline manifest format 4 separately binds installed files and the complete
preferred-source inventory. Verification checks the projection against archived
source and keeps the archive inside the application backup/restore closure.
Interpreter component notices and upstream metadata remain in the archived
`tools/vendor/python-runtime/` material and each runtime's `build-notices/`.
The Windows CPython license includes the Microsoft Distributable Code conditions;
those terms apply to its Microsoft code, not to ScriptNeko's original GPL code.

Preserving notices and source is a technical release gate, not a blanket legal
certificate or a license to redistribute game assets. Review the exact changed
material and any source obligations before a public binary release. A metadata
URL alone is not substituted for required Corresponding Source.

The machine-readable release review binds runtime manifests, required notices
and included source material. Review changed components before publishing;
`legal_guarantee: false` remains explicit.

The full local manual is generated from `docs/en/navigation.json` into
`docs/site/`. The explicit `--profile user` build uses `navigation.user.json`
and writes `docs/user-site/`, without developer downloads or inventory exports. Packaging maps its public outputs to `system/app/docs/site/` and omits
its private `build.json` marker. Build using
`python tools/build_manual_site.py` in the separate documentation environment;
serve the generated directory as static files. Its renderer is a separate development tool, not an application
startup dependency. The full manual and all editable guide sources remain in
the preferred-source archive.

Implementation: [offline builder](../../../tools/build_offline_release.py),
[runtime exporter](../../../tools/offline_runtime.py),
[offline verifier](../../../tools/offline_distribution.py),
[online source builder](../../../tools/build_release.py).
