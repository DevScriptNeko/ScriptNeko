# Product documentation, settings and licensing results

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Date: 2026-10-23. Scope follows the
[plan written before implementation](PRODUCT_DOCUMENTATION_UI_LICENSE_PLAN.md).
No public site/release or production game/project changes were made.

## Delivered behavior

- Global Settings uses an accessible desktop section rail and a narrow-screen
  selector. General has compact existing controls and working shortcuts. AI
  Chat connection/budget cards have explicit spacing. Login artwork is removed.
- Header Run game is removed. Remembered executable selection lives under Apply
  translation; run-after-apply remains available. Download is an accessible
  icon beside Focus, with mobile modal focus recovery.
- Local installed games show expanded Possible recipes and collapsed Other
  games. A bounded names/metadata-only scan labels candidates, negative results
  and incomplete checks honestly. Full byte/fingerprint detection remains after
  selection; no game title or executable name is treated as proof.
- Existing profile VNDB ID prefill/Download behavior was verified. Lookup is
  explicit and preserves manual choices.
- Installer Info has a fixed clickable ScriptNeko attribution. The standalone
  EXE was rebuilt with application GPL/policy and retained dependency notices;
  its source fingerprint is checked before packaging.

## Documentation and distribution

[The English manual](../en/README.md) has 30 indexed pages covering user,
administrator, server, plugin and release workflows, with a
[site-neutral navigation manifest](../en/navigation.json).
The checker validates local links/headings/navigation and inventories every
release-allowlisted source file by complete bytes, hash, static inspection and
documentation topic. This is not a claim of manual review of every code line.

The [distribution design](../en/operations/distribution.md) specifies one
application/version/manifest and one proposed ZIP with separate Windows/Linux
runtime directories. The current builder remains an online source bootstrap;
an offline ScriptNeko.exe product bundle was not built in this task.

## Verification evidence

| Scope | Observed result |
| --- | --- |
| Settings, library grouping, VNDB | 90 focused tests passed, including responsive/theme, ACL, real synthetic import, cancellation and no source-byte reads in quick scan |
| Editor actions and patcher | 42 Python, 63 browser and 46 client checks passed |
| Frozen patch EXE | Actual verify → apply → restore passed on disposable owned data; ZIP has exactly two files |
| License inventory tool | 5 focused tests passed; source checkpoint and pinned vendor-copy checks passed |
| Dependency removal regression | 23 focused dependency, independent UnityFS and license-tool checks passed |
| Types, syntax, architecture and theme contracts | Scoped checks passed; full remote CI was not executed |
| English manual | Navigation, local links/headings and complete source mapping passed |
| Full locale audit | Not green: existing confirmed-unused/dynamic-key inventory remains; English/Polish coverage is complete and missing references/parse errors are empty |

Counts are per verification scope, not a deduplicated grand total. Private
receipts under `.artifacts/product-docs-license-20261023/` include
`ui-settings-library-verification.json`, `editor-patcher-verification.json`,
`patcher-credit-smoke.json`, `manual-source-inventory.json` and the licensing
ledger directory. Their file hashes identify the tested snapshot.

## Licensing outcome and publication gates

Original application code now declares GPL-3.0-only in root policy and package
metadata. Explicit independent MIT components and third-party terms remain;
earlier permissions cannot be erased by relabeling the root. GPL permits
commercial use and does not add AGPL's network-source requirement.

The audit removed unused UnityPy/FMOD from future dependency selection, fixed
font/license source allowlists and recorded exact Inter provenance. It retained
complete composite notices instead of trusting short package labels.

At this initial snapshot public GPL binary distribution was not cleared: XLS,
artwork provenance and source delivery needed work. The later
[GPL remediation](GPL_RELEASE_REMEDIATION_RESULTS.md) replaces the XLS runtime
dependency, records the owner's PNG statement and implements verified included
source delivery. Preserve the distinction between this dated snapshot and the
follow-up's newer source/runtime receipts. A future offline application bundle
still requires acceptance of its actual packaged platform dependencies.
