# KiriKiri — The Princess, the Stray Cat, and Matters of the Heart

Historical implementation and acceptance record for the former `kirikiri`
package. That package was later archived/replaced; the named codecs/profile,
test totals and running-server observations below apply to the recorded
15 October snapshot. They do not declare current support. Current independent
scope and protection decisions are in the
[rewrite status](../development/game-plugin-rewrite/STATUS.md).

## Objective and boundaries

Add a community-extensible engine plugin using Plugin API 2 / Game Asset API 1.
The supplied Steam installation has XP3 archives and KAGParserEx; engine-specific
decisions belong in plugin code and versioned game profiles, not host branches.
Installed game files are read-only evidence. Do not execute the game's EXE/DLLs,
overwrite its archives or claim runtime acceptance without testing it.

## Ordered implementation and acceptance

1. Inventory archive indexes, fingerprints, member types and representative
   payloads. Confirm engine, encoding, filters, signatures and actual edition.
   Investigate limitations explicitly before assigning write capability.
2. Implement a bounded streaming XP3 codec for the verified layout. Preserve
   members, segments, compression choices, checksums, opaque metadata and native
   names/order. Require exact no-op output and verify rebuilt replacements.
   Unsupported filters/signatures must not be guessed or silently removed.
3. Implement a reversible scenario adapter for the observed M2/KAGEX PSB3 SCN
   schema. Retain native typed fields, engine controls, choices, speaker context,
   other language slots and search/speech caches. Framework KS/TJS files remain
   opaque. Translation units require stable native identities; plain regex
   extraction that drops executable structure is not sufficient.
4. Implement the observed native image formats with editable PNG views and real
   writers. Preserve dimensions, alpha, geometry and native metadata. Reject
   unsupported image variants explicitly; do not claim an encoder exists from
   successful preview decoding alone.
5. Register the engine plugin and fingerprinted, declarative game recipe. Publish
   authoring documentation for independently tested game variants and profiles,
   with pinned primary references and the required upstream license notices.
6. Run generated portable fixtures for malformed inputs, resource bounds, snapshots,
   configuration and reconstruction. Then verify the real corpus read-only and
   representative real edits through archive and document/image codecs.
7. Exercise the installed plugin through an isolated application: normal editor
   save, approved graphics, native export and source immutability. Validate the
   expert-import catalog after managed restart. Use targeted host/SDK regression
   tests; do not repeat unchanged multi-gigabyte ZIP transfer acceptance solely
   because another engine profile was added.

## Test data policy

Private evidence and disposable game-derived samples belong under
`.artifacts/kirikiri-tests/`; portable repository tests generate their own assets.
Do not distribute game scripts, images, archives, binaries or signatures with the
plugin. Bound decoded data before allocation and track free disk space before
large extraction. Keep archive-format correctness separate from a game's runtime
signature checks, font support and glyph rendering.

## Acceptance result — 2026-10-15

At the recorded checkpoint, all seven implementation steps were complete at the
file-format and application integration level. The private reports listed below
retain that snapshot's corpus counts and no-op/edited reconstruction evidence.
The [current plugin verification table](../development/game-plugin-rewrite/GRY3_SOURCE_GATES.md)
describes later independent work and must not be substituted for those receipts.
The plugin uses only the public SDK; no host game-title branch or compatibility
alias was added. The running server was restarted through its managed operation,
returned `ready`, and exposed the profile with read/write availability.

The final checks passed: 92 plugin tests, 121 related host/SDK/plugin tests,
architecture boundaries, dependency lock, source allowlist and independent image
review. The latter included 3,000 mutated synthetic inputs. Code review also
closed a PSB cached-DAG depth bypass and moved SCN string admission before control
tokenization, with regression tests for both.

Real corpus reports are kept under `.artifacts/kirikiri-tests/`:
`archive-roundtrip-report.json`, `scenario-native-validation.json`,
`full-tlg-validation-report.json`, `raster-corpus-final-report.json`,
`pimg-corpus-roundtrip-report.json`, `native-atlas-roundtrip-report.json`,
`image-review-mutations.json` and `live-profile-proof.json`.

The game itself was not launched. Acceptance by its publisher-signed runtime and
font rendering remain unverified; no publisher signature was regenerated and no
verification code was modified. Exact JPEG edits which cannot be represented
natively fail explicitly rather than silently losing pixel data.
