# Local packages for rewritten plugins

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

`tools/package_game_plugins.py` builds installable ZIPs only for this repository's new `vn_*` and `profile_*` packages. It neither publishes packages nor fetches URLs or executes plugin setup, providers or code. Utility plugins are excluded.

Run from the repository. The destination parent must exist; the destination itself must be new and outside `plugins`:

```powershell
New-Item -ItemType Directory -Path .artifacts/plugin-builds -Force
.venv/Scripts/python.exe tools/package_game_plugins.py --destination .artifacts/plugin-builds/review-001 --plugin vn_ponscripter --plugin profile_umineko_questions
```

Omitting all `--plugin` arguments selects every package in both namespaces. Each needs a root `plugin.json`, `README.md` and nonempty `LICENSE`. Allowed content comprises original `.py` and `.md` files, JSON declared as a manifest/bundle/catalog, and a root codec `requirements.txt`. Data profiles cannot include Python or requirements files. Hidden/private paths, assets, reference material, other data and binaries are rejected. Generated `__pycache__` directories are skipped without reading; symlinks, reparse points and hardlinked source files are rejected.

Limits: 64 packages; 256 files and depth 8 per package; 16 MiB per file; 32 MiB per package; 128 MiB per collection. Reads use the host's pinned local handles. Deterministic `ZIP_STORED` order, timestamps and regular-file modes avoid compressor-version differences.

Every ZIP passes the host's `inspect_archive` in private temporary storage before publication, including checks of exact bytes, license and canonical profile-catalog consistency. Existing destinations are never overwritten. `game-plugin-packages.json` is written last, recording IDs, versions, capabilities, SHA-256 and sizes for each ZIP/file. A private sibling staging directory is atomically published only after completion; failure removes staging rather than leaving a partial public result. A destination created during processing also causes failure. Windows uses no-replace rename; Linux requires `renameat2(RENAME_NOREPLACE)`. An unsupported operation or filesystem fails closed, without a replacement fallback.

Before any GitHub release, inspect the report's exact file list/content. Establish authorship, licenses/notices; an extension allowlist proves neither provenance nor absence of text secrets. Exclude game scripts/assets, unlicensed adaptations, keys/private data and material without redistribution rights; renaming extensions changes nothing. Check format/protection gates and exact edition scope in [Legal/source policy](LEGAL_AND_SOURCES.md) and package README. Synthetic/no-op/hash success proves neither game runtime nor rights to translations/images/patches. Keep codec/profile packages, versions, licenses and limitations separate. The report is local technical evidence, not permission for every use. Public distribution remains a separate decision; this tool grants no game-resource license/legal guarantee.
