# Artemis / Sakura no Uta Steam demo

Historical implementation and acceptance record. The former `artemis` package
was later archived/replaced; this document does not promise that its named
codecs/profile are available in the current application. The exact edition,
four-file family, recorded corpus checks and unverified in-game limits below
remain historical evidence. Current support follows the
[rewrite status](../development/game-plugin-rewrite/STATUS.md) and the
[new plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md).

Implementation scope: additive support in the existing `artemis` plugin. The
Tanetsumi profile, its native variants and generated regression fixtures remain
available. No shared SDK, core, registry or locale files are changed.

## Versioned contracts

Plugin 1.1.0 uses manifest/package API2 and public SDK 2.16. The original
`artemis:pfs8` 1.0.0 accepts the additional explicit `pfs8-sakura` 1.0.0 strategy.
`artemis:pfs6` 1.0.0 accepts only `pfs6-sakura` 1.0.0. PFS6 has a plaintext payload;
PFS8 repeats SHA1 of its complete independent index, resetting phase per member.
No signature retry or content-based strategy inference is used.

`artemis:sakura-package` 1.0.0 selects the exact configuration
`{"variant":"sakura-demo-steam","variant_version":"1.0.0"}`. Package API2
freezes explicit source/target locale context. This profile requires source
locale `en`: the selected native English slot receives translated UTF-8 text.
The native in-game language label remains English. `artemis:ast` 1.0.0 adds
`sakura-ast2` 1.0.0 with explicit `scenario` or `ui-help` schema and language `en`.
`artemis:image` 1.0.0 retains explicit `png`/`jpeg` configurations.

The fingerprint-pinned profile is `artemis:sakura-demo-steam-en` 1.0.0. Its one
dependent GamePackage requires all four native files, in this order:

| Native file | Signature | Physical members | Bytes |
| --- | --- | ---: | ---: |
| sakuranouta_demo.pfs | pf8 | 1462 | 978867384 |
| sakuranouta_demo.pfs.000 | pf8 | 8149 | 709715829 |
| sakuranouta_demo.pfs.001 | pf8 | 243 | 524796930 |
| sakuranouta_demo.pfs.002 | pf6 | 4 | 511361 |

Each file has its own complete index and footer; they are independent archives,
not concatenated fragments. Edition metadata pins ordered name inventories,
native roles and duplicate names; import profile SHA256 pins the original bytes.
Rebuilt archives remain inspectable because their original hash is not treated
as an invariant of legitimate edited output.

## Native precedence evidence

Read-only executable identity: SHA256
`5c1c1bb65ce95a77fbf97adc22c14f3651b574b5a88f759a0a10e591481613b9`,
runtime Artemis Rev.3257. Native code was never executed, imported, loaded as a
module or written as a decoded executable. A bounded in-memory byte transform
and inert disassembly exposed the native mount routine. Neither transformed
code nor keys are distributed in the plugin.

The PFS parser at RVA `1884a0` loads its own directory first. At `188ef8` it starts
suffix counter zero; `188f10` formats `%s.%03d`; `189064` increments the counter
and `189066` bounds it below 1000. Child loads set the flag at `188f5e` that skips
recursive suffix scanning at `188d78`. The merge at `188fa0..188fe1` finds or
creates the destination entry by name using `189150` and unconditionally replaces
the physical filename, offset and size. Thus base < .000 < .001 < .002. No file
timestamp or publisher assumption establishes this order.

The four duplicate names are `pc/cn/conf/btn.png`, `pc/tw/conf/btn.png`,
`script/00_op_04_2.ast` and `script/02_abend_rn02_1.ast`. Each has one effective
logical member, backed by .002. Earlier physical copies remain untouched native
members in the base PFS. Logical keys derive from exact native paths and remain
stable after edits. Physical slot order, original names/unknown words/footer,
aliases, gaps, trailers and all hidden duplicates survive rebuild.

## Typed text and images

The package contains 9858 physical and 9854 effective members. Editable roles
are 167 AST2 scenarios, two English `lang.uihelp` tables and 2197 PNG/JPEG images.
Twenty-seven identical 58-byte AST2 empty stubs remain valid zero-unit documents;
they are never replaced by heuristic extracted text. Dialogues, displayed names,
save titles and typed choice labels are separately identified. Speaker identity,
language banks, inline commands, ruby/font commands, voice/file IDs, conditions,
labels, jumps and choice routes remain outside editable spans. No Lua VM runs.

