# Muv-Luv tools for ScriptNeko

This experimental plugin supports specific standalone files. There is no game
profile. Selecting a Steam installation containing RIO volumes alone cannot
create a translation project. This package never opens an ICI catalog, reads
a protected script, starts game software or installs a patch.

## Local DVD detection

In a build that includes the bundled engine in the discovery index, scan a
folder containing the original Amaterasu `data.ami`. The scanner can also
recognize that file at the top level of the Muv-Luv DVD layout. Only the
translation archive is selected. With just the DVD media the wizard explains
which file is needed. A second AMI root or a different RIO installation
prevents automatic selection. No base files need to be moved or replaced.

For Polish and Turkish, if a normal scan cannot encode the trial edit, the
wizard offers a separate scan with Neko Latin Bridge v1. Select the same
folder again when prompted. Check the font requirements below first.

## Text documents

Enable the plugin in a local test instance. Import the relevant recipe from
`examples/muvluv/` using the host's file format settings. Select a single
source language per file. The recipes are supplied separately from the ZIP.

| Input | What the editor can do | What stays outside the editor |
| --- | --- | --- |
| Muv-Luv Voice Tools TSV | Open a local 20-column atlas or 18-column index. Select Japanese or English, group clips by game, volume, script position and command, write a final `scriptneko_translation` column. | No audio is opened. Non-voice entries and missing source slots are skipped. The export can omit unvoiced text. It cannot be installed into a game. |
| AgeReVerse local chapter CSV | Read the ten-column local review table with Japanese or English original fields. Check source hashes and preserve binding IDs, notes and baseline tokens. Edit `translated_text`. | Public hash-only CSVs contain no originals. External baseline freshness and chapter membership require the original review process. This table was designed for Simplified Chinese. |
| xAMI MLT | Preserve English and Japanese sources and write the `ru` slot used as output by xAMI. Keep escape sequences intact. | Character support in the final game is not determined by the MLT file's UTF-8 capability. |
| Amaterasu binary SCR | Read a contiguous, NUL-terminated CP932 string table. Preserve control sequences, type, IDs and order, rebuilding offsets after edits. | Unsupported characters and ambiguous mappings are refused. No speaker names are inferred. |

Use the local host changes for Atlas and MLT. The two formats opt into
`write_target` so unedited lines keep their missing target. Older hosts
can populate them with source text when exporting a whole document.

### Optional Polish and Turkish glyph map

`scr.json` is strict CP932. The separate `scr-latin.json` recipe
uses Neko Latin Bridge v1 to store 36 Polish and Turkish letters in
CP932 user-defined slots U+E200 to U+E223. The editor sees Unicode.
Only select this recipe for files already written with that map or
originals checked for collisions with plain CP932 first. Identical byte
pairs cannot identify their meaning on their own. Keep the map with the
project. Reopen edited files with the same recipe.

The local scanner requires explicit `amaterasu_latin=True` and a Polish
or Turkish target. It rejects a collision in any recognized SCR member.
The optional companion font is built separately with `tools/build_rugp_font.py`
and distributed under OFL 1.1. Its glyphs have been checked with FreeType.
It is a Latin font. Japanese text needs a compatible fallback. The game
must decode CP932 user-defined characters and select the corresponding
glyphs. No game runtime, font selection or patch installation is verified.

For Voice Tools, a speaker label requires a consistent, single-speaker
attribution from the input. Backslash-n is displayed as supplied by the
exporter. The original exporter replaces tabs and carriage returns with
spaces, so those original distinctions cannot be recovered.

## Data and image codecs

- `vn_rugp:ami` supports plain contiguous xAMI archives with unique IDs.
  Original compressed members pass through unchanged unless edited. The limit
  is 256 MiB per archive, 64 MiB per member and 512 MiB expanded.
- `vn_rugp:grp` handles a single unpacked Amaterasu BGRA32 image.
- `vn_rugp:cr6ti`, `vn_rugp:legacy` and `vn_rugp:crip008` operate only on
  complete, already bounded, plain image records. These expose exact PNG
  frames. A requested edit must survive a fresh native decode. Cr6Ti has
  restricted color and alpha precision, CRip007 is limited to opaque
  grayscale and CRip008 is limited to the supported opaque kind 2 layout.
  Changed records can be substantially larger. No RIO or RUO placement
  is implemented.

The local tests used synthetic AMI, SCR, GRP, MLT, CSV and TSV fixtures.
In Amaterasu SCR types 1 and 2, repeated row IDs are distinguished by
physical occurrence, including empty and control-only rows. The first
occurrence keeps its existing editor key. Export preserves the stored IDs.

An additional local check used the Amaterasu English translation archive
for the 2004-04-30 Muv-Luv DVD edition (Extra and Unlimited). It contained
114 SCR tables with 62,895 editable entries and 281 GRP images. In separate
Polish and Turkish tests, unchanged exports were byte-identical and mixed
edits survived readback across all 395 members. These counts cover the patch
only. This archive supplies no verified speaker assignments. The tests did
not check glyph rendering in the game or compatibility with Steam.

For a separate image-only check, the reference set comprised 636 positions
from *Muv-Luv photonflowers* on Steam. All 636 decoded PNG digests matched
the selected reference entries, unchanged records retained their bytes,
and individual one-pixel edits survived readback. This is a selected set,
not a count of the game's graphics. No game files are included.

## Provenance

The plugin is distributed under GPL-3.0-only (LICENSE). The MIT terms for
adapted image modules are included in REFERENCE-MIT.txt. The text and
Amaterasu adapters were written from documented format details.

- [AgeReVerse](https://github.com/RepressedAlliance/AgeReVerse/tree/a632c8ede6a54991fa34ed200a1cf19d206a36bc/rUGP)
  at `a632c8ede6a54991fa34ed200a1cf19d206a36bc`, MIT for code. See
  `formats/images`, `docs/chapter-texts.md`, `tools/text/local_chapter_review.py`.
  The Cr6Ti reader follows the encoder's transparent-row and predictor
  semantics. Input dimensions, record bounds and run lengths are checked.
  The image manifest was used only for local validation.
- [Muv-Luv-Ru xAMI](https://github.com/morkt/Muv-Luv-Ru/tree/a729df637ed0d69493634c093fd1d6a620cfda22/xami)
  at `a729df637ed0d69493634c093fd1d6a620cfda22`, MIT in xami/README.md.
  Amaterasu's data.ami is a separate format from the Steam RIO releases.
- [Muv-Luv Voice Tools](https://github.com/KaramachiA217/muvluv-voice-tools/blob/2bbedafcd209e0acd959cdfc98c5507f8f594228/muv_voice/core.py)
  at `2bbedafcd209e0acd959cdfc98c5507f8f594228`, MIT for code.
  TSV column definitions only. No database or external utility is bundled.
