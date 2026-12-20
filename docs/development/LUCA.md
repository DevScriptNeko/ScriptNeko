# LUCA / PROTOTYPE native plugin

> **Historical adapter documentation — reviewed 27 October 2026.** The implementation described below belongs to the engine packages retired from active discovery in the 22 October 2026 rewrite. Its plugin IDs, versions, profiles, registrations and test paths describe that earlier implementation; several cited files are absent from the active tree. They do not establish support in the currently installed rewritten plugins. Use the [current plugin standard](NEW_GAME_PLUGIN_STANDARD.md) and each installed plugin manifest for present capabilities. The retained format facts and recorded checks remain historical evidence.

`plugins/luca` is an ordinary Plugin API 2 provider using public Game Asset
API 1 and Format API 1. The host has no LUCA branch or executable dependency.
The bundled profile is `luca:summer-pockets-rb-steam-en`, version `1.0.0`.
It pins thirteen source files by SHA-256, including SCRIPT/PARAM and eleven
image PAKs. This specific Steam edition uses LUCA, not SiglusEngine.

## Archive representation

`luca:pak` version `1.0.0` requires exactly:

```json
{"variant":"prototype-pak-v3","variant_version":"1.0.0",
 "table_offset":44,"entry_mode":"native"}
```

The table offset is an explicit per-container fact; the supplied image PAKs
use offsets 44, 52, 56 or 64. The codec never searches for a plausible table
or executes a game-specific callback. `entry_mode: "images"` assigns virtual
`.cz`, `.mvt` or `.bin` names from bounded signatures. Numeric native IDs and
original UTF-8 names remain in the wire index. No names are added to unnamed
archives and no exported archive entry becomes a PNG surrogate.

The writer preserves the header, opaque bytes, physical gaps, unmodified
members and native trailer. Offsets remain in block units; the first native
payload stays at the header boundary. Identical aliases share their original
payload; editing one splits only that occurrence. The complete output layout,
alignment and uint32 representation are checked before touching the output.
Members are bounded to 256 MiB, headers to 8 MiB and aggregate archive data to
16 GiB. Malformed geometry, partial overlap, unsafe/colliding names, unknown
configuration fields and changed directory snapshots fail closed.

## Coupled scripts and identity

`luca:file` is the public `SingleFileArchiveCodec`, with configuration
`{"member_name":"SCRIPT.PAK"}`. It supplies the whole native script archive
to `luca:script` version `1.0.0`:

```json
{"variant":"summerpockets-rb-script-en-v1","variant_version":"1.0.0",
 "characters":{"native immutable speaker name":"Display name"},
 "speaker_overrides":{"48/44":"Original active-language speaker"}}
```

This is one document, deliberately. Independent per-scene documents cannot
safely relocate a FARCALL in another unedited scene using the normal host
contract. A coupled document keeps that dependency inside the same atomic
format render and ordinary host verification. The supplied archive contains
421 instruction streams and six opaque metadata members. Its 97,488 units
fit the public 100,000-unit document budget; a larger edition needs a reviewed
representation, not an increased limit hidden inside its plugin.

The 64 MiB script budget also applies to the sum of logical instruction
streams, counting every alias before allocating their parsed copies. Extracted
UTF-8 text, names and speaker context share a separate 64 MiB aggregate budget.
A small physical PAK therefore cannot amplify shared streams or repeated
context mappings into unbounded memory use.

Length-framed instructions are read as data. The adapter exposes the active
English operands of MESSAGE, SELECT, LOG_BEGIN and VARSTR_SET, and the typed
single system-dialog operand of DIALOG. Native Japanese/Chinese operands,
expressions, flags, task IDs, voice IDs and other opcodes are retained. The
explicit RB opcode numbering is not interchangeable with original Summer
Pockets. Unsupported address-bearing opcodes require a new schema.

Text keys use native member IDs and instruction ordinals, so text growth does
not change identity. Every local GOTO/GOSUB/IF and cross-scene JUMP/FARCALL is
resolved to a validated target instruction (or its terminal boundary). The
writer computes all new positions and patches all references before native
PAK reconstruction. It validates the resulting document and expected text
values after encoding. Unknown destinations, non-boundary jumps, truncated
operands and unrepresentable lengths stop the operation.

