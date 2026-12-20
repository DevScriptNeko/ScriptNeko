# CVNS / Majipuri trial — historical implementation record

This summarizes the 16 October 2026 work on Majipuri TRIAL EDITION, CVNS 1.01, Clear Blue Communications/Purple Software. CPZ1/PSS00 support did not imply later CPZ/CMVS compatibility. Former plugins were archived/replaced; consult [rewrite status](../development/game-plugin-rewrite/STATUS.md) and [New plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md) for current scope. The original journal is retained in the maintainer's documentation-history archive.

The complete original is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path.

## Confirmed source model

The read-only baseline comprised 54 files/486 112 021 bytes; the profile selected three CPZ1 archives/twelve loose PSS scripts, 15 sources/289 627 108 bytes. CPZ1 data held 671 members (628 PNG/43 MSK0), se held 56 (51 OggS/five MV2X), voice held 2768 MV2X: 3495 archive members total. These were actual PNG/MSK0, not PB2/PB3. Save contents and executable code were not accessed/executed.

Versioned CPZ1 parsing retained exact indexes/names/offsets/sizes and byte-identical no-op, validating snapshots before no-op and writes. An initial repeated full-index scan was replaced by a bounded two-catalog immutable cache authenticating records/payloads: eight reads reduced analyses from 18 to 1. Nineteen targeted tests/independent review covered that change; the historical full corpus was not relabeled as repeated.

PSS00 used a typed complete grammar, branches/functions/pool references, and versioned normalized wrapper structures rather than unstable function numbers or regex strings. Writers appended text and changed only proved references, without moving code or overwriting shared literals. Native 1024/128/144/256-byte buffers required complete-expression/context checks; empty active choices could not alter branch counts.

MSK0's confirmed native fields were payload offset+4, width/height+8/+12, raw Gray8, positive stride/no row inversion. Masks were not paired with PNG by names. Profile graphics included 628 PNG/41 masks; font20ex.msk/font22ex.msk stayed noneditable.

## Historical evidence

Full PSS corpus: 8515 units—8422 speech, 78 choices, 11 subtitles, two input titles/two input bodies—with ASCII/CP932 edits and 4560 empty prose fields preserving other bytes/addresses/pool. All 671 image formats passed no-op and 45 edits; 3495 CPZ members passed both no-op forms/three length changes. Independent reviews included whole-native-byte, VM/callback, mutation, pixel, and snapshot checks. Family/catalog regression: 47 passes; new HTTP: 5 passes; Ruff passed.

Full host import/replay/finalization produced 11 editor documents/8515 units and 669 graphics. Fifteen native outputs and all 3507 members/ZIP entries were verified after three text/two image changes. A post-success test helper used a wrong table name; its failed report was preserved. A separate actual-choice test closed that missing step, confirming empty-choice refusal, no failed output/ZIP, and unchanged prior ZIP. The combined receipt distinguishes both runs.

All 54 source hashes/sizes/mtimes remained unchanged. Private evidence: `.artifacts/cvns-majipuri-tests/integration-proof.json`. Historical live checks showed 27 profiles/SDK 2.15.0/ready health and read-only Island verification.

Strict encoding/control errors stayed explicit. Polish glyph/runtime work, actual fonts/rendering/branching/save compatibility, and protection/legal review were separate gates, not implied by file reconstruction.
