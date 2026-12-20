# GPL release remediation — results

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Date: 2026-10-23. Follow-up to the [initial audit](LICENSING_AUDIT_2026-10-23.md)
and [work plan](GPL_RELEASE_REMEDIATION_PLAN.md).

The concrete XLS dependency, first-party PNG origin-record and bundled-source
omissions have been addressed without changing the application's GPL-3.0-only
default or waiving another component's terms. This is evidence for the recorded
source-bootstrap package and patcher, not universal legal clearance or acceptance
of the still-planned offline Windows/Linux application bundle.

## Implemented changes

| Initial issue | Resolution | Evidence |
| --- | --- | --- |
| Runtime `xlrd` composite advertising-clause terms | Own BIFF8 cached-value reader; preserving export retained; `xlrd` and `xlwt` moved to development-only test tools | [Reader](../../src/scriptneko/formats/biff8_reader.py), [adapter](../../src/scriptneko/formats/xls_workbook.py), [tests](../../tests/test_biff8_reader.py), `pyproject.toml` and locked production selection |
| Four PNG copies lacked an origin record | Dated project-owner statement: logo/decorations were created for them / in AI conversations; exact current hashes retained | [Asset register](../licenses/ASSETS.md) and [machine-readable record](../licenses/assets.json); three Neko designs plus the identical Plum logo copy |
| Minified browser distributions were not accompanied by their preferred sources | Pinned full upstream source/build archives and exact npm distributions for Socket.IO client 4.8.4, PapaParse 5.7.0 and js-sha256 1.0.0 | [Browser source guide](../../tools/vendor/browser-sources/README.md), immutable commits/archive manifest and offline verifier; 22,955,499 archive bytes |
| Source delivery depended on an unspecified future public URL | Current application source/build files travel with the source-bootstrap ZIP; source locations and terms are explicit | [`SOURCE.txt`](../../SOURCE.txt), release allowlist and [distribution guide](../en/operations/distribution.md) |
| Standalone patcher could be detached from its source | Runtime 1.5 embeds its exact source/build ZIP, available through **Info → Save source** and `--extract-source OUTPUT.zip` | Patcher `runtime.json` binds binary, combined notices, source fingerprint and source-ZIP hashes; extraction works without a game or network |

The source is included with the distributed material. A separate public source
URL is therefore unnecessary for this delivery mechanism; recipients must still
receive the complete relevant source/build files and original notices. The
application's online bootstrap does not bundle every downloaded dependency as an
offline runtime. A future offline package must carry the applicable notices and
source/build material for its own exact dependency closure too.

## Verification

| Area | Result and boundary |
| --- | --- |
| Spreadsheet regressions | 40 tests passed across format round trips, local/team import/export, recipe APIs and schemas |
| New BIFF8 reader | 16 tests passed: cached types, dates/epochs, Unicode/rich/phonetic SST continuations, merges/formula ranges, XF defaults, malformed input and preserving exports; runtime test blocks imports of `xlrd`, `xlwt` and `xlutils` |
| Export regressions found during replacement | Numeric-only XLS can receive its first long shared string; replacing a continued inline label removes its old continuations; independent development-only oracle reopens exports |
| Browser source material | Complete archives, required editable/build files, npm integrity and shipped distribution/notice equality verified offline; upstream scripts were not executed by the verifier |
| Native patcher | Actual EXE source extraction, verify/apply/restore on owned temporary data, two-member exported ZIP, and rebuild from the delivered source were exercised; no installed game was changed |
| Production runtime inventory | Actual clean Windows x64: 67 packages, 130 native package files and 114 notice artifacts; Linux x64 under WSL: 66 packages, 75 native package files and 99 notice artifacts. No forbidden tools or version mismatches. [Evidence scope](../licenses/PRODUCTION_RUNTIME_2026-10-23.md) |
| Release material guard | Standard-library-only guard verifies exact asset, browser source, patcher source/EXE/notices and production dependency material; mutations during packing are rejected. No legal-clearance flag is fabricated |
| Patcher regression | 114 tests passed after final source/version changes. Actual source extraction, rebuild from delivered source alone, application/restore and new/replaced extras passed; external patch ZIP remains exactly two files |
| Windows production smoke | Real synthetic project, offline test provider, manual edit/export, backup/upgrade/restore and client preferences passed using the clean production interpreter |
| Additional checks | 21 release/source/provenance tests passed; diagnostics regression's sole schema mismatch was corrected and its focused schema test passed; scoped Ruff passed; architecture check: 659 modules, zero violations; 30-page manual navigation and local links passed |

The final patcher 1.5 source-delivery archive contains 32 editable/build files,
the full combined notices and a generated source manifest. Its private receipt is
`.artifacts/gpl-source-delivery-20261023/proof.json`. The release must use the
final matching `runtime.json` and refreshed proof after any source or notice
change. Current source ZIP: 119,934 bytes; SHA-256
`a61532328b26d04553fb2f4e0b91dfb64983baafc797a9706f619fd4c2c39dee`.
The archive is embedded in the 13,573,316-byte EXE with SHA-256
`f99e226c3aed01b3b88eb8a35c2ac18a8505092f40b093da6f743f36ef30c33d`.

Reproduction from the locked development environment:

```sh
python -m unittest discover -s tests -p test_biff8_reader.py -v
python -m unittest discover -s tests -p 'test_spreadsheet_*.py' -v
python tools/vendor_sources.py
python tools/release_materials.py
python -m unittest discover -s tests -p test_vendor_sources.py -v
node tools/vendor_assets.cjs --check
python tools/check_manual.py
```

Private production/source receipts are under
`.artifacts/gpl-release-remediation-20261023/`. They are test evidence, not user
data or material that must be published wholesale.

## Supported XLS boundary

The reader supports Excel 97–2003 BIFF8 cached worksheet values. It does not
evaluate formulas, execute macros, render full Excel display formatting or
decrypt workbooks. Formula and covered merged-cell targets remain protected.
Older BIFF variants and legacy `RString` cells are explicitly rejected rather
than silently dropping data. Standard rich shared strings and their annotations
are handled without converting annotations into dialogue. See
[formats and recipes](../en/features/formats-and-recipes.md) for resource limits.

## Ongoing responsibilities

- Preserve contribution provenance and third-party notices. An original-code
  license declaration is not a retrospective transfer of someone else's rights.
- The PNG owner's statement resolves the missing origin record. Exact current
  prompts/reference chains were not reconstructed; no exclusive copyright in
  AI output, trademark license or immunity from third-party claims is asserted.
- Review actual game patch payloads, uploaded EXEs/files and external service
  terms when distributing or using them. ScriptNeko's GPL grants no rights in
  game assets and does not authorize bypassing protected access layers.
- For the future offline application bundle, build/test clean production-only
  platform runtimes, retain their exact native/notices inventories, and verify
  the extracted product offline. No finished `ScriptNeko.exe` application
  launcher or universal Linux runtime is claimed by these changes.

These responsibilities do not turn every future release into an automatic
rejection. Reopen a gate when concrete changed material, a conflicting claim,
missing required source or an untested platform artifact warrants it. No public
repository, installer release or documentation site was published by this work.