The native `@name@text` envelope is presented as a text unit plus a grouped
name unit. An immutable Japanese name identifies the group; missing native
names use the instruction anchor. A group's initial displayed value is the
most frequent English spelling. Renaming a group updates all its native
English occurrences, including existing debug variants. With no name edit,
each occurrence retains its exact original spelling. `Unit.speaker` uses
the immutable native name and optional profile display mapping, rather than
the newly translated spelling; changing a name therefore preserves host unit
identity. Empty dialogue remains a stable unit; empty speaker names and
injected speaker delimiters are rejected.

Some active English occurrences have a named prefix while their Japanese
operand has none. `speaker_overrides` pins those contexts to native member ID
and zero-based instruction ordinal (`member/instruction`), independent of the
editable English spelling. The bundled profile explicitly covers all 42 such
occurrences. Overrides cannot replace an available native name or attach to
narration, non-text instructions or absent anchors; invalid mappings fail
closed. Both context mappings are frozen into the document snapshot.

Native dollar commands, choice separators and conditional expressions must
remain in their original order and value. UTF-8 and UTF-16 literals retain
their declared representation; encoded lengths and instruction lengths must
fit their native 16-bit fields. There is no truncation, encoding replacement
or silent dropping of an unrepresentable translation.

The supplied `_scr_label` is pre-existing diagnostic metadata with stale
source offsets/line numbers; it is not used to discover or resolve executable
branches. It is preserved byte-for-byte with the other opaque metadata. Real
branch addresses are validated directly against their actual instruction
streams. The plugin does not claim to repair unrelated pre-existing symbols.

## Artwork

`luca:cz` version `1.0.0` uses:

```json
{"variant":"summerpockets-rb-cz-v1","variant_version":"1.0.0"}
```

It reads native CZ0/1/3/4 and writes the corresponding native representations.
Large canvases become stable spatial PNG views; export reconstructs the same
native geometry. Edits are exact RGBA, without resampling or quantization.
Native header geometry and opaque data remain in the snapshot. Palette
handling, color-depth promotion and variant-specific restrictions are
documented beside the codec and tested on generated fixtures. MVT animation
streams and unknown members remain passthrough. Font CZ2 packages are outside
this recipe and are not passed to the still-image codec.

Standard indexed8 CZ0/1 grows its palette exactly and, if necessary, promotes
to the verified native 32-bit representation. The proprietary depth marker248
retains its native palette representation: new colors may use free entries,
but more than 256 required colors is explicitly nonrepresentable. Its unknown
promotion semantics are not guessed and colors are never quantized silently.

The LZW reader validates block counts, compressed-word counts, native expanded
lengths, reserved codes and output budgets before expansion. Dictionary spans
reference already emitted bytes; there is no recursive phrase expansion or
unbounded dictionary-string cache.

## Extending and verifying

Add a new fingerprinted profile for another verified edition. Reuse an
existing codec variant only after checking its archive layout, opcode
numbering, operand schemas, branch semantics and raster representation. A
different wire layout gets a separate named/versioned strategy in the plugin;
do not add a filesystem path, engine test or compatibility fallback to core.
Follow [Game Asset SDK](GAME_ASSET_PLUGINS.md) for registration, source groups
and normal import/export validation.

Portable tests use independently generated PAK, multilingual bytecode and CZ
fixtures. They cover no-op byte identity, alignment, alias splitting, opaque
data, Unicode, empty strings, names, all selected text roles, cross-scene and
local relocation, inline-command preservation, bad inputs and installed-host
atomic delivery. Real-game evidence is private under `.artifacts/luca-tests/`.
The game installation remains read-only. Native file acceptance is separate
from in-game fonts, line wrapping, save compatibility and gameplay testing.

The complete read-only corpus passed byte-exact reconstruction of thirteen
PAKs, all 97,488 text units changed to Unicode, 96,847 empty text edits and
preservation of all 9,462 branch targets. All 10,847 native CZ images (11,068
views) passed the streaming codec census. The ordinary host separately
imported the whole SCRIPT and PARAM plus one complete SYSCG2 image archive:
97,488 editor entries, 118 graphics, six text-role edits, an approved PNG and
native export/readback. The full image library was not simultaneously imported
into the host; the streaming census avoids tens of GB of disposable copies.

The former primary-source inventory and MIT notices remain in the maintainer
reference archive. They are not an active distributed plugin. Before porting,
identify upstream sources and retain the required notices under the
[historical-implementation policy](../PLUGINS.md#native-assets-and-historical-implementations).
