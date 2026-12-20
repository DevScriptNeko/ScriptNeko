# Licensing audit — 23 October 2026

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

**Initial result:** GPL-3.0-only became the default for original ScriptNeko code;
the initial snapshot withheld binary-release acceptance because of specific
dependency, provenance and source-delivery omissions.

**Follow-up, 2026-10-23:** the XLS runtime dependency was replaced, the four PNG
copies received a hash-bound owner statement, browser preferred sources were
retained, and source delivery was implemented for the source-bootstrap package
and standalone patcher. See the [dated resolutions](#dated-resolutions) and
[remediation results](GPL_RELEASE_REMEDIATION_RESULTS.md). This report preserves
the original findings; its old environment inventory does not describe a future
offline Windows/Linux bundle. Tests and license metadata do not establish
ownership or guarantee that every distributed patch is lawful.

## Index

1. [Scope and evidence](#scope-and-evidence)
2. [License decision](#license-decision)
3. [Corrections made](#corrections-made)
4. [Dependency findings](#dependency-findings)
5. [Release blockers](#release-blockers)
6. [Dated resolutions](#dated-resolutions)
7. [Game-format boundaries](#game-format-boundaries)
8. [Reproduction](#reproduction)
9. [Primary references](#primary-references)

## Scope and evidence

The scanner reads **all bytes of every current source-manifest-allowlisted file**.
For each file it records SHA-256, size, component, applicable policy, nearest
license evidence, license/copyright indicator counts and unresolved ownership.
This includes source, tests, schemas, documentation, images, font and the patcher
EXE. It is exhaustive automatic file coverage, **not a claim that a lawyer or
human reviewer has read and cleared every line**.

The first complete snapshot covered 2,580 files and 56,148,414 bytes. The final
snapshot, after the documentation and installer changes, is recorded in the
private `summary.json`; counts grow when files are added. The ledger is frozen
against hashes rather than claimed to cover future edits.

The **initial installed-environment pass** recorded 87 Python distribution records, including
70 matching a locked package version, and 19 JavaScript package versions.
It read complete local license/notice artifacts and hashed 163 Python native
binaries, of which 131 belonged to lock-selected distributions. Windows-only
results do not clear Linux/macOS wheels. One locked JavaScript-platform Python
package, `httpx2-jsfetch`, was not installed and was not inspected locally.
The [dependency table](../licenses/DEPENDENCY_INVENTORY_2026-10-23.md) lists the
individual package versions, declared terms and native/notice-file counts.

Manual review covered the root license scope, source/release allowlists,
contribution policy, retained component licenses, browser vendor-copy mechanism,
font notice, artwork declarations, dependency metadata and significant composite
notices, native patcher build/notice/source-fingerprint paths, FMOD provenance and
the selected primary license/legal references. Private/runtime/reference trees
are classified by immediate metadata without reading their payloads. Installed
dependency metadata is inventoried separately. No private game data was uploaded.

## License decision

[LICENSING.md](../../LICENSING.md) explicitly applies GPL-3.0-only to original
application code and documentation, subject to the contributor's actual rights.
The full unmodified GPL text is in [LICENSE](../../LICENSE), retrieved from the
official GNU server: 35,149 bytes,
SHA-256 `3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986`.

GPL permits commercial use and sales. It preserves source/modification freedoms
when a covered program is distributed; it does not prohibit companies from using
it. Private server modifications do not acquire AGPL's network-source duty.
Browser scripts delivered to clients are still distributed code. These are the
official [GNU distinctions](https://www.gnu.org/licenses/gpl-faq.html#UnreleasedMods),
not an anti-commercial restriction added to the license.

Existing independent plugin/profile MIT licenses remain explicit component
exceptions. Earlier permissive grants are not revoked, and unknown contributors'
work is not silently relicensed. MIT components do not make the entire
application MIT. Future original components default to GPL unless a documented
exception is deliberately approved.

## Corrections made

| Finding | Change |
| --- | --- |
| No explicit root project license or licensing scope | Added GPL full text, scope/exceptions policy, package license metadata and contribution provenance rules |
| Root licensing files ignored/excluded by release allowlist | Added explicit source-manifest and Git allowlist entries |
| Local Inter font and its OFL notice absent from source ZIP allowlist | Added both exact files explicitly; matched both bytes to pinned official Inter commit and retained OFL terms |
| Third-party inventory described removed legacy plugins and said fonts were not bundled | Replaced with current component/dependency/runtime boundaries and linked asset register |
| Stale UnityPy extra installed a proprietary FMOD DLL transitively | Removed unused UnityPy dependency from new lock/export selection; no current codec imports it; old installed environment remains private and must not be copied into a release |
| Patcher notices described dependencies but omitted application's GPL scope | Installer work adds its GPL notice/full text and license-file source fingerprint; see final installer verification receipt |
| License declarations could be mistaken for rights proof | Added explicit ownership/assets and Corresponding Source release gates |

Three vendored browser distributions and their corresponding original license
files were compared byte for byte with their pinned installed versions and
passed. The audit tool's tests cover full-tail scanning, component exceptions,
private-tree boundaries, refusal to write public audit output and inclusion of
the project terms/local font notice. The tool does not install dependencies or
make network requests.

## Dependency findings

| Area | Evidence and consequence |
| --- | --- |
| Common Python/JS dependencies | Mostly MIT, BSD or Apache-2.0; preserve original terms. An ecosystem-level label is not a complete native-wheel audit. |
| `fmod_toolkit` 0.1.3 | Its MIT wrapper included a 1,724,416-byte `fmod.dll`, SHA-256 `0df48f4d0be671645776cec1d1531895135b090425201ec958b2eeccceb943e2`. The FMOD library is not licensed by the wrapper's MIT notice. Its [official terms](https://www.fmod.com/legal) impose separate use/distribution conditions. This DLL is outside the corrected lock selection and must not enter a GPL offline bundle. |
| `xlwt` 1.3.0 | Development-only fixture generator. Its installed wheel omits a license file. The lock-hash-verified official source archive includes BSD-3, original advertising/acknowledgment BSD terms and LGPL-2.1-or-later portions. A retained [exact notice](../licenses/xlwt-1.3.0.md) corrects the misleading plain-BSD summary. Keep this separate development tool out of the application/runtime bundle; do not treat its BSD-4 portions as GPL-compatible linked code. |
| `xlrd` 2.0.2 | **Initial core-reader blocker; resolved in follow-up.** Its [actual notice](../licenses/xlrd-2.0.2.md) and [versioned upstream notice](https://github.com/python-excel/xlrd/blob/2.0.2/LICENSE) include advertising and mandatory acknowledgment conditions as well as BSD-3. The [GNU list](https://www.gnu.org/licenses/license-list.html#OriginalBSD) explains the incompatibility. ScriptNeko now uses its own BIFF8 reader; `xlrd` and `xlwt` are development-only test tools, not production dependencies. Their terms were preserved, not waived or relabeled. |
| `certifi`, `bidict` | MPL-2.0 is file-level copyleft. Preserve terms and required source availability; evaluate the secondary-license conditions for the actual combination instead of calling these MIT. [Mozilla guidance](https://www.mozilla.org/en-US/MPL/2.0/combining-mpl-and-gpl/) describes the conditions. |
| NumPy / llvmlite / Pillow / cryptography / native wheels | Composite licenses include native runtimes, LLVM/GCC exceptions and other subcomponents. Preserve the complete notices and audit the exact selected wheel/DLL closure. A wrapper's short metadata expression is insufficient. |
| Python, Tcl/Tk, OpenSSL, libffi, zlib-ng, PyInstaller | Patcher 1.5 retains original runtime notices and embeds its exact source/build archive, extractable through Info or CLI. The build receipt binds source and binary hashes. PyInstaller's bootloader exception remains relevant; do not describe the whole package simply as MIT. |
| Installed packages outside lock | Stale optional components and build tools remain in the author's environment. They are inventory evidence, not release dependencies. Do not build the product by copying this `.venv` or all of `node_modules`. |
| VNDB fixture data / service | Three reduced factual JSON snapshots retain their existing ODbL/DbCL provenance separately from GPL code; verified no nonempty descriptions or image bytes. The optional API's noncommercial service terms are a separate deployment/use consideration, not a license on the whole application. |

The xlwt archive was validated against lock SHA-256
`c59912717a9b28f1a3c2a98fd60741014b06b043936dcecbc113eaaada156c88`.
Its unmodified `docs/licenses.rst` was retained as Markdown; notice SHA-256
`7f7b66f23fdac4f68fe3b342dd16b329d511017a901784a5ceb83f505f2de7c6`.
Its outputs used as owned fixtures are distinct from redistributing the tool.

## Release blockers

This checklist records the initial finding and its current disposition. Ongoing
contributor/content responsibilities are not evidence that material is presently
missing. Future offline-runtime acceptance is separate from the current source
bootstrap and native patcher.

| ID | Finding and disposition after the 2026-10-23 follow-up |
| --- | --- |
| L-01 | **Ongoing responsibility:** retain owner/contributor provenance for current and future contributions. Root labeling cannot establish authorship retrospectively. Investigate a concrete conflicting claim or unknown contribution; this is not a claim that every original file needs an unavailable certificate. |
| L-02 | **Origin-record omission resolved:** the owner confirmed the logo/decorations were created for them / in AI conversations. The [asset register](../licenses/ASSETS.md) pins all four PNG copies and states the grant only to the extent of licensable rights. Exact prompts/reference chains were not fabricated, and no exclusive AI copyright or trademark permission is assumed. |
| L-03 | **Closed:** Inter font and its complete OFL notice are byte-identical to pinned official commit `353b61b9f4430d5f420d56605a6e7993e0941470`; hashes and provenance are in the asset register. Recheck if either file changes. |
| L-04 | **Delivery mechanism implemented:** application sources/build material travel in the source-bootstrap package with `SOURCE.txt`. Patcher 1.5 embeds the exact source/build ZIP, available in Info and through `--extract-source OUTPUT.zip` without a game or network. No external public URL is needed for source already delivered with the package. Freeze and verify the actual release bytes. |
| L-05 | **Clean production environments verified; final offline artifact still pending:** actual Windows/Linux environments were installed from the lock without development tools; their exact native/notices evidence is [recorded separately](../licenses/PRODUCTION_RUNTIME_2026-10-23.md). Do not copy the old development venv. Build and test the extracted final offline product with its own runtime/source/notices closure; the online source bootstrap is not that product. |
| L-06 | **Current browser-source omission resolved:** the three unchanged distributions now have pinned full upstream sources, build material and exact published distributions. The offline verifier checks their complete bytes against manifests. Recheck this material when upgrading or modifying a library. |
| L-07 | **Content-specific responsibility:** game patch payloads, user-supplied EXEs/files, external service terms and protected-format gates require their own review when applicable. ScriptNeko's license grants no rights in these materials; their mere optional support does not establish a present product-code license conflict. |
| L-08 | **Resolved:** independently implemented BIFF8 cached-value reader replaces runtime `xlrd`; no new parser dependency or linking exception. `xlrd`/`xlwt` remain separate development-only oracles. Full spreadsheet regressions and focused semantic/malformed-input tests passed; limits are documented in the manual. |

An **initially investigated, not adopted** replacement was `python-calamine` 0.9.0, MIT wrapper
around Calamine, with official CPython 3.14 wheels for Windows x64, Linux glibc
2.17 x64 and musl 1.1 x64. It is **not a drop-in change**: its Python conversion
maps cell errors to empty strings, exposes dates/times differently and lacks the
row/column XF defaults used by ScriptNeko's preserving writer. Before adoption,
review its exact Rust dependency/native-wheel notices and test physical cell
coordinates, merged ranges, dates/epochs, errors, cached formulas, formatting
defaults, malformed/oversized input and byte-preserving no-op/export behavior.
Its source/wheel evidence remains private historical research. The follow-up
chose the independent reader instead; no Calamine/Rust dependency was added.

## Dated resolutions

| Date | Evidence added after the initial audit |
| --- | --- |
| 2026-10-23 | Owner statement and SHA-256 register for the three Neko PNGs and identical Plum logo copy; source/rights limits are explicit |
| 2026-10-23 | Own BIFF8 reader, preserving writer and 16 focused tests; 40 spreadsheet regression tests passed; runtime import test blocks `xlrd`, `xlwt` and `xlutils` |
| 2026-10-23 | Full browser source/build and published distribution archives: 22,955,499 bytes pinned and verified offline; original notices retained |
| 2026-10-23 | Application `SOURCE.txt`, release allowlist/source instructions, and patcher 1.5 embedded source extraction; native verify/apply/restore and rebuild from delivered source were exercised on owned test data |
| 2026-10-23 | Clean production environments: Windows 67 packages / 130 native files / 114 notice artifacts; Linux under WSL 66 / 75 / 99. Exact versions, notice bytes, native hashes and interpreter notice evidence recorded; final offline product acceptance remains separate |

See [remediation results](GPL_RELEASE_REMEDIATION_RESULTS.md) for reproduction,
source/binary receipt boundaries and outstanding release-build acceptance.

No public repository, release, documentation site or installer was published by
this audit. Whether specific copied snippets, asset references, plugin linkage,
or distribution arrangements are legally sufficient may require specialist review.

## Game-format boundaries

The EU computer-program framework distinguishes protected expression from ideas
and contains conditional study/interoperability provisions. Poland implements
specific conditions in Copyright Act articles 74–75. These provisions do not
amount to blanket permission to redistribute game assets, translate every work,
recover secrets or bypass technical protection. The independent-plugin source
gates remain in force. Read the primary texts below for their complete conditions.

## Reproduction

```sh
python tools/license_audit.py .artifacts/product-docs-license-20261023/license-audit
python -m unittest discover -s tests -p test_license_audit.py -v
node tools/vendor_assets.cjs --check
```

Use the project's locked environment. Private receipts are in
`.artifacts/product-docs-license-20261023/license-audit/`: `source-file-ledger.json`,
`excluded-tree-ledger.json`, `python-dependencies.json`,
`javascript-dependencies.json` and `summary.json`; the xlwt notice receipt is in
the parent artifact directory.
The ledgers contain no copied project dialogue or credential values. Excluded
tree counters cover immediate children only; they do not claim a recursive
review of private payloads.

## Primary references

- [GPL-3.0 text](https://www.gnu.org/licenses/gpl-3.0.html) and [official plain text](https://ftp.gnu.org/gnu/Licenses/gpl-3.0.txt).
- [GNU license compatibility](https://www.gnu.org/licenses/license-compatibility.html), [license list](https://www.gnu.org/licenses/license-list.html) and [source/binary FAQ](https://www.gnu.org/licenses/gpl-faq.html#SourceAndBinaryOnDifferentSites).
- [Apache/GPLv3 compatibility](https://www.apache.org/licenses/GPL-compatibility.html).
- [Mozilla MPL terms](https://www.mozilla.org/en-US/MPL/2.0/) and [combination guidance](https://www.mozilla.org/en-US/MPL/2.0/combining-mpl-and-gpl/).
- [SIL OFL FAQ](https://openfontlicense.org/ofl-faq/), plus the exact local Inter notice.
- [PyInstaller licensing](https://pyinstaller.org/en/stable/license.html), plus its pinned local COPYING text and bootloader exception.
- [FMOD terms](https://www.fmod.com/legal) and [wrapper's own project description](https://github.com/K0lb3/fmod_toolkit).
- [EU Directive 2009/24/EC](https://eur-lex.europa.eu/legal-content/EN/ALL/?uri=CELEX%3A32009L0024), especially articles 1, 5–7.
- [Polish consolidated Copyright Act, Dz.U. 2025 poz. 24](https://api.sejm.gov.pl/eli/acts/DU/2025/24/text.pdf), especially articles 74–75; [official act status](https://isap.sejm.gov.pl/isap.nsf/DocDetails.xsp?id=WDU19940240083).
