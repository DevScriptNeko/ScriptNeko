# Katawa Shoujo Steam — historical Ren'Py native-asset record

This records the original 6.16.5/Katawa acceptance. Modern RPC2 work and the
three additional pinned editions have a separate
[implementation and acceptance plan](RENPY_MODERN_IMPLEMENTATION_PLAN.md).
The former plugins were later archived/replaced. Historical results below
retain their original scope and SDK version; they do not establish current
support. Use the [current plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md)
and [rewrite status](../development/game-plugin-rewrite/STATUS.md) for present
source/protection and implementation boundaries.

## Identification and boundaries

The supplied installation contains Ren'Py 6.16.5, script version 5003000,
RPA-3.0 archives and legacy zlib-compressed protocol-2 RPYC files. Scripts are
mostly loose files; language archives contain additional localization data.
Implement this observed edition through a dedicated plugin and fingerprinted
profiles rather than assuming compatibility with modern Ren'Py 7/8 formats.

Installed game files remain read-only. Do not execute the game's EXE, Python,
compiled scripts, modules or DLLs. Never use `pickle.load`, `pickle.loads`, an
Unpickler, dynamic imports, callable reducers or game classes to inspect native
content. Parse a bounded inert wire representation. Code-bearing structures are
opaque values, never evaluated instructions. Do not distribute game data.

## Ordered implementation

1. Inventory files, engine/script versions, native headers and SHA-256 values.
   Establish loose/archive/language precedence and the supplied Polish package.
2. Implement streaming RPA codecs with bounded, inert index parsing, real native
   reconstruction, exact no-op, prefix/multisegment handling and safe names.
   Add a single-file stream adapter for native loose RPYC/PNG inputs; it must
   return the same native file format, not wrap files in an invented archive.
3. Implement a bounded protocol-2 wire graph reader and occurrence-aware editor.
   Never import globals or call REDUCE/NEWOBJ/BUILD targets. Retain memo aliases,
   object state, Python code, labels, conditions and non-text data. Clone only
   the edited string occurrence so shared routing/code strings remain unchanged.
4. Implement versioned extraction/rendering for observed Ren'Py AST text fields
   and verified UI string data. Preserve speaker expressions, choices, tags,
   interpolations, metadata, compressed stream trailers and native identities.
   Reject unsupported schemas instead of guessing or decompiling/recompiling.
5. Reuse SDK 2.11 native PNG/JPEG image support. Preserve original image files,
   transparency, metadata and independent layers used by runtime composites.
   Verify exact no-op and representable edits within existing resource budgets.
6. Register explicit edition/language profiles via public SDK only. Document
   source selection, native language behavior, supported formats, authoring
   strategy, licenses and limitations. Keep game knowledge out of host branches.
7. Run generated portable tests for malicious pickle gadgets, limits, graphs,
   aliases, encoding, reconstruction and malformed input. Verify the complete
   relevant local corpus read-only and representative changed native files.
8. Exercise installed-plugin HTTP import/replay, normal editor/graphics saves and
   native export in disposable applications. Run related SDK/host regressions at
   the integration boundary, restart the live server through its managed API and
   confirm profile read/write availability.

## Evidence and acceptance

Private indexes, samples and reports belong under `.artifacts/renpy-tests/` and
must not enter source checkpoints. Portable tests generate their own data. Game
art/script licensing is distinct from Ren'Py's MIT engine license. Record exact
no-op and changed-length Unicode results separately from runtime acceptance,
fonts, player rendering and save compatibility. No successful parse alone is
proof of a safe writer or a working in-game localization.

## Acceptance — 2026-10-15

All eight stages are complete at native-format and application-integration
level. The plugin registers two fingerprinted, writable profiles through the
public SDK: English (25 possible sources) and the existing Polish pack (3).
The V3 server is running on port 20134 with the existing data directory; both
profiles and the earlier KiriKiri/Aokana profiles report read/write availability.
V2 and the installed game files were not modified.

The complete local read/no-op corpus passed: nine RPA archives / 1,955 members,
101 loose RPYC files and 1,647 PNG/JPEG images / 514,323,880 pixels. All 101 loose
RPYC files parsed to 126,140 units across their installed language variants.
The selected English profile exposes 31,064 story/choice units plus 1,068 UI
values. All 23 RPYC members of the Polish archive parsed to 32,147 units; its
1,073 UI values also passed a simultaneous changed-text render/readback.
Real Polish story/choice edits retained native identities, speakers and trailers.
Sixteen representative image edits and changed native RPA reconstruction passed.

Disposable installed-application tests imported every English and Polish text
file through the actual profile, materialized 32,132 / 32,147 editor entries,
saved story/UI translations through normal edit services and exported/read back
native files. Only the intended outputs changed; other selected files remained
byte exact. This text proof included the loose presplash and Polish graphics.
An independent streaming HTTP scale test imported the complete base graphics:
1,642 published graphics, 610,806,948 bytes of normalized source PNG, ready after
about 247 seconds from seal (270 seconds including upload). The earlier 150-second
local harness timeout interrupted a progressing job; the longer observed run
finished without changing host limits or bypassing image validation.

Validation passed: 50 portable Ren'Py codec tests, seven installed-plugin host
scenarios, 155 related host/SDK/package/source-checkpoint tests and 63 browser
SDK/native-transfer tests. Architecture checks found zero violations across
554 modules; the dependency lock passed. Independent review covered unsafe
constructors, hash-collision denial of service, malformed Unicode, interpolation
injection, Python UI literal escaping, memo/container aliases, adjacent literals,
aggregate text budgets, stable keys and linear batch/source processing. Findings
were fixed and verified with targeted regressions. No findings remain open.

Evidence is private under `.artifacts/renpy-tests/`: source fingerprints,
archive-native-roundtrip-report.json, loose-scenario-census.json,
polish-scenario-verification.json, image-corpus-report.json,
image-edits-report.json, image-language-edits-report.json,
real-application-report.json, real-image-host-report.json, independent review
proofs and live-profile-proof.json. Source allowlists exclude research/runtime
folders and include the original engine license notice explicitly.

The game executable, game Python and serialized code were never executed.
Native file acceptance does not prove game boot, fonts, rendering or compatibility
of existing player saves. Those remain separate in-game checks. Ren'Py 7/8 and
other RPYC framing/schema versions require their own verified implementation.
