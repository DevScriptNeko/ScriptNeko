# Third-party components

Original ScriptNeko source is GPL-3.0-only, subject to the boundaries in
[LICENSING](../LICENSING.md). This inventory describes the current source tree;
it includes scoped materials for the offline build, not blanket legal clearance.
Preserve original
licenses, attribution and required notices when redistributing dependencies.

## Files already included

| Component | Current files | Terms and evidence |
| --- | --- | --- |
| Socket.IO client 4.8.4 | `static/socket.io.min.js`, `static/socket.io.esm.min.js` | [MIT](licenses/socket.io-client-4.8.4.md) |
| Papa Parse 5.7.0 | `static/papaparse.min.js` | [MIT](licenses/papaparse-5.7.0.md) |
| js-sha256 1.0.0 | `static/sha256.min.js` | [MIT](licenses/js-sha256-1.0.0.md) |
| Inter variable font | `appearance/neko/InterVariable.woff2` | [SIL OFL 1.1](../appearance/neko/Inter-LICENSE.txt); font and notice byte-identical to [pinned upstream](licenses/ASSETS.md) |
| Translation language catalogue | `static/data/translation-languages.json` | CC0-1.0 per source package; [provenance and reproduction](development/LANGUAGES.md) |
| Reduced VNDB factual test snapshots | `tests/fixtures/vndb/*.json` | [ODbL/DbCL provenance](../tests/fixtures/vndb/README.md); no image bytes or nonempty descriptions; separate from the GPL code |
| Standalone Windows patcher | `static/runtime/game-patcher/` | ScriptNeko GPL plus Python, Tcl/Tk, PyInstaller bootloader exception, OpenSSL, libffi and zlib-ng notices; exact build receipt and combined notice live beside the EXE |
| ScriptNeko OCR recorder and player | `static/runtime/ocr-player/` | GPL-3.0-only executable with corresponding source, [build instructions](../tools/ocr-player/README.md) and icon provenance. The optional Tesseract executable and installer are supplied separately. |
| Japanese OCR data | `static/runtime/ocr-player/tessdata/` | Unmodified horizontal and vertical Japanese models from [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast/tree/87416418657359cb625c412a48b6e1d6d41c29bd). Preserve the [Apache-2.0 license](../static/runtime/ocr-player/tessdata/LICENSE) and [notice](../static/runtime/ocr-player/tessdata/NOTICE) in both the recorder and subtitle packages. |
| Optional Unity Crunch helper source | `tools/native_crunch_bridge.cpp`, `tools/scriptneko_crunch_blocks.inl`, `tools/vendor/native-crunch/` | ScriptNeko GPL bridge and pinned Unity Crunch commit `8708900eca8ec609d279270e72936258f81ddfb7` under retained ZLIB notice; [source capsule](../tools/vendor/native-crunch/README.md) and [helper limits](../plugins/engines/vn_unity_container/native/README.md). Source only; no public DLL approval. |
| Native offline Python runtimes | `tools/vendor/python-runtime/` and each runtime's `build-notices/` | Exact upstream metadata, notices and binary bindings; [scope and reproduction](../tools/vendor/python-runtime/README.md) |
| Muv-Luv tools | `plugins/engines/vn_rugp/` | [GPL-3.0-only plugin](../plugins/engines/vn_rugp/LICENSE) with image modules adapted from [AgeReVerse](https://github.com/RepressedAlliance/AgeReVerse/tree/a632c8ede6a54991fa34ed200a1cf19d206a36bc/rUGP). Retain the [MIT notice for Yi Shen and contributors](../plugins/engines/vn_rugp/REFERENCE-MIT.txt). |
| Linux NumPy GNU compiler runtimes | `tools/vendor/numpy-gnu-runtime/` | Identified AlmaLinux GCC source RPM, full sources, downstream patches, spec and applicable GPL/LGPL notices; [platform-specific evidence](../tools/vendor/numpy-gnu-runtime/README.md) |
| Original independent game codecs and profiles with component `LICENSE` | Active `plugins/engines/`, `plugins/resources/`, `plugins/games/` and synthetic game-plugin examples | Existing MIT component exceptions retained; each component's README and format-facts documents qualify its scope |

Run `node tools/vendor_assets.cjs --check` after installing the locked JavaScript
dependencies to compare the four browser distributions and their notices byte
for byte. Historical notice copies for older browser versions in `docs/licenses`
do not identify the files shipped by the current release.

Artwork and logos need an owner/provenance record before public distribution.
The four first-party PNG copies now have a dated owner statement and exact-byte
records in the [asset register](licenses/ASSETS.md). This resolves the missing
origin record; it does not establish exclusive AI copyright or override another
party's rights. Changed or unlisted assets require their own review.

## Python and JavaScript dependencies

The optional game-assets dependencies include
[SiglusSceneScriptUtility 0.5.10](https://pypi.org/project/siglus-ssu/0.5.10/).
The Siglus scene plugin uses its in-memory file-format functions. The package
offers Unlicense or 0BSD for the code and Unicode-3.0 for its Unicode tables.
Retain the license supplied in the distribution when shipping its wheels.
[Upstream notices](https://github.com/Jirehlov/SiglusSceneScriptUtility/blob/main/LICENSE).

`pyproject.toml` declares supported dependency ranges and optional features.
`uv.lock` pins resolved versions and distribution hashes. `requirements.txt` is
a generated installation export; it is not a license inventory. Node development
and browser-build dependencies are pinned by `package.json` and `pnpm-lock.yaml`.

The current installed-environment inventory is generated by
[`tools/license_audit.py`](../tools/license_audit.py). It reads distribution
metadata, full license/notice files and their hashes, and reports installed/locked
version differences. Locked packages not present locally remain explicitly
unreviewed. Development tools are not automatically redistributed with the app.
The [dated dependency table](licenses/DEPENDENCY_INVENTORY_2026-10-23.md) provides
the concise package/version/declared-terms index, including native-file counts.

Common direct dependencies use MIT, BSD, Apache-2.0 or similarly permissive terms.
That observation is not permission to discard bundled subcomponent licenses:
Pillow, NumPy, cryptography, llvmlite and other native wheels may contain
additional native libraries and notices. Audit the actual selected platform
artifacts, including those pulled by optional extras. The current Linux NumPy
wheel separately ships `libgfortran` (GPL-3.0-or-later WITH GCC-exception-3.1)
and `libquadmath` (LGPL-2.1-or-later). Windows instead declares static GCC runtime
code inside OpenBLAS. A BSD label for NumPy does not replace those terms; the
GNU source capsule records the exact Linux source chain and separate Windows
findings. Keep each platform's evidence and outstanding limits distinct.

The removed UnityPy optional dependency had brought `fmod_toolkit` and a
proprietary FMOD DLL into the old development environment. They are outside the
current lock selection and must not be copied into the offline product. The
development-only `xlwt` 1.3.0 tool also has [composite terms](licenses/xlwt-1.3.0.md),
including advertising-clause BSD and LGPL portions; its generic `BSD` package
label must not be read as GPL-compatible BSD-3-only. Keep development tools
separate from distributed application dependencies.

**Resolved on 2026-10-23:** XLS reading now uses ScriptNeko's independent BIFF8
reader and preserving writer. `xlrd` 2.0.2 and `xlwt` are development-only
oracles/fixture tools, excluded from production dependency selection. The
[xlrd notice](licenses/xlrd-2.0.2.md) retains its original advertising-clause
terms; no foreign conditions were removed and no linking permission was assumed.
See [remediation results](development/GPL_RELEASE_REMEDIATION_RESULTS.md) for
tests and reader limits.

Retained SDK notices: [MCP 2.2.0 MIT](licenses/mcp-2.2.0.md) and
[a2wsgi 1.10.10 Apache-2.0](licenses/a2wsgi-1.10.10.md). Their presence does not
clear every transitive dependency or a different installed version.

## Documentation build tool

The static HTML handbook uses Mistune 3.4.0 under BSD-3-Clause solely during
generation. Its exact notice, primary-source provenance and hashed requirements
are retained in `tools/manual-site/`. It is not part of `pyproject.toml`,
`uv.lock` or either application runtime. Generated pages use local first-party
assets and browser code; no CDN or runtime renderer download is required. See
[the HTML build guide](development/HTML_MANUAL.md).

## Downloaded tools and platform runtimes

- The development `Install.ps1` downloads pinned uv and a managed Python
  runtime. This source-bootstrap path remains distinct from the offline product.
- The offline builder supplies one application source tree and native Windows
  and Linux x64 runtimes. Startup installs no dependencies. Exact native build
  metadata, notices and retained source material accompany the package; see
  [the offline build guide](en/operations/offline-build.md). Review the exact
  final ZIP and matching acceptance receipts, including optional extras.
  The [Python](https://docs.python.org/3/license.html) and
  [python-build-standalone](https://github.com/astral-sh/python-build-standalone)
  terms remain applicable; the ScriptNeko license does not replace them.
- Cloudflare Quick Tunnel downloads `cloudflared` only on the user's request.
  It is a separate executable with its own [upstream notices](https://github.com/cloudflare/cloudflared).
  Do not describe it as included in the source ZIP or licensed by ScriptNeko.
- Optional translation and image APIs remain external services, subject to
  their own provider terms. Their credentials and users' game content are not
  part of the source release.
- VNDB's [Kana API terms](https://api.vndb.org/kana) describe free noncommercial
  service use. GPL permission for commercial use of ScriptNeko does not override
  an external service's usage terms or grant rights to fetched artwork.
- Madman's optional research uses VNDB or a bounded English Wikipedia metadata
  lookup. Recorded research preserves source attribution and license metadata;
  fetched material does not acquire the application's GPL terms automatically.
  Review its recorded terms before redistributing research or derived project
  content. Selected text and images sent to AI services remain subject to your
  approved provider's terms and the rights in that content. See [Madman scope](en/features/madman.md).
- Windows system fonts, Chrome, Steam, GOG, Epic, LunaTranslator and game
  executables are not supplied by ScriptNeko merely because it integrates with
  them. Do not copy them into a release without a separate rights review.

## Independent format support

Current game plugins distinguish their independent implementation from primary
sources consulted for format facts. A reference project's license does not
license the game itself. Preserve each component's exact edition limits,
provenance and unresolved technical/protection gates. See the
[new-plugin standard](development/NEW_GAME_PLUGIN_STANDARD.md) and the
[rewrite source gates](development/game-plugin-rewrite/GRY3_SOURCE_GATES.md).

Archived implementations under `reference/` are excluded from releases. Older
developer reports may mention those paths; they are historical evidence, not a
current vendored-code inventory. Never restore an archived implementation into
the package without reviewing its original license and provenance.

## Distribution gate

The default compact source-bootstrap and offline packages include complete
application sources and build material in `system/app/ScriptNeko-source.zip`,
alongside the runnable application. Developer reports and tests stay in that
archive. A flat `--layout source` build retains the full source tree directly.
[`SOURCE.txt`](../SOURCE.txt) explains source delivery. The three browser
distributions also have [pinned full upstream sources and build material](../tools/vendor/browser-sources/README.md).
The patcher embeds its exact source/build ZIP, extractable from **Info → Save
source** or `--extract-source OUTPUT.zip` without a game or network connection.
A public source URL is unnecessary when the required source travels with the
package and remains available to its recipients.

Before a release, freeze the file ledger, review new authorship/assets,
collect notices from the exact native dependencies, and provide complete
Corresponding Source for GPL-covered binaries. A successful allowlist scan or
package checksum does not prove legal compliance. The [dated audit](development/LICENSING_AUDIT_2026-10-23.md)
preserves the original findings and their resolutions; the
[follow-up results](development/GPL_RELEASE_REMEDIATION_RESULTS.md) distinguish
implemented source delivery from acceptance of a particular offline runtime
bundle. A receipt for one checkpoint does not validate later replacements.

The [26 October closeout](development/WINDOWS_RELEASE_AND_HTML_DOCS_2026-10-26_RESULTS.md)
resolves the identified Windows publication, static GCC identity and winpthreads
notice gaps for the exact reviewed DLL. The verified Rtools payload and code
matches replace earlier candidate-only version evidence. Windows uses the
evidenced GCC exception for combined independent modules; Linux's separately
shipped GNU libraries retain their exact source-delivery route. The
[1.1.0 offline ledger](licenses/OFFLINE_DEPENDENCY_REVIEW_1.1.0.json) and
offline build guard bind materials, runtime inventories and package versions.
They do not grant rights to game payloads or imply a legal guarantee for changes.
