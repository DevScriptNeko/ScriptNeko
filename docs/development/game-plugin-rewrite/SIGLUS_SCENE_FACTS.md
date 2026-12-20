# Siglus SceneEN: layers, string table and a proposed narrow contract

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Reviewed on 22 October 2026. This stage records **sources and a proposed contract**. It adds no codec, dialogue profile or authorization to reverse an unresolved local-game layer. [Legal boundaries](LEGAL_AND_SOURCES.md) and the earlier [Siglus/AQUAPLUS facts](SIGLUS_AQUAPLUS_SOURCE_FACTS.md) apply. No author's implementation, engine, compiler or decompiler was imported or executed. No EXE, secret database or local scene body was read.

## Gate outcome

The LZSS grammar and separate indexed UTF-16 table are sufficiently concrete for independent parsers and synthetic tests. Compression alone is not evidence of DRM. However, an additional-key flag of zero excludes **only the second XOR stage**, not the fixed scene layer or string transform. The functions of the latter mechanisms in this edition remain incompletely established: sources describe their behavior as encryption/angou but do not settle their access/copy-protection purpose. A public constant, simple XOR or absence of a secret does not replace that assessment. Neither automatic DRM classification nor automatic permission based solely on reversibility is justified.

A separate technical gate concerns **dialogue classification**. The string table also contains command values. `CD_TEXT` does not directly take a string ID: its operand is a read flag and the text comes from the stack. Reading every string is therefore not a complete dialogue import. Neither gap permits guessing keys, opcodes or offsets.

## Sources and licenses

These are public author implementations/documentation, **not an official SiglusEngine specification**. The intended use is independently recorded format/behavior facts, without copying/adapting code, tables, comments, fixtures or dependencies. Prior exposure is disclosed; this is not a formal clean-room claim. Exact source links are retained below.

| Source and pin | Reviewed files and licensing scope |
| --- | --- |
| scientificworld/GARbro-Mod `764651faeeeb98ef1b35e9d264b18af701941aa5` | `ArcSCENE.cs`: full per-file MIT, morkt 2026. Reader separates directory, fixed layer, extra key and LZSS. No `GuessKey`, lookup or key tables adopted. |
| xmoezzz/siglus_rs `5f358ef1360b0439e92aed2b749e8f25d8721954` | `scene_pck.rs`, `lzss.rs`, `scene_stream.rs`; no separate notices at inspected file starts. `siglus_assets/Cargo.toml` declares MPL-2.0; `siglus_scene_vm/Cargo.toml` inherits it from the workspace. Root `LICENSE-MPL-2.0` reviewed. No runtime or secret-recovery modules adopted. |
| Jirehlov/SiglusSceneScriptUtility `85700715aed8695a95183bb973f981a61ae9d9c7` | `manual.md`, `dat.py`, `textmap.py`, `scene_dat.rs`; no per-file notices at inspected starts. Root LICENSE expressly offers `Unlicense OR 0BSD`, contributors 2026. The author describes independent compilation reproduction; that implementation is not adopted. |

Older hiroshil/SiglusEngine `82cf34e37ced71c8638f5eaf449136fa3722e76d` remains an earlier witness to stage separation. No established license in that tree permits treating it as a library. This analysis needs neither its code nor DLL/key-list workflow.

## Layers and knowledge boundaries

| Stage | Behavior established by sources | Function established or unresolved |
| --- | --- | --- |
| Clear PCK directory | Header `0x5c`, name/position tables; extra-key flag at `0x54`. UTF-16LE names use code-unit offsets; scene positions are relative to the data base. | Record addressing, without decoding scenes. Matching directories do not prove bodies or dialogue. |
| Fixed outer scene layer | Repeated public 256-byte mask, position reset per chunk; reversible byte-wise XOR over the stored scene before LZSS reading. | Changes the whole chunk representation, including the compression header. No account, activation or device input in the reviewed path. Its protective purpose is not sufficiently established by the sources. |
| Optional second stage | Additional repeated 16-byte material, required for a nonzero flag. | The author's README explicitly associates the secondary key with protected resources. No acquisition, guessing or databases inspected/implemented. |
| LZSS | Eight size bytes and literal/reference tokens, without a secret. | Repetition compression; no authentication or licensing check in this token grammar. |
| String table | Separate index pairs and UTF-16LE code units. In the XOR form, the mask depends only on string ordinal and dialect parameter. | Documentation establishes an engine parameter and a plain form, but does not bind this SceneEN to a parameter or settle the transform's protective purpose. |

ArcSCENE `TryOpen`/`OpenEntry` separates the first stages. Its public mask table is not copied into this document or a new codec. The utility manual, lines 158–164, separately describes string multiplier `0` as plain and typical XOR multiplier `0x7087`. That option neither disables package compression/layers nor patches the EXE. A wrong parameter can produce a structurally valid file with unreadable text; readability or MDL heuristics are not reliable variant identification. The siglus_rs README also distinguishes the secondary key from historical plain/XOR strings.

