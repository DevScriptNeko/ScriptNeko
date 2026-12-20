# KiriKiri Z / WAGAMAMA HIGH SPEC Demo

Historical research, implementation and acceptance record for the former
`kirikiri` package, subsequently archived/replaced. The transform/marker/static
signature investigation, named codecs, source profile and recorded corpus/host
results below apply only to that historical snapshot. They are not current
availability, protection clearance or running-game acceptance. Current work
must follow the [new plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md)
and [rewrite status](../development/game-plugin-rewrite/STATUS.md). No archived
transform or protection work was resumed for this documentation review.

This is an additive edition in the existing KiriKiri plugin. NoraToto and Fate
remain separate native variants. No shared SDK, core, registry or locale files
are changed. Native filter, identity, text/image reconstruction, static RSA
admission and full real application acceptance are complete. The source profile
is published; the root agent owns live catalog rollout and consolidated delivery.

## Native identity stage

The supplied Windows demo has KiriKiri Z PE version 1.2.0.3 and KAGEX-family
SCN/PSB3 assets. Its seven XP3 v2 indexes contain 6907 real File records after
excluding seven identical fingerprint-pinned malformed protection markers.
The exact marker payload SHA256 is
`576dc9c433de7a3cae39094f7de4356270dc44fce586de6ce7f561cbdc7e7fb0`;
its advertised 910-byte size and 157-byte segment are never generalized into a
permissive parser rule. The raw record and its hnfn metadata remain intact.

Every hnfn-bound File name is exactly MD5 of the lowercase full original name
encoded in UTF-16LE. The independently supplied hnfn ID equals the paired File
adlr, but many different files have the same ID. Therefore identity resolution
and checksum updates use the native MD5 name plus File slot, never the first
matching Adler32, order coincidence or basename. Native hnfn spelling, UTF-16
unit count, explicit NUL terminator, index order and opaque chunks survive.

`wagamama_names.py` implements this bounded exact mapping and a paired hnfn ID
update. The data archive also has an un-hashed `startup.tjs` compiled error stub
alongside a different hnfn-bound `startup.tjs`. The former receives the explicit
readonly logical alias `__native__/unmapped-startup.tjs`; both physical identities
remain present. This avoids merging a decoy and the active native filename.

Generated tests cover full names, non-BMP UTF-16 units, real checksum collisions,
single-member checksum updates, missing/duplicate names and corrupted metadata.
The existing NoraToto/Fate archive tests remain in the targeted regression set.
`tools/verify_kirikiri_wagamama_names.py` performs real-index admission, streamed
raw archive no-op and complete SHA256/size/mtime source guards without writing
any native corpus or rebuilt output.

## Content filter admission

The native data is not admitted through `content_filter=none` or the Fate trial
filter. A matching short header is insufficient: complete checksum domain,
per-member transform including positional changes, segment/chunk boundaries,
inverse encoding and changed export must be proven before registration.

The public MIT GARbro database contains separate original Japanese, English and
Steam full-game CxEncryption parameters. They are research candidates, not proof
that the demo uses the same values. A newly written pure uint32 arithmetic
recurrence avoids native instructions, code generation and a VM. An independent
1280-case audit validates its budget, RNG state across stage fallback and results
against an independent arithmetic formulation of the pinned public source.
The currently inspected full-game parameters do not match the demo evidence;
they must not be silently selected or used for export. Of the five initially
inferred header masks, AppConfig.tjs and main/version.ks now also match the
entire native Adler32 after XOR 0x59 and 0x01 respectively, and their complete
FEFE mode-1 envelopes yield valid UTF-16 data. The three long-file header masks
remain hypotheses. Neither a plausible header nor a checksum-only mask search
admits a decoder for changed files.

An independent read-only histogram pass covered all 6907 real members in the
seven archives. For each unpacked encrypted member, counts and positional
weights compute Adler32(XOR k) for all 256 k without writing decoded assets.
1428 members have exactly one global XOR candidate matching their full native
Adler32, including the plain technical startup stub. The 1427 hnfn-bound pairs
cover 125 low-seven-bit hash seeds; 81 seeds have more than one mask. Tested
hash-byte, shift, XOR/add/sub folds and constant XOR/add/multiply relations do
not describe the complete set. This rejects those specific simple hypotheses;
it does not prove that the demo uses Cx. Receipts are private
`xor-histogram-proof.json` and `native-callback-proof.json`.

