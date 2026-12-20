# Binary Pot Trial Edition — historical ONScripter record

Historical work started 16 October 2026 on the supplied English Deja Vu trial. Former engine packages were subsequently archived/replaced; current support follows [rewrite status](../development/game-plugin-rewrite/STATUS.md) and [New plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md). Complete original: maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`.

## Edition and boundaries

The explicit binary-pot-trial-en variant used the NScripter family, not modern Ponscripter/ONScripter-EN. Its EXE label was 2007-04-08. nscript.dat used XOR 0x84, strict CP932, and backtick-led prose; arc.nsa had 371 uncompressed members. The asset census distinguished 198 actual JPEGs from 40 AppleDouble `._*.jpg` sidecars. Audio, metadata, sidecars, and fonts remained opaque native data. No game code executed or installation files changed.

The typed nscripter:onscript 1.0.0 parser exposed 602 units: 412 prose lines, 187 names, and one caption/menu/text-sprite each. Fifty-eight name-clearing sentinels were excluded. One malformed instruction was whole-line-hash-pinned, retained opaque, and diagnosed instead of appearing as a fake empty name. mov $face names excluded six-byte resource prefixes and respected the native mid-derived ten-byte limit. Unknown speaker/gender flow was not guessed.

Writers retained page/wait/format controls, labels, commands, ordering, and all 2012 LF boundaries. They edited selected spans only, preserved exact encoded no-op bytes, and rejected unsupported encoding, controls, names, or forged snapshots. JPEG changes required exact representability; PNG bytes were never disguised as JPEG.

## Historical acceptance

The full script passed no-op, ASCII/Japanese edits, empty prose, name/UI, control/span checks. All 198 JPEGs passed decoding/two no-op forms; a one-pixel edit correctly returned nonrepresentable, while a representable whole-image edit passed native save.

The normal host imported 44 701 157 bytes into one 602-unit document/198 graphics, passed replay/finalization, retained three no-op native files, and verified all 371 NSA members plus HTTP ZIP after text/name/UI/JPEG edits. Four synthetic host tests checked atomic encoding/JPEG refusal. NScripter regression had 47 passes; a later equivalent dollar-scan optimization used 22 targeted tests plus full script replay rather than claiming another full regression. Ruff/independent review passed. Historical live catalog checks saw 21 profiles and ready health; existing Island was read only.

Private proofs remain under `.artifacts/binary-pot-tests/`, including intake, encoding-runtime, image-corpus-proof, onscript-corpus-proof, host-proof, independent-review, integration-proof, and live-profile-proof.

## Remaining gate

default.ttf lacked 14 Polish letters and CP932 encoded none of the 18 Polish diacritic letters. Font replacement alone would not solve encoding. No Polish-ready runtime claim, transliteration, encoding switch, or runtime replacement was made. Gameplay, layout, fonts, and save compatibility required separate acceptance. Current implementations must independently reassess transformation/protection and provenance rather than inherit historical clearance.
