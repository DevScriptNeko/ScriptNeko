# Malie System — Dies irae Steam

Historical implementation and acceptance record for the former `malie` package,
subsequently archived/replaced. Its CFI research, typed scenario/image support,
profile and recorded corpus/host results below do not declare current plugin
availability or current protection/provenance clearance. Current work follows
the [rewrite status](../development/game-plugin-rewrite/STATUS.md) and
[new plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md). No archived
transform work or game/provider execution was resumed for this review.

## Scope and admission

Implement the supplied Steam edition (app 644540, Malie 1.0.0.5), not an
unverified generic Malie claim. Caller-owned sources are `data1.dat`,
`data2.dat`, `data3.dat` and `data4.cn.dat`. Original installations remain
read only. No game code, VM, executable, DLL or vendor extractor is executed.

1. **Native inventory.** Authenticate complete source streams and parse CFI
   encrypted LIBP directories with structural bounds, unique portable names,
   hierarchy ownership and archive ranges. Confirm layer order and language
   resources from actual content. Preserve shadows and opaque resources.
2. **Text.** Parse typed native symbol/function/label/string/code/message
   segments. Expose only proved renderer text, speakers and choice labels.
   Preserve bytecode, control flow, message IDs and non-display resources.
   Rebuild relocated data references without executing instructions; reject
   unsupported opcodes, invalid references and injected control markup.
3. **Graphics.** Support native raster assets and multi-resolution DZI tiled
   images as complete images, not fictitious independent dialogue images.
   Preserve no-op bytes and unrelated mipmaps, tiles, metadata and shadows;
   changing shared tiles must not silently change another logical image.
4. **Package SDK.** Add versioned `malie:diesirae-steam` game recipe, format,
   package and image codec in the Malie plugin through existing public APIs.
   Core and registration changes are coordinated separately by the root agent.
5. **Verification.** Synthetic hostile inputs and targeted unit tests for each
   codec; complete real inventory, all admitted texts and images; byte-exact
   native no-op; changed text/image independently reopened in native output;
   all untouched native resources hashed; whole package host import/export;
   atomic refusal tests. Large outputs use caller-owned streams and measured
   temporary storage, without copying the complete sources during discovery.

## Initial findings

All four supplied DAT headers decrypt as LIBP using the same CFI transform,
with 1024-byte data alignment. They contain 96,013 physical file records;
most are WebP tiles and OGG audio. `data3.dat` and `data4.cn.dat` contain
native `exec.dat` and `patch.dat` scripts. This is not the Camellia variant
found in older Malie editions. DZI resources contain three explicit mip
levels and can reference tiles belonging to other images, so image writes
need deliberate copy-on-write treatment.

## Sources and licensing

- [GARbro ArcLIB](https://github.com/morkt/GARbro/blob/master/ArcFormats/Malie/ArcLIB.cs)
  and [CFI transform](https://github.com/morkt/GARbro/blob/master/ArcFormats/Malie/MalieEncryption.cs),
  MIT, describe archive fields and the reversible transform. Retain attribution
  and license with any adapted implementation.
- GARbro's inert `Formats.dat` provides the edition CFI parameters; a bounded
  field-only inspection is used, never BinaryFormatter or object construction.
- [Malie Script Tool](https://github.com/crskycode/Malie_Script_Tool) is a format
  research reference only; no license grants copying its implementation.
  Plugin script parsing and rendering are independently implemented and tested
  against the supplied native records.

Runtime rendering, fonts and old-save compatibility are separate acceptance
work, as requested for all native engine plugins. No pass is claimed before
the relevant native and host evidence is recorded in `.artifacts/malie-tests/`.

## Implemented contracts and final scope

The five implementation stages above are complete for the admitted native
edition. The plugin registers Package API2 `malie:package`, Format API1
`malie:scenario` and `malie:ui-csv`, image codecs `malie:dzi` and `malie:raster`,
and profile `malie:diesirae-steam` through the public SDK. Its manifest requires
SDK 2.17.0 and the declared NumPy dependency. GARbro's MIT notice is included
in `plugins/malie/LICENSE-GARbro.txt`; research provenance is recorded separately.

The final logical scope is **4,954 resources**: **4,952 complete image documents**
and two text documents with **40,077 units**. Text consists of 39,945 active
messages, 39 speaker aliases, 50 plain route choices, two native XML-wrapped
choices and 41 UI lookup values. Native choice binding uses the proved
FrameLayer display operation and its typed condition-mask expression. UI values
preserve original keys, native line endings/BOM, shortcut suffixes, aliases and
format placeholders. Six superseded hotfix messages stay read only.

## Recorded acceptance

The private evidence chain is summarized by `final-stage-proof.json`:

- `corpus-proof.json` completed all **5,242** image decodes and byte-exact image
  no-ops in the initial, deliberately wider projection. The final projection
  removes 290 orphan `/tex/` tiles from the user-facing image list. The same
  image and CFI codec implementations remain in use. The original receipt is
  retained unchanged: its harness later selected a background with no shared
  neighbour, so that selection failure is not represented as an engine failure.
- `native-final-proof.json` independently reopened the retained changed native
  outputs, checked **96,011 untouched physical records**, verified changed text
  and pixels, and added a targeted real copy-on-write delta for `15_a.dzi` with
  unchanged shared neighbour `15_c.dzi`.
- `host-proof.json` passed a full disposable application import, normal document
  editing, approved graphic upload, native DAT export, fresh readback, ZIP member
  CRC/SHA validation and actual HTTP streaming. Its ZIP is **3,645,197,096 bytes**.
  The first harness was stopped before a redundant ZIP copy because of disk
  reserve; the same existing fixture was reopened and finished without repeating
  the import/export or copying the ZIP. The complete host was closed normally.
  This large run used the earlier one-text-document projection (39,984 units);
  it is complemented, rather than silently relabelled, by the final deltas below.
- `text-ui-delta-proof.json` changed and independently decoded all 39,945 active
  messages, all 52 route choices and all 41 UI values in one native source-4
  delta. Every instruction byte except typed string-pointer operands, native
  metadata, inactive messages, UI keys/shortcuts and 1,377 unrelated source-4
  records remained intact. It did not repeat image decoding.
- `noop-proof.json` exercised the final package projection and streamed all
  **3,628,698,624 native bytes** into bounded hash sinks. Every one of the four
  DAT outputs matched its original size and SHA exactly, without disk copies.
- Ten generated, deterministic codec/UI/full-host tests passed, including normal
  lazy plugin discovery, both text documents, conditional choices, approved image
  export, true ZIP download and atomic control-injection refusal. Ruff passed
  for all owned plugin, fixture, test and verification-tool sources.

No game executable, DLL, game script, engine VM or vendor extractor ran.
The resource-slot evidence is an inert static string/structure inspection,
not a runtime-playability claim. Fonts, visible line wrapping, interactive
routes and old saves remain an explicit separate runtime acceptance task.

Automatic approval review refused recursive cleanup of two verified private
test locations. Those refusals were respected; no alternative deletion method
was attempted. Their paths and the test-harness interruptions remain in the
private final report so they can be reviewed without confusing them with codec
failures or touching a live project/game installation.

The user subsequently removed the two Malie test locations manually, restoring
the disk window for the remaining acceptance runs. The distribution audit also
added `requirements.txt` matching the existing NumPy manifest/host lock. This
installation-only declaration does not change the accepted codec algorithms.
