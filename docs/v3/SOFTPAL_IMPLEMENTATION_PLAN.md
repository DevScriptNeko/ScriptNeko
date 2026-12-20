# Historical Softpal / T-Script implementation and acceptance

This record summarizes the 16 October 2026 work on the **Natsuiro Kokorolog: Happy Summer trial**, supplied in the `VJ010864_ana_trial` directory. Its former plugin was later archived and replaced. Historical acceptance is specific to that edition and implementation; current requirements are in the [plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md) and [rewrite status](../development/game-plugin-rewrite/STATUS.md).

The complete original journal is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path. Game assets and private proofs are not distributed.

## Edition and architecture

The input had **18 `PAC ` archives and 7,688 physical members**. Index records began at `0x804` and used a 32-byte CP932 name followed by little-endian size and offset fields. Names, order, gaps, tails and original bytes were retained. EXE `1.17.0.0` and `Pal.dll` `1.12.0.0` were product metadata, not universal scenario-format versions.

Package API 2 and SDK 2.16 bound `SCRIPT.SRC`, `TEXT.DAT`, `POINT.DAT` and the native image dependency graph. One logical scenario represented three physical files, yielding 7,686 logical members. Five table types used a reversible `$` transform after the first 16 bytes, retaining an incomplete final word. Archive and package rebuilds streamed to private outputs and published atomically.

The `Sv20` corpus contained **200,531 instructions**, 3,466 labels and 21,258 text records. Initial text-count hypotheses were replaced by semantic classification: **12,548 editable fields**, comprising 12,523 messages, 23 choices and two menu titles. Speaker context was read-only. A broken source operand and its orphan `</s>` remained read-only rather than being repaired silently.

## Safe scenario and image writes

The parser recognized typed, continuous `PUSH` argument patterns and label/control-flow boundaries. Overflowing argument sequences stayed read-only until a real flow boundary. New text used an appended pool and copy-on-write operand references; longer text did not move bytecode or change history IDs. Numeric coincidences were not proof of text references: `0xA0015` indexed UI text, whereas `0x30003` indexed `FILE.DAT`.

Static native-buffer analysis established maximum text sizes of **507 bytes for messages, 251 for speakers and 255 for choices**, after accounting for record IDs and NUL. Choices could not be empty. Existing styles and ruby order were preserved. Logical LF became native `<br>`; typing literal native `<br>` was rejected. Unsupported controls, malformed tags and unrepresentable CP932 failed explicitly. No VM or game code was executed.

The image corpus comprised **2,396 GE/PGD3 images, 20 BMP and 15 TGA**, exposed as 2,431 independent full-canvas views. The GE/PGD3 set included 90 GE2, 722 GE3 and 1,584 PGD3. There were 172 shared bases, with up to 40 children. The largest family totaled 139,262,609 pixels, so the implementation used separate views rather than raising the SDK's 64-million-pixel budget.

A base-image edit rebuilt dependent PGD3 rectangles so unselected logical images retained their original pixels. GE2 edits could use explicitly admitted GE3 reconstruction; unsupported alpha or palette changes failed. The TGA variant retained grayscale data, all four orientations and metadata. BMP retained the supplied palettes, padding, unused indexes and custom two-byte tail without weakening the public BMP reader.

## Acceptance and qualification of later tests

Complete archive, scenario, image and package proofs checked every source member and independent expected output. All 18 no-op PAC files were byte-identical. Mixed message, choice, menu-title, shared-base and child-image edits preserved every unselected logical view and opaque member. Original archive hashes and mtimes were unchanged.

The normal HTTP proof took **1,635.931 seconds**. It imported all 12,548 fields and 2,431 images, rebuilt all 18 no-op archives, exported three text changes plus an approved image, and independently checked the 18-file native ZIP. An encoding failure published no partial output and preserved the previous ZIP. A targeted family/SDK run recorded 133 passing tests and Ruff success.

Two later changes had separately bounded evidence:

- Immutable archive metadata caching reduced a repeated archive check to 11.109 seconds; this did not relabel the earlier 543.699-second full corpus run. A two-view image cache was checked against 216 actual views, all 40 children of a shared base, limit variants and changed content. The original full-image proof remained preserved.
- Final parser restrictions protected overflowing `PUSH` arguments and admitted only logical LF as a new line break. Nineteen targeted tests and a full 12,548-field scenario replay retained the independent expected output hash `8282be84bc4090a2c6de3c8cfb3e2c94b06716934e200539fe868881e24a502f`. The full host test was **not** repeated for those restrictions.

Two fresh-process lazy-plugin/Numba isolation checks passed. Historical rollout reported 30 read/write profiles, SDK 2.16 and unchanged ISLAND access. Private proofs are under `.artifacts/softpal-happy-summer-tests/`; earlier scenario/cache versions were retained to distinguish tested revisions.

## Sources and remaining boundaries

The journal identified GARbro Softpal `ArcPAC`/`ImagePGD` at `b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0` and VNTranslationTools Softpal at `36fbe909d02f2e9bb187443e03e2df595f56bfec`, with their MIT notices. Format correspondence did not authorize copying other implementations or game resources. The journal's then-undecided project-license statement is historical; the current project's license documentation is authoritative.

Source games, saves and preferences were not modified or executed. Font coverage, Polish rendering, layouts, runtime behavior and compatibility with old saves remained separate, unverified acceptance gates.
