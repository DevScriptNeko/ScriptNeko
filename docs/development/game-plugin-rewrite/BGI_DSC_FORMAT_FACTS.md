# DSC FORMAT 1.00: facts and unresolved transformation purpose

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Checkpoint: **22 October 2026**. Outcome **T: the DSC table transformation's purpose remains unresolved**. No decoder, table normalizer, writer or script-content profiling was added. No game-file transformation was reversed. Huffman/LZ after this layer does not independently qualify the whole format as ordinary compression.

## Sources and provenance

1. [GARbro ArcBGI.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Ethornell/ArcBGI.cs), commit `b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0`: reviewed ArcOpener.OpenEntry, BgiDecoderBase and DscDecoder. File copyright morkt 2014–2015 and complete MIT terms match the [root license](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/LICENSE). The latest file-changing commit [9d13e023](https://github.com/morkt/GARbro/commit/9d13e023a2116fb04f5295ddd9c8b0d5568508b5) has identical bytes. Earlier decompression changes are attributed to morkt, including [275652e3](https://github.com/morkt/GARbro/commit/275652e3d7775ef91257c55ea5691b53833f2b3a) and [583b2f60](https://github.com/morkt/GARbro/commit/583b2f60b3066cfe8675115cf808d863f8fb3f3b). This is an independent tool author's source, not an engine-vendor specification; notices/history do not establish original protective intent.
2. [Operation Bellflower, Ethornell Engine III](https://www.operationbellflower.com/blog/adventures-in-the-ethornell-engine/part-3), Perturbed Pangolin, 27 February 2022: distinguishes data compression from Huffman-table encryption, uses encryption/decryption terminology and mentions earlier extraction tools breaking that layer. Its procedure derives from GARbro, not independent vendor confirmation. It reports failed recompression and unknown header/seed semantics. Linked game samples and a closed forum tool were not downloaded.
3. [EthornellTools README](https://github.com/arcusmaximus/EthornellTools/blob/19382baa88e6cfd45de9dfe5e35f49352bfa25aa/README.md), [MIT license](https://github.com/arcusmaximus/EthornellTools/blob/19382baa88e6cfd45de9dfe5e35f49352bfa25aa/LICENSE), commit `19382baa88e6cfd45de9dfe5e35f49352bfa25aa`, arcusmaximus 2018: separates system `._bp` from scenario format and points to VNTextPatch for the latter. System-script/font/EXE patching was not admitted.
4. [VNTranslationTools license](https://github.com/arcusmaximus/VNTranslationTools/blob/36fbe909d02f2e9bb187443e03e2df595f56bfec/LICENSE), arcusmaximus 2021/MIT, and [EthornellScript.cs](https://github.com/arcusmaximus/VNTranslationTools/blob/36fbe909d02f2e9bb187443e03e2df595f56bfec/VNTextPatch.Shared/Scripts/Ethornell/EthornellScript.cs), [EthornellDisassembler.cs](https://github.com/arcusmaximus/VNTranslationTools/blob/36fbe909d02f2e9bb187443e03e2df595f56bfec/VNTextPatch.Shared/Scripts/Ethornell/EthornellDisassembler.cs), [V1 header comment](https://github.com/arcusmaximus/VNTranslationTools/blob/36fbe909d02f2e9bb187443e03e2df595f56bfec/VNTextPatch.Shared/Scripts/Ethornell/EthornellV1Disassembler.cs): no separate notices in these files. These may inform a separate clear-bytecode specification, not DSC qualification. No code/opcode tables were copied.

## Structure observed in the reader

These are ArcBGI.cs observations, not a complete publisher specification. Multibyte fields are little-endian.

| Offset | Size | Source interpretation |
| --- | --- | --- |
| `0x00` | 16 B | Exact DSC FORMAT 1.00 signature plus NUL. |
| `0x10` | 4 B | m_key: initial table-transformation state. |
| `0x14` | 4 B | Declared output bytes, read as int32. |
| `0x18` | 4 B | uint32 decoded symbol/token count, not output length. |
| `0x1C` | 4 B | Skipped, meaning unknown; do not invent flags. |
| `0x20` | 512 B | Transformed code lengths for 512 symbols. |
| `0x220` | Remainder | Bitstream using the reconstructed tree. |

The reader first applies a state-dependent table transform from header/signature. This path reads no external key, activation, EXE, license or credentials. That code observation does **not prove** that reversing the layer is unrelated to access protection. No implementation or byte generator is published here.

After restoration, zero means absent symbol; positive values are depths, ordered by length/symbol number. Symbols 0–255 are literals. Symbols 256–511 copy already-produced output with length 2–257, a 12-bit distance plus two and overlap. Those are recognizable compression mechanisms, without resolving the preceding layer's role.

## Unresolved facts

- The table transform may encode compression, obfuscate, restrict access or combine purposes. The blog is relevant evidence, not a legal ruling or proof of DRM in the local edition.
- Field 0x1C, admitted seeds, terminal bits/padding, extra bytes and canonical writing remain unspecified. Arbitrary field values cannot be assumed safe.
- GARbro supplies a reader, not writer. Its tolerance cannot define a new validator: independent reading needs tree/reference/token/output bounds, budgets and exact EOF. Source loops alone do not prove malformed-input safety.
- No local scenario was qualified by reversing the layer in this review. Separate BSE, CBG, game tables, fonts and runtime remain excluded.

## Decision and next scope

No DSC reader/writer is proposed at this checkpoint. Need a source explaining the transform's purpose and a separate basis for the specific operation. Writing additionally needs skipped-field/recompression semantics. MIT tool licensing substitutes for neither. Current ARC20 still rejects transformed DSC member reads without automatic fallback.

Already-clear scenarios are a possible independent scope. Sources distinguish `BurikoCompiledScriptVer1.00` plus NUL from a headerless variant. Never infer version 0 from arbitrary headerless bytes. A parser needs complete opcode/operand grammar, CP932, string relocation and controls. It must reject DSC/BSE/CBG, execute no runtime/VM, patch no system code and avoid exports requiring the unresolved transformation. This is research queue, not declared Wonderful Everyday support.

Only independent notes/links are included; no external code, binary decoder, keys, game script or fixture was added.