## Independently describable LZSS contract

LE32 at offset `0` is stored size **including the eight-byte header**; LE32 at `4` is expanded size. One flag byte controls eight tokens, LSB-first. Bit 1 gives a one-byte literal; bit 0 gives an LE16 reference token. Its upper 12 bits are backward distance and lower four bits plus two are copy length. Copies may overlap their own output. Zero distance or references before history are invalid.

The source has a separate lenient function; **its boundary tolerance is not admitted**. An independent contract requires exact bounds, exact expanded size, no implicit trailing data, allocation/ratio/operation limits and cancellation. No CRC has been identified. Literal-only writing is a possible independent encoding of the grammar, but larger output does not prove safe relocation of the whole PCK.

## Decoded scene and references

The reviewed source describes a **132-byte header / 33 LE i32 fields**, with offsets relative to the decoded scene start.

| Offset | Field |
| --- | --- |
| `0x00` | Header length |
| `0x04`, `0x08` | Bytecode offset / byte length |
| `0x0c`, `0x10` | String-index offset / count |
| `0x14`, `0x18` | String-data offset / count |
| `0x1c`, `0x20` | Label-list offset / count |
| `0x24`, `0x28` | Second label-list offset / count |

Later fields address command labels, properties, command/property names, call-property names, namae and read flags. Validate and preserve every range even if it is not edited. String indices are LE i32 offset/length pairs measured in **16-bit code units**, not bytes. The ID is the pair ordinal, not physical string order. The XOR mask is the low 16 bits of `multiplier × ID`, applied to every code unit of that string. Runtime reading stops at NUL; never discard the unanalysed remainder of an indexed span.

The author's reconstructor places string data separately from bytecode, writes indices by ID, then copies bytecode and other sections. This supports table indirection, not writer completeness for every variant.

Text identification requires correct instruction boundaries and knowledge of the stack producer. Do not scan bytes for `CD_TEXT` or classify all strings as dialogue. Optional read flags after commands are another dialect difference; the source also shows mixed scenes and ambiguity in local interpretation. Do not transfer runtime fallback behavior into the editor. The author's textmap distinguishes dialogue/name/other through instruction traces, not UTF-16 properties alone.

## Proposed minimum independent reader/writer

This proposal requires integrator agreement and is not an implementation at this checkpoint.

1. **Metadata-only PCK gate:** explicit clear `0x5c`, flag 0, matching counts, bounded tables, safe unique names and nonnegative disjoint spans. Preserve every other byte. Do not read bodies through a reversed mask. Reject flag 1 and never choose the variant from the extension alone.
2. After separate qualification of both transforms, use explicit configuration, bounded LZSS, strict header 132 and validation of all sections, indices, code units and aliases. Never choose plain/XOR from readability. Call the initial projection *indexed strings* until dialogue use is proven; it is not a full-game translation profile.
3. Admit dialogue only after complete, unambiguous static parsing of a confirmed dialect and known static string producers/consumers. Execute no VM, commands or expressions. Unknown opcode/ABI, or reuse of an ID as filename/command/expression, requires diagnostics and read-only treatment of the affected string. Do not resume scanning from a guessed boundary.
4. An initial **fixed-layout writer** may require identical UTF-16 code-unit counts. Preserve IDs, indices, bytecode, labels, other tables and every unselected byte. Preserve original LZSS flags/references only if the target satisfies all original copy relations; then change literal bytes alone and validate the whole output. Reject unrepresentable targets explicitly. This method moves neither inner nor outer spans.
5. Growing string tables and literal-only recompression are a **separate later contract**. Establish all scene sections, outer references, additional-source placement and PCK integrity. GARbro's `CanWrite=false` and another tool's successful rebuild do not replace that evidence. Do not assume appending scenes after EOF is safe.

Every future writer requires canonical raw reparse; strict comparisons of private fields/types; stable source/scene/string-ordinal keys; protected controls with no guessed grammar; empty/equal byte-exact no-op; unknown rejection before output; source stat/SHA rechecks; and cancellation. Blank targets need a separate length/NUL contract. Do not pad text to pretend the length is unchanged.

## Local evidence and work not performed

Only the existing private `sources/header-census.json` was read; there was no new installation access. Rewrite+ SceneEN is 22,602,718 bytes, with 168 matching records across four counts, flag 0, data base 33508 and `original_source_header_size=870`. SHA-256 of the **92-byte header only** is `61fdb1b987a995f0bfe74d1366243043be5e0be05a85254cd9c546452aa8d591`. This is **not a full-file fingerprint** or proof of decompressed scenes. The additional-source field is nonzero; its transform was not studied. Planetarian SceneES has flag 1 and remains outside transform scope.

