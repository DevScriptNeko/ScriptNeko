# Native game import and rebuild — CatSystem2 / ISLAND

Historical implementation and acceptance record for the former CatSystem2
package and supplied edition. That engine package was later archived/replaced;
its named codecs, profile versions, corpus totals and live-process observations
below do not declare current support or authorize decryption/protection work.
Use the [rewrite status](../development/game-plugin-rewrite/STATUS.md) and
[new plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md) for current
availability and review boundaries. No corpus or running-game test was repeated
for this documentation review.

## Goal and ownership

Extend public plugin SDK with reusable streaming archive codecs, image codecs and declarative version-pinned game profiles. Existing Format API 1 remains the scenario adapter. The host owns authorization, immutable sources, staging, progress, lineage and publication. No writes to the installed game or existing Island project.

## Work packages

1. SDK 2.9 / Game Asset API 1: canonical manifests, registration, lazy discovery, validated streams/profiles, author conformance tests.
2. CatSystem2 INT: inspect/decrypt/read members, preserve encrypted index and unchanged payloads, rebuild encrypted archives, malformed/bounds tests.
3. CatSystem2 CST: native scenario parse/render, stable dialogue and choice keys, preserve commands and controls, strict encoding and explicit Unicode policy.
4. CatSystem2 HG3: frame-aware PNG conversion and inverse encoder; retain tags, offsets, frame identifiers and unchanged frames.
5. Host pipeline: immutable original evidence, native lineage manifest, staged extraction, bounded disk admission, deterministic rebuild and verification.
6. Project integration: expert selection on wizard Start, unified native archive intake, normal dialogue/graphic modules and project native export.
7. Community documentation: profile schema, example plugin, source licenses, repeatable conformance and ISLAND acceptance report.

## Acceptance

- Synthetic corruption/limits/path tests, undeclared/disabled plugin tests, no silent fallback or legacy aliases.
- Compare scene.int extraction against all 499 supplied CST files; parse all messages/choices, no-op hashes; edit and rebuild real CST, reopen encrypted INT.
- Inspect all image.int members and compare extraction against supplied HG3; inventory all frames, edit representative single/multiple-frame images and compare decoded pixels after PNG→HG3.
- No-op exports return byte-identical originals. Edited INT retains encryption, metadata and native member names; unchanged members retain original encoded bytes where possible.
- Full-size import/rebuild and browser desktop/mobile checks. Test game startup/rendering separately; do not label it verified without actually running the exported files in a separate game installation.

## Initial constraints

2026-10-14: scene.int 2,332,324 bytes, image.int 1,758,105,508 bytes; encrypted KIF indexes. Supplied extraction: 499 CST and 19,190 HG3 (26,035 frames). C: has about 400 MiB free; full native copies and PNG workspace require additional space. Implement small tests and metadata inventories while awaiting a storage location/free space.

## Execution update

Storage was freed; full-size tests resumed. Work packages 1–6 are implemented,
including durable 8 MiB HTTP uploads, lifecycle cancellation, crash recovery,
transaction-bound graphic quota accounting and committed-receipt resume.
Documentation, schemas and repeatable author tests are present. All seven work
packages and the full-size application acceptance are complete: 499 scenarios,
26,035 image frames, native text/image edits, exact no-op exports, full format-3
ZIP restore and byte-identical native delivery from the restored project.
The final relevant core verification covers 201 unique tests; disk-pressure
failures were retested individually. ZIP boundary/performance tests and browser
contracts passed too. Game startup/font rendering remains a separate unexecuted
check. Detailed results: [ISLAND acceptance](ISLAND_NATIVE_ACCEPTANCE.md).

## Game-specific parser variants — 2026-10-15

CST and HG3 remain in the CatSystem2 plugin. Closed, trusted strategies now
provide explicit, reversible game variants, selected by exact patch ID/version
and bounded configuration in each profile's codec reference. Base codec versions
remain 1.0.0; CatSystem2 is 1.1.0 and the ISLAND profile is 1.1.0. The actual
ISLAND CST policy is pinned separately; no speculative HG3 game variant is shipped.
SDK 2.10 adds pure configuration preflight before archive access, cached-import
recovery and export, including no-op operations and rules without matching members.

Targeted verification passed: 204 core/parser/SDK/plugin tests, 24 empty-export,
ZIP, recovery and OpenAPI checks, plus 27 JavaScript SDK checks. Additional
regressions exercise derived format identities and nested patch descriptors in
ZIP transfer. Architecture: 531 modules, zero violations. A real lazy-plugin
smoke test verified 72 ISLAND CST units, Polish text round-trip and exact no-op
CST/HG3 output without changing installed game files. The running application
was restarted through its managed endpoint; its catalog reports ISLAND 1.1.0
as readable and writable. This stage did not repeat the previous full image
corpus or game startup test.

Author guide: [CatSystem2 patches](../development/CATSYSTEM2_PATCHES.md).
