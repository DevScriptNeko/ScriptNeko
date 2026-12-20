# Summer Pockets REFLECTION BLUE: two explicit local options

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

This inert, data-only SDK 2.20 package has no Python entrypoint, game asset,
font, executable, key or upstream implementation. Package version 1.1.0 offers
two independently versioned recipes. Both the package and engine remain
disabled by default; the package does not activate or install an engine.

The edition is the user's Windows selection 3418571/build 22108909, PE 1.4.2.1.
Steam names the source-documented SCRIPT dialect, not verified distribution
metadata. Both catalog entries therefore declare distribution `unknown`.
No VNDB identity is guessed.

## Verified partial native export

`steam-dialogue-fixed-1-4-2-1`, profile 1.1.0, covers one SCRIPT archive and
308 verified CZ0 images in `files/image/MOVCG.PAK`. Both sources pin
`vn_luca:pak` 1.1.0, variant `luca-pak-xxh64-v1`, strict UTF-8 names and full
physical-source SHA-256. No other image archive receives writer coverage.

The 421 bytecode members contain 288,340 records and 97,252 readable EN units.
Of these, 501 control-containing fields remain **read-only**; 96,751 literal
fields accept changes only with exactly the same encoded byte count. Growing,
shrinking and explicit empty text targets are refused because complete local
and cross-file relocation is unqualified. Six other or unqualified SCRIPT
members have exact exclusions and literal passthrough rules. They are not
counted as six excluded dialogue files. No speaker extraction is inferred.

MOVCG uses `vn_luca:cz` 1.0.0, explicit `cz0-summer-rb-v1`: 68 indexed8,
83 RGBA32 and 157 tag248 images. Replacements keep canvas geometry; tag248
keeps its native RGB palette and admits only representable alpha changes.
All 308 images passed public decode, empty/equal byte-exact no-op, and three
owned native changes, one per depth group. All 308 rebuilt members were reread
with raw checksum verification. Headers, palettes, unselected members and
source body remained unchanged. No game runtime was executed.

## Full qualified CZ and SCRIPT preview: native export disabled

`cz-script-preview-1-4-2-1`, profile 1.0.0, declares all 10,847 recognized CZ
images in ten fingerprinted image archives plus the same 421 SCRIPT members.
All eleven sources pin `vn_luca:pak-descriptor-view` 1.0.0 and explicit
`luca-pak-descriptor-view-v1`. This archive codec is read-only: native export,
including a no-op archive export, is disabled by host preflight and by the
codec itself. Additional descriptor tables and optional metadata are retained
without guessing their writer dependencies. Image editing capability does
not override the archive's read-only contract.

Each source selects an explicit CZ0/1/3/4 variant. Majority rules exclude every
literal rare variant, which receives its own pinned rule; tag248 uses its
qualified variant. There is no automatic header dispatch. Three opaque image
members and six other SCRIPT members are passthrough. The public metadata-only
binding proof gives 10,847 image, 421 dialogue, nine passthrough, no ambiguous
or unmatched member and no unknown member imported as an image or dialogue.
Every metadata SHA matches the prior full raw-checksum scan.

Header coverage alone does not prove decoding. The completed disjoint native
qualification covers all 10,847 images: 10,656 decoded by the frozen ordinary
codec, 190 by dedicated tag248 proofs and one by the large-atlas proof. The
191 expected frozen-codec refusals match those dedicated ordinals exactly;
no image remains uncovered. The low-level checks cover 7,593,343,056 pixels
and 4,674,247,308 raw member bytes with unchanged sources. The only canvas above
the earlier 32-million-pixel cap is one 6,144 by 7,680 CZ1 atlas. Its dedicated
public proof verified all twelve tiled PNG views, exact empty/equal no-op and
one existing-palette pixel edit. The bounded reader now admits at most
64 million native pixels; SDK frame and aggregate budgets still apply.
These checks are distinct from a full host import of every image, and none
certifies game runtime or grants writer support to the read-only archives.

## Fingerprints and evidence

All sources have full physical-file SHA-256 fingerprints. SCRIPT.PAK is
15,728,908 bytes with SHA-256
`09b4feaac95fd304cc3c618c69909e455e16d4c011f87d382cc4d23812b655e5`;
MOVCG.PAK is 183,349,248 bytes with SHA-256
`3903ccb89832420396b9f555e1169f281d230001dde37c3d8cacb3e42c3725d6`.
Different bytes fail edition admission before archive inspection. Broad rules
therefore do not admit members from another release. Complete source hashes,
file identities and metadata remained unchanged during local qualification.
No original or derived resource is distributed with these recipes.

Private aggregate evidence lives under
`.artifacts/game-plugin-rewrite-summer-inner-20261022/`:
`public-script-proof.json`, `movcg-public-proof.json`,
`preview-image-binding-proof.json`, `preview-public-binding-proof.json`,
`cz-tag248-proof.json`, `cz-large-atlas-proof.json`, the full-run
`all-cz-native-decode.json` census and disjoint `cz-combined-coverage.json`.
Publication status is tracked in
`docs/development/game-plugin-rewrite/STATUS.md`.

Other image families, fonts, movies, audio, arbitrary text lengths, unqualified
inline controls, inferred speaker context, full-game export and runtime
acceptance are outside these recipes. Readable control fields are not counted
as editable coverage. The preview is full **CZ scope**, not all graphics.

Format facts and license distinctions are in
`docs/development/game-plugin-rewrite/SUMMER_POCKETS_INNER_SOURCE_FACTS.md`.
The author's primary Steam-dialect witness is
[SummerPocketsRB.py](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/data/SummerPocketsRB.py),
with framing and relocation facts in
[script.go](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/script/script.go)
and [entry.go](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/script/entry.go).
No external implementation was copied, adapted, imported or executed.
The MIT license covers this original metadata and synthetic tests; fingerprints
do not grant ownership or permission to publish game resources or translations.

The native 1.2.0 option adds local edits for the native 522 BGCG and 118 SYSCG2 images. It requires LUCA 1.16.0 and the exact edition fingerprints. For read-only access to the broader CZ collection, select the preview recipe. The original writing recipe remains available to previously bound projects.

Version 1.3.0 reads the original local voice roster and assigns authored English names to 42,355 lines with a unique speaker mask. Ambiguous and unvoiced lines stay unassigned. Existing editable text still requires the same native byte count, and the source voice metadata is preserved. Requires LUCA 1.17.0.

Version 1.4.0 prefers the literal authored `@name@` display label, then uses the native voice roster when it yields one speaker. This supplies 69,420 sourced labels. An edited body must retain its literal name token and native byte count. Requires LUCA 1.18.0.

Version 1.5.0 adds 178 existing indexed CZ2 glyph atlases. Font metric archives and palettes are kept as supplied. Glyph insertion and code-page remapping are outside this recipe. Requires LUCA 1.19.0.

Version 1.6.0 supports variable encoded length for qualified fields. Native scenario branch addresses and bookmarks are relocated by reference to original commands. An authored source name and other language values remain untouched. Requires LUCA 1.20.0.

Version 1.7.0 adds 6,374 existing CZ images in CHARCG, MANUAL and MANUAL_DECK. Native linked image IDs and coordinates stay fixed. Requires LUCA 1.21.0.

Version 1.8.0 adds 3,116 still images in four archives. 409 records with unqualified optional flags and three other native records pass through unchanged. Requires LUCA 1.22.0.