Private `siglus/source-provenance.json` records 14 pinned URLs, lengths, line counts and SHA-256 values of downloaded sources, without storing code or constants. The independent script imports neither author code nor game data. There was no local text decode, brute force, key retrieval, game execution, asset write or runtime test. A narrowly scoped transform decision, technical census and synthetic fixtures must precede a future dialogue profile.

## Pinned source links

These links preserve the original source-review references; the recorded review date is not renewed by this translation.

- [Source 1: ArcSCENE.cs](https://github.com/scientificworld/GARbro-Mod/blob/764651faeeeb98ef1b35e9d264b18af701941aa5/ArcFormats/RealLive/ArcSCENE.cs)
- [Source 2: scene_pck.rs](https://github.com/xmoezzz/siglus_rs/blob/5f358ef1360b0439e92aed2b749e8f25d8721954/crates/siglus_assets/src/scene_pck.rs)
- [Source 3: lzss.rs](https://github.com/xmoezzz/siglus_rs/blob/5f358ef1360b0439e92aed2b749e8f25d8721954/crates/siglus_assets/src/lzss.rs)
- [Source 4: scene_stream.rs](https://github.com/xmoezzz/siglus_rs/blob/5f358ef1360b0439e92aed2b749e8f25d8721954/crates/siglus_scene_vm/src/scene_stream.rs)
- [Source 5: LICENSE-MPL-2.0](https://github.com/xmoezzz/siglus_rs/blob/5f358ef1360b0439e92aed2b749e8f25d8721954/LICENSE-MPL-2.0)
- [Source 6: manual.md](https://github.com/Jirehlov/SiglusSceneScriptUtility/blob/85700715aed8695a95183bb973f981a61ae9d9c7/manual.md)
- [Source 7: dat.py](https://github.com/Jirehlov/SiglusSceneScriptUtility/blob/85700715aed8695a95183bb973f981a61ae9d9c7/src/siglus_ssu/dat.py)
- [Source 8: textmap.py](https://github.com/Jirehlov/SiglusSceneScriptUtility/blob/85700715aed8695a95183bb973f981a61ae9d9c7/src/siglus_ssu/textmap.py)
- [Source 9: scene_dat.rs](https://github.com/Jirehlov/SiglusSceneScriptUtility/blob/85700715aed8695a95183bb973f981a61ae9d9c7/src/siglus_ssu/rust/src/compile_backend/scene_dat.rs)
- [Source 10: LICENSE](https://github.com/Jirehlov/SiglusSceneScriptUtility/blob/85700715aed8695a95183bb973f981a61ae9d9c7/LICENSE)
- [Source 11: ArcSCENE.cs](https://github.com/scientificworld/GARbro-Mod/blob/764651faeeeb98ef1b35e9d264b18af701941aa5/ArcFormats/RealLive/ArcSCENE.cs#L71-L145)
- [Source 12: manual.md](https://github.com/Jirehlov/SiglusSceneScriptUtility/blob/85700715aed8695a95183bb973f981a61ae9d9c7/manual.md#L158-L164)
- [Source 13: README.md](https://github.com/xmoezzz/siglus_rs/blob/5f358ef1360b0439e92aed2b749e8f25d8721954/README.md#L178-L218)
- [Source 14: lzss.rs](https://github.com/xmoezzz/siglus_rs/blob/5f358ef1360b0439e92aed2b749e8f25d8721954/crates/siglus_assets/src/lzss.rs#L2-L101)
- [Source 15: scene_stream.rs](https://github.com/xmoezzz/siglus_rs/blob/5f358ef1360b0439e92aed2b749e8f25d8721954/crates/siglus_scene_vm/src/scene_stream.rs#L9-L125)
- [Source 16: scene_stream.rs](https://github.com/xmoezzz/siglus_rs/blob/5f358ef1360b0439e92aed2b749e8f25d8721954/crates/siglus_scene_vm/src/scene_stream.rs#L859-L893)
- [Source 17: scene_dat.rs](https://github.com/Jirehlov/SiglusSceneScriptUtility/blob/85700715aed8695a95183bb973f981a61ae9d9c7/src/siglus_ssu/rust/src/compile_backend/scene_dat.rs#L127-L172)
- [Source 18: scene_stream.rs](https://github.com/xmoezzz/siglus_rs/blob/5f358ef1360b0439e92aed2b749e8f25d8721954/crates/siglus_scene_vm/src/scene_stream.rs#L256-L407)
- [Source 19: textmap.py](https://github.com/Jirehlov/SiglusSceneScriptUtility/blob/85700715aed8695a95183bb973f981a61ae9d9c7/src/siglus_ssu/textmap.py#L317-L371)

