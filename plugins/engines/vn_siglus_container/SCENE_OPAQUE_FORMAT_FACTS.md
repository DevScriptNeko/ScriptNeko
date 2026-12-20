# Siglus header92: independent opaque-directory contract

> Documentation review: 27 October 2026. This is a dated format-facts and
> qualification record. Earlier source pins, observations and test results
> retain their original dates and limits; this prose review neither repeats
> native-game checks nor grants rights over referenced code or assets.

Reviewed 2026-10-23, before implementation. This module transports stored
bytes; it does not decode scenes, recover keys, execute scripts or change
protection settings. No implementation, mask, key table or game resource is
adopted. The legal/source gates in the repository remain unresolved for
scene transforms and do not become approved through this transport.

Primary directory witness: morkt's
[ArcSCENE.cs](https://github.com/scientificworld/GARbro-Mod/blob/764651faeeeb98ef1b35e9d264b18af701941aa5/ArcFormats/RealLive/ArcSCENE.cs#L71-L115),
pin `764651faeeeb98ef1b35e9d264b18af701941aa5`, per-file MIT, copyright 2026.
It establishes the 92-byte header, four equal scene counts, UTF-16LE name
offsets measured in code units and scene spans relative to the data base.
Its separate key-query, guessing and transform paths are excluded, including
their constants. Its `.ss` output is decoded data; our names deliberately
end in `.scene-raw` because member bytes remain exactly as stored.

Additional header witness: author
[siglus_rs scene_pck.rs](https://github.com/xmoezzz/siglus_rs/blob/5f358ef1360b0439e92aed2b749e8f25d8721954/crates/siglus_assets/src/scene_pck.rs#L65-L149),
pin `5f358ef1360b0439e92aed2b749e8f25d8721954`. The crate declares MPL-2.0;
the root license and per-crate declaration were checked in the prior
`SIGLUS_SCENE_FACTS.md` review. Header fields describe property/command
record lists, their indexed name lists, the scene name/data lists, a
secondary-transform flag and original-source-header size. No Rust code,
decoder, tolerant read policy or runtime dependency is incorporated.

## Explicit acceptance rules

Only configuration `siglus-scene-header92-opaque-v1` is accepted. The first
word must be 92; signed-negative fields and newer signature/header variants
are refused. All three record groups have consistent counts. Fixed record
and name-index tables use eight-byte entries. Groups appear in native order;
declared tables cannot overlap, run into scene bytes or exceed the metadata
budget. Names have strict bounded UTF-16LE spans inside their own name area.
Scene identifiers must be nonempty portable flat names, without NUL,
traversal, normalization changes or case-colliding SDK output paths.

Stored scene spans must fit the archive, avoid metadata and not overlap each
other. Zero-length spans are preserved when their offset is in bounds.
Stable keys use the original ordinal. Gaps, prefix metadata, ordering,
unreferenced bytes and file suffixes remain opaque and unchanged.

Bounds: 16 GiB source, 32 MiB metadata, 100000 records per list, 256 MiB
per member, 4096 UTF-16 code units per metadata name, 65536-byte I/O blocks.
These are conservative implementation limits, not new producer guarantees.

Flag 0/1 is recorded without inversion or interpretation of scene bodies.
Both permit metadata inspection and raw copying. Neither authorizes access
to plaintext. Other flag values are refused. No Gameexe or EXE reader exists.

## Deliberately restricted rebuild

Empty replacements and byte-identical member streams preserve the exact
original archive. Any different member is rejected before output writing;
there is no guessed append strategy, offset relocation or changed-scene
support. `can_write` describes the implemented no-op rebuild operation,
not general editability. No dialogue/game profile is registered.

Before callbacks the implementation privately captures configuration and
every caller-owned index field. Canonical metadata is reparsed and compared
including exact types and private SDK state. Replacements are captured and
checked before use. Forged fields, unknown keys, stream aliases, invalid
reads/writes, cancellation and source changes receive controlled errors.
The host must still provide immutable source streams: metadata validation
cannot attest same-size opaque payload mutations between independent calls.

Owned synthetic fixtures precede real-source inspection. Local proof output
contains counts, spans, hashes and booleans, never original identifiers,
dialogue, pixels or copied payload files. A successful transport no-op proves
byte preservation only, not dialogue support or modified-game behavior.