Static native XP3 parser/read evidence establishes the callback interface:
the File adlr is read directly without alteration, the callback receives the
logical uncompressed file offset and complete current read length, and segment
zlib expansion precedes the callback. All inspected real files have one segment.
Public Cx candidates produce identical results across arbitrary read chunks and
their key boundary, but fail full short-member checksums. FEFE/mdf/LZ4 handling
in the public ICrypt post-filter is a subsequent envelope layer; AppConfig's
native checksum covers the FEFE envelope itself. Stock-engine invocation alone
was insufficient. The actual native filter was subsequently found in the EXE's
zlib-compressed internal module, decoded only in memory and never loaded.
Its SHA256 is `95db1ec42d11e6ea9f681f02ba1e3481a964dcd2ecddfb7dd5bd98102d352b08`.
The active custom IStream wrapper reads/decompresses first, then filters actual
bytes read at an absolute uint64 logical position; successful Seek updates it.
The key is exactly the hnfn first uint32, paired with File.adlr by native name.
The split is `(hash & 0x2d3) + 0x4de`, with second key `hash ^ (hash >> 16)`.
Recovered branch orders/table give zero mismatches for all 1244 unique full
Adler/mask pairs. A complete read-only pass verifies all 6907 members' entire
native plaintext Adler32 values with exact source SHA256/size/mtime guards.

The public database is read using a bounded neutral NRBF data reader. It never
invokes BinaryFormatter, .NET object deserialization, reflected types, vendor
extractors or game code. Private inert disassembly likewise never loads a game
module, executes an instruction, writes a decoded executable or evaluates TJS.
Exact reference commits and research results are kept in the private receipts.

## Native reconstruction and acceptance gates

`kirikiri:xp3-wagamama` 1.0.0 implements config
`{variant: wagamama-demo-steam, variant_version: 1.0.0}`. Native hashed info names
survive; only the exactly paired hnfn ID follows a changed plaintext checksum,
and the verified inverse transform uses that new ID. Empty/identical edits are
byte-exact. Changes append payload/index data while preserving original bytes,
opaque metadata, gaps, hidden identities and order. Reconstruction re-derives
wire metadata and fingerprints replacement streams across both passes.

All 16 story files parse as PSB3 with Japanese and English banks. The explicit
`wagamama-demo-steam` SCN variant selects English slot 1 and protects other
banks, speakers, branches, choices and scalar wire bits. Six records carry
numeric controls `%80;`, `%86;`, `%90;`; these remain ordered and are omitted
from search/speech caches, matching all 12 native cache fields. Unknown numeric
commands fail. Exactly 15 reviewed UI/help members provide 491 units through
bounded TJS/INI/help and KAG grammars with a native UTF-16LE FEFE mode-1 envelope.
Framework code and compiled TJS stay opaque. No script or VM is evaluated.

The image inventory is 1006 PNG, 3030 TLG5 and 10 PSB2 PIMG containers. PSB2 has
explicit 40-byte-header admission through `psb2-tlg-layers-wagamama-demo`; PSB3
defaults remain unchanged. Layer IDs, resource aliases, crop/position, order,
alpha and native TLG channels survive. `kirikiri:png-wagamama` preserves the one
native L8 PNG and rejects non-gray/alpha edits to it; RGB/RGBA use the public
raster pixel contract. Existing Nora/Fate grayscale promotion remains unchanged.
No header-only guessed decoder publishes a changed output.

Targeted tests precede the full streaming corpus acceptance, whose changed
outputs require independent native readers/pixel checks. Full HTTP host tests
wait for the root agent's serialized shared-disk window. Game sources are rb-only;
protected ISLAND/IMHHW and previously blocked temporary paths are never touched.
No supplied EXE, DLL, script, game VM or vendor extractor is executed.

