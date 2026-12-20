# SakanaGL native package plugin

> **Historical adapter documentation — reviewed 27 October 2026.** The implementation described below belongs to the engine packages retired from active discovery in the 22 October 2026 rewrite. Its plugin IDs, versions, profiles, registrations and test paths describe that earlier implementation; several cited files are absent from the active tree. They do not establish support in the currently installed rewritten plugins. Use the [current plugin standard](NEW_GAME_PLUGIN_STANDARD.md) and each installed plugin manifest for present capabilities. The retained format facts and recorded checks remain historical evidence.

`plugins/sakanagl` uses the public SDK 2.13 package, image and format contracts.
It imports **one coupled package** rather than treating an index, storage files
and manifests as independent archives. The host owns authorization, source
fingerprints, bounded streams, workspace recovery, editor/graphics publication,
approval selection, export verification and atomic publication.

## Included edition and coverage

`sakanagl:ricamode-trial-steam-ja` 1.0.0 targets the supplied Steam PC edition
of **RicaMode_trial**, identified statically as SakanaGL. The precise engine
runtime version is unknown; no version is guessed from a filename or timestamp.
Every physical input is pinned by its complete SHA-256 fingerprint.

| Physical files | Role |
| --- | --- |
| `pkg/RicaMode_trial-001(00).sx` | Primary native directory |
| `pkg/RicaMode_trial-001-0.sxstorage` | Native ArcIndex storage `0` |
| `pkg/RicaMode_trial-001-snd.sxstorage` | Native ArcIndex storage `snd` |
| `pkg/RicaMode_trial-001-img.sxstorage` | Native ArcIndex storage `img` |
| `pkg/RicaMode_trial-001(00).json` | Version manifest |
| `pkg/RicaMode_trial-current.json` | Current-version manifest |

The package contains 1,303 members. The recipe exposes **60 text documents,
1,083 units, and 262 still images**:

* 799 KS dialogue, choice and save-title units in six files.
* 284 verified FAFA UI, displayed-script, dictionary and character-name units
  in 54 files. The existing Japanese static dictionary is the active slot;
  its separate English table remains unchanged.
* 220 WebP, 37 PNG and five JPEG images through the shared raster codec.

The other members are preserved, including audio, movies, shader/script code,
40 `.ssg` atlas descriptions, inactive dictionary branches, and zero-text
documents. `src/scene/_ExtraScene.sk` has an unclosed delimiter in the supplied
original and is **explicitly passthrough**. The similarly named
`src/scene/ExtraScene-.sk` is distinct, valid, and editable.

This recipe edits an existing Japanese text slot. It does not add a language
selector, change the runtime, replace fonts, infer gender, or rescale atlases.
Character context comes from the explicit native `character.conf` display-name
mapping. Gender remains unknown where the source does not declare it.

## Public registrations

| Identity | Contract | Version |
| --- | --- | --- |
| `sakanagl:sx` | Multi-input `PackageCodec` | 1.0.0 |
| `sakanagl:ks` | Format API 1 | 1.0.0 |
| `sakanagl:fafa` | Format API 1 | 1.0.0 |
| `sakanagl:image` | Shared SDK `RasterImageCodec` | 1.0.0 |

The package config names every physical stream explicitly:

```json
{
  "variant": "sx-zstd-v1",
  "variant_version": "1.0.0",
  "index_file": "pkg/RicaMode_trial-001(00).sx",
  "storage_files": {
    "0": "pkg/RicaMode_trial-001-0.sxstorage",
    "snd": "pkg/RicaMode_trial-001-snd.sxstorage",
    "img": "pkg/RicaMode_trial-001-img.sxstorage"
  },
  "manifest_files": [
    "pkg/RicaMode_trial-001(00).json",
    "pkg/RicaMode_trial-current.json"
  ]
}
```

All inputs are mandatory. The codec receives their binary streams from the
host; it neither opens neighboring paths nor constructs filenames from a game
installation directory. The same exact filename set is required for outputs.

KS configuration is explicitly versioned:

```json
{
  "variant": "ricamode-trial-ks-v1",
  "variant_version": "1.0.0",
  "characters": {"rica": "莉歌", "boku": "僕"}
}
```

The optional character mapping provides context only. It is bound into the
parse snapshot and cannot silently change between parse and export. FAFA has
separate reviewed schemas described in [SAKANAGL_FAFA.md](SAKANAGL_FAFA.md).
Images use `{"format":"png"}`, `webp`, `jpeg` or the shared helper's explicitly
supported `bmp`; only the first three occur in this edition.

## Native read and write guarantees

The observed `.sx` header is `SSXXDEFL`, signed big-endian seed, and four opaque
bytes. Its word-XOR body contains a big-endian expanded length and Zstandard
frame. The name is historical: this variant does **not** use raw DEFLATE.
The directory retains names, tree structure, file flags, native storage
indices, unknown records, version words and MD5 evidence.