Only literal spans in the selected native bank can change. Every replacement
is reparsed, checked for identical unit IDs/order/speaker routing, and recreated
from the original through the canonical typed writer. This rejects arbitrary
changes to code, formatting, hidden text slots or empty stubs even if a supplied
replacement parses. Technical Lua/ASB/animation/audio/fonts/shaders stay opaque.

Native PNG inventory includes 402 L8 and 8 LA8 images. Their writer preserves
original IHDR/sample mode and metadata, requires equal RGB channels in edits,
and rejects alpha for L8. Other PNG modes use public native raster behavior.
Large image canvases are represented by stable spatial views and reconstructed
at original dimensions. JPEG changes require the public exact-pixel contract;
edits that cannot survive native JPEG encoding precisely fail explicitly.

All changed logical members are validated before any caller output is touched.
The four rebuilt physical files are staged, independently re-inspected and every
physical member is compared, including hidden copies and globally re-keyed
retained PFS8 payloads. The host owns streams, admission and atomic publication
of the complete group. Source and replacement snapshots are rechecked before
and after publication.

## Acceptance and receipts

Portable tests cover both PFS strategies, full no-op, numerical precedence,
changed base/PFS6 winner, native hidden copies, stubs, typed Unicode edits,
gray sample semantics, context/stream/source mutation and noncanonical edits.
The generated complete HTTP host exercises ordinary document finalization,
translation edits, approved graphic versions, all four outputs and atomic
placeholder rejection. Existing Tanetsumi tests remain part of the regression
set. These are generated fixtures without proprietary game bytes.

`tools/artemis_sakura_metadata.py` records read-only SHA256/size/mtime guards and
bounded image-header facts. `tools/artemis_sakura_corpus_verify.py` performs the
single full family acceptance: all physical member readback via an independent
wire reader/cipher, exact no-op at archive/package/text/image layers, each image
view compared against Pillow, changed native text bytes and image pixels, and
all-member changed package readback. Private receipts live under
`.artifacts/artemis-sakura-tests/`.

`tools/artemis_sakura_host_verify.py` is the complete isolated real HTTP host
acceptance, requiring 12 GiB free and a serialized shared-disk test window. It
imports the exact profile, finalizes every document, verifies no-op PFS and ZIP,
edits a winning .002 AST plus an approved .002 graphic, independently checks
every physical member, and checks atomic failure preserves the previous ZIP.
Game files are rb-only, protected ISLAND/IMHHW are outside the task, and no game
EXE/DLL/script/VM/vendor extractor is run. The unrelated blocked temp directory
is never touched. The application fixture owns only its newly created test root.

The complete real HTTP acceptance passed in 665.57 seconds on 2026-10-18:
169 native text members, 2197 graphics/2287 views and 24827 finalized editor
entries. All four no-op archives and their complete ZIP are byte-exact. The
changed group independently preserves all 9858 physical members except the
selected winning .002 text and PNG, whose Unicode text and pixels match the
requested edits. Placeholder failure publishes no output and retains the prior
ZIP unchanged. Source SHA256, size and mtime guards remain exact. The fixture's
own temporary application closed and was removed normally; 17.08 GiB remained.
The private `host-proof.json` is the acceptance receipt.

## Limits and provenance

PFS indexes <=32 MiB; count <=100000; member <=256 MiB; native archive addresses
remain uint32. Package <=16 GiB; editable replacement <=64 MiB, aggregate <=4 GiB.
Binary reads/writes are <=1 MiB. Physical staging is about 2.21 GB per group;
complete host workspaces and retained exports require additional space. Full
corpus runs are reserved for family acceptance; edits use targeted tests first.

Loose movies, runtime and executable files are outside this localization package.
Static UTF-8/schema proof is not a runtime font/layout walkthrough. Native font
coverage, interactive choices and translated UI layout remain unverified.
Sources and reference licenses are recorded in `plugins/artemis/SOURCES.md`.