External `.sig` files cannot authenticate modified XP3s. The exact 34-file scope
is seven complete XP3s, 26 plugin DLLs and the EXE. Independent static audit
binds XP3 RTTI/vtable to constructor VA436050, then source-open, eleven-byte
magic check, raw/zlib index and File parsing. The active Cx IStream open/read/
seek likewise has no observed sidecar/key gate. No mandatory RSA path was
identified; optional explicit `Window.checkSignature` is not found among
reviewed modules/script metadata and `ENV_PKeyName` is empty. Private receipt
`cx-native-audit-signature-proof.json` records exact offsets and unchanged
guards. This supports native format/host admission, not running-game
acceptance. Sidecars are not exported or re-signed, and no verifier, key or
runtime check is patched.

## Corpus and host acceptance status

The full read-only streaming acceptance passed in 820 seconds, covering all
6907 physical members and seven exact archive no-ops. Thirty-one typed text
members contain 4357 units: 3866 English story/choice units plus 491 reviewed
UI/help units. Every unit was edited to Unicode and reparsed; all sixteen SCNs
also passed independent typed-leaf/order/resource projections. All 3030 TLG5
images and all 122 PIMG resources passed independent pixel readers. The corpus
loaded the earlier lowercase-only PNG recipe; its 1005 PNGs are supplemented
by a separately accepted `image/mask_horizontal_300.PNG` under the final
`*.[Pp][Nn][Gg]` rule. Combined coverage is all 4046 image members / 4158 views,
with exact no-op and independent changed PNG/TLG/PIMG reconstruction.

Changed archive acceptance used source-backed RAM overlays; no large native
output was written. All unchanged File/hnfn wire records and payload hashes in
changed archives remain exact. All seven source SHA256/size/mtime guards are
unchanged. The uppercase supplement also independently checks all 1424 data
members after its one changed image. No previously denied cleanup was retried.

The generated ordinary HTTP host passes import, editor Unicode save, approved
TLG/PIMG versions, native export and atomic missing-control rejection. Its
generated archive subclass omits the publisher warning; production admission
remains pinned to the exact native marker. The source profile is published.

Full real HTTP acceptance through `tools/verify_kirikiri_wagamama_host.py`
completed in **643.249 seconds** after the parent granted the serialized disk
window. Seven inputs total 660204639 bytes. The ordinary host finalized all
31 text documents / 4357 editor entries and 4046 native image members / 4158
views. All seven no-op native files and their complete ZIP were byte-exact.
Normal editor saves changed one English SCN unit and the reviewed
`syslang:TitleCaption` UI field to Polish Unicode. Approved PNG, TLG5 and PSB2
PIMG versions changed three images. Independent native readers checked every
one of the 6907 physical members; exactly these five changed:

- `data.xp3/image/mask_horizontal_300.PNG`
- `data.xp3/main/syslangtext_en.ini`
- `data.xp3/scn/体験版_共通01.ks.scn`
- `evimage.xp3/ev_com_03_large.pimg`
- `fgimage.xp3/会長/会長01_0_1584.tlg`

The changed seven-file ZIP SHA256 is
`e70b2ab768edb8af45af94368fbf3fd60683e5c5f9befa056814bf9382343f1a`.
Missing native controls fail atomically with `control`, no published outputs,
and the previous successful ZIP unchanged. All seven source SHA256/size/mtime
guards and all 34 sidecars remain unchanged. The new temporary application
`tmp3pt2dz3c` closed and was removed normally, with absence checked after exit;
free disk returned to 18274648064 bytes (17.0196 GiB). No previously denied
cleanup path was touched or retried. No runtime startup/font/layout/save test
is claimed; signatures are not exported/re-signed and are stale for changed
archives. Live rollout remains the root agent's separate final integration.

Final portable regression passes all 185 KiriKiri tests in 71.465 seconds,
including existing NoraToto/Fate and generated HTTP hosts. Ruff passes all
plugin modules and new fixtures/tests/acceptance tools. Consolidated private
`acceptance-proof.json` records combined corpus/supplement counts and product
file hashes, together with the final real-host receipt and runtime limits.

The root distribution audit subsequently added `plugins/kirikiri/requirements.txt`
with NumPy 2.5.4, Numba 0.68.0 and llvmlite 0.50.0, exactly matching the existing
manifest/locked runtime. Its source-snapshot requirements-equality check passed.
This installation-only addition changes no native codec code or tested runtime
dependency versions; the private acceptance ledger records its separate hash.