Members use native flags 0/1/2/16/17/18. The codec handles plain/encrypted and
fast/high compressed variants explicitly. Storage offsets are 16-byte blocks;
encrypted member keys depend on the actual offset and stored length. Word
transforms deliberately leave an incomplete final word unchanged.

No-op export copies **all six original physical files byte for byte**, including
padding, opaque metadata and manifest whitespace. Passing source-identical
logical replacements still takes this exact no-op path.

Changed member data is appended to its original native storage, aligned to
16 bytes. The original storage prefix and aliased payloads remain intact.
Only the edited directory offset/length, affected storage size/MD5, and the
matching manifest fields change. Both manifests retain their unknown fields,
formatting and original hexadecimal case. Index header seed and opaque bytes
remain unchanged. Recompression uses standard Zstandard with native expanded
length; encrypted payloads are encoded for their new native address.

Full physical SHA-256 snapshots and per-member stored hashes bind reads and
exports to the original streams. Inputs, outputs and replacements must be
distinct streams. Hashes are checked during copying as well as before it.
MD5 is required by the native game format; it is not treated as an adversarial
security signature. The host uses SHA-256 lineage and explicit permissions.

KS export edits native Unicode spans without executing Squirrel. Labels,
macros, branches, code blocks, comments, unknown commands and line endings
remain unchanged. Inline controls are scanned linearly and must match exactly.
Choice labels must remain unique within their switch so native label dispatch
still resolves the same branch. Blank plain-dialogue rows and choices are
rejected as nonrepresentable; save titles may be blank. FAFA literal strings
support blank values and occurrence-local copy-on-write string-table updates.

PNG edits retain native PNG semantics. WebP edits use lossless VP8L, preserving
exact RGBA including transparent RGB; no-op retains the original VP8/VP8X/VP8L
bytes. JPEG changes are accepted only if re-decoding yields exactly the desired
pixels; other edits fail with a clear nonrepresentable diagnostic. A PNG is
never disguised with a JPEG filename. Native image geometry and atlas metadata
are preserved.

## Limits and extension points

The plugin requires Python 3.14's standard bounded `compression.zstd`; no
unverified game decoder DLL or external game tool is required. Physical groups
are limited to 16 GiB, each logical member to 256 MiB, the expanded directory to
8 MiB, JSON manifests to 1 MiB, and KS source to 16 MiB. Shared SDK raster limits
apply: 64 MiB native, 16 million pixels per view, and 64 million pixels per
document, with stable spatial views where required. Zstandard frames have
bounded windows, output, completion and trailer checks.

A different engine/game layout needs a **new explicit variant and fingerprinted
recipe**, rather than a permissive fallback or an extension-name heuristic.
`SxVariant` supplies the word-transform key for a reviewed package variant;
changed structure requires a distinct reader/writer. Add reviewed text schemas
for other native command or FAFA display patterns. Keep executable identifiers,
dictionary keys and resource paths outside editable text unless their role is
proved independently. Do not translate the whole interned string table.

Portable tests generate their own native packages and cover every supported
flag, incomplete-word crypto, padding, copy-on-write aliases, both manifests,
malformed Zstandard, stream aliases, source mutation, ordinary editing and
failed-export atomicity.

The private real-edition acceptance run imported all six files (567,560,646
bytes) through the normal chunked HTTP API into a disposable application. It
published all 60 documents, 1,083 ordinary editor entries, and 262 graphics.
No-op delivery reproduced all six native SHA-256 hashes exactly. Six ordinary
text edits (dialogue, choice, UI, character name, dictionary and static-Japanese
value) and two normally approved PNG/WebP versions produced eight changed
members. Every one of the 1,303 rebuilt logical members was verified; only the
index, affected main storage and both manifests changed physically. Original
Steam source hashes were checked again unchanged. This complete acceptance run
took approximately 149 seconds on the development machine.

Additional real-corpus proofs changed and reparsed all 799 KS units and all
284 verified FAFA units, and exercised PNG palette/RGBA/grayscale plus WebP
VP8/VP8L/VP8X representative edits. Changed PNG/WebP pixels matched exactly;
the tested JPEG edit failed explicitly as nonrepresentable. Private reports
are kept under `.artifacts/sakanagl-tests` and contain no committed game assets.

No codec proof replaces checking fonts, line layout and branch behavior in a
separate legitimate game copy; this development workflow never runs the game.

Primary source pins and license notices are in
`plugins/sakanagl/SOURCES.md` and `THIRD_PARTY_LICENSES.txt`. Engine-tool or
extractor licenses do not grant rights to redistribute the game's content.
