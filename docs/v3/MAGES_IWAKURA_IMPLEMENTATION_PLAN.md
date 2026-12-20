# MAGES / IWAKURA ARIA Demo — native implementation

Historical implementation and acceptance record for the former `mages` package,
subsequently archived/replaced. The named MES/SC3/image capabilities, source
profile, test totals and corpus results below do not declare current support in
`vn_mages_container`. Current scope follows the
[rewrite status](../development/game-plugin-rewrite/STATUS.md) and
[new plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md).

Scope: the supplied Steam demo in `Iwakura Aria Demo`, inspected as inert bytes.
Own plugin namespace `mages`; public plugin API2 / SDK2.16, Archive/Image API1,
Format API1. Independent MPK files are `GameSource` values; no artificial
multi-file package and no core title conditional. Core, SDK, registry, existing
profiles and user data are outside this implementation's edits.

1. Pin all 17 MPK2 archives and preserve native numeric IDs, repeated names,
   uncompressed flags, 64-bit absolute extents, gaps, aliases and trailing bytes.
   Logical host names use `native-id/name`; native record names never change.
   Changed files append at native 2048-byte alignment. No-op is byte-exact.
2. Parse typed MES1 directories and messages in the English bank; preserve
   every native ID, absent-language 0xffffffff slot, system/debug record and
   control operand. Changed strings append and only selected offsets change.
   The parallel MES00 bank and all SC3 instructions/addresses remain exact.
   The profile is edition-pinned, not a universal SC3 opcode interpreter.
3. Retain the MIT Iwakura character table and opaque native control grammar.
   Controls appear as protected `[m:hex]` markers. No expression evaluation,
   Unicode fallback, normalization, injection or hidden transliteration.
   Polish diacritics are absent in the original table; export rejects them.
   Extending the bitmap font is a separate native-format project.
4. Use public RasterImageCodec for PNG/WebP, stable atlas views, alpha,
   geometry, metadata and lossless WebP changes. MVL1 is explicit passthrough.
   Validate grayscale font/mask sample semantics before changed-image acceptance.
5. Portable independent fixtures cover directory corruption, aliases, offsets,
   snapshots, IDs/holes, typed expressions and glyphs, control injection,
   choices/nonblank messages, image geometry/metadata and bounded streams.
   Check every stage with targeted tests; complete native corpus once at
   family acceptance, including independent changed-output readback.
6. Normal disposable host import, finalization, editor changes, approved image,
   no-op and changed native ZIPs. Verify every native member and source guard.
   Never mutate user projects, ISLAND or If My Heart Had Wings. Root owns
   registry/integration changes and managed application restart.

Read-only findings: 17 MPK2 archives; 19 SC3 members and 19 MES1 counterparts in
each language bank. Each bank has 1831 native records; MES01 has 48 absent
offset sentinels. Graphics include 87 PNG and 82 WebP records, with 36 MVL1
metadata members. Numeric runtime version is unknown; MPK2/MES1 are wire
versions. Native font atlas is 4096×6694 and requires stable tiled views.

## Scoped acceptance

Portable generated fixtures: **23 PASS**, normal generated disposable host:
**3 PASS** (20.553 s), scoped Ruff and diff whitespace checks PASS. Portable
fixtures contain no proprietary story, artwork, font bitmap or runtime bytes.
The host tests exercise catalog registration, import replay, finalization,
ordinary editor changes, approved WebP output and atomic glyph rejection.

The complete read-only 17-MPK corpus passed once in **48.038 s**:

- All **1301** native members independently matched ID/name/bytes; all 17
  archives had byte-exact no-op. Six changed archives retained every native
  member and all old bytes except selected 24-byte extent fields.
- All **38 MES1 banks/members** had both exact no-op forms (76 checks).
  MES00 exposes 1831 present records and MES01 1783; 48 missing slots remain
  absent. Ten changed English-bank members matched complete independently
  constructed expected native bytes, including IDs and directory offsets.
- All **169 images** (87 PNG, 82 WebP), **192 stable spatial views**, and
  **338 exact image no-op** passed. Every view matched a separate Pillow crop.
  Five changed image/sample categories passed independent pixel readback,
  including native L8/LA8 sample-mode preservation and the large font atlas.
- All **19 SC3** header bounds were audited without interpreting code. SC3
  bytecode, the parallel bank, MVL1, font metrics, shaders and media stay native.
- Source SHA256, sizes and mtimes remained unchanged. No game, DLL, VM,
  expression, provider or vendor extractor executed.

Private receipts: `.artifacts/mages-tests/portable-proof.json` and
`corpus-proof.json`.

The complete real-profile disposable host passed in **72.210 s**:

- All 17 sources / 210590913 bytes uploaded through normal native HTTP intake;
  import/finalization produced 14 nonzero-record document files / 1783 editor
  entries and 192 graphic views. Five zero-record MES documents are kept in
  native inventory without artificial editor files.
- Native no-op preserved all 17 files and the full 17-file ZIP, independently
  checked by hashes. A normal edit in `_system.msb` and an approved localized
  `BG000_01_A.webp` exported through the ordinary host APIs.
- Every native member in changed output and every ZIP entry was checked.
  Exactly those two native members changed; independent Pillow pixel readback
  checked the complete changed WebP canvas.
- An unrepresentable Polish target failed with `encoding`, published no output,
  and left the previous good ZIP unchanged. All original source SHA256, sizes
  and mtimes stayed exact. The successful disposable application closed and
  removed its own temporary data.

Receipt: `.artifacts/mages-tests/host-proof.json`. Earlier interrupted/failed
harness attempts are retained separately in `host-attempt*.json`: a public
pagination limit and assumptions about generated graphic names/list ordering
were corrected to exact workspace-publication identities. Production codecs
did not change after the complete corpus pass.

One interrupted fixture's cleanup was rejected by automatic approval review
(`blocked by policy`); its own path and identity are recorded in
`host-attempt1-interrupted.json`. No workaround or source-directory deletion
was attempted. Root integration owns final release review and activation.

No native game, font coverage extension, text layout or reachable-route
walkthrough is certified. Polish diacritics require a separate font/table
extension; they are rejected by this edition's original character table.
