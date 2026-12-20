# Witch on the Holy Night PC: CTD and the separate LENZU layer

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Checkpoint: **22 October 2026**. Local scope: 2052411/13060638, HFA directories and bounded `.ctd` headers only. **No clear CTD was confirmed.** No CTD parser/writer, LENZU decoder, registration or game profile was added. Missing compression support does not automatically mean protection.

## Primary sources and notices

Reviewed DaNike's [MahoyoHDRepack](https://github.com/nike4613/MahoyoHDRepack/tree/e8a8ae7ee443671ac937541917b5c8fd9de9ba98), commit `e8a8ae7ee443671ac937541917b5c8fd9de9ba98`, with [GPLv3 license](https://github.com/nike4613/MahoyoHDRepack/blob/e8a8ae7ee443671ac937541917b5c8fd9de9ba98/LICENSE.txt). Inspected files had no separate overriding notices:

- [LenZuCompressorFile.cs](https://github.com/nike4613/MahoyoHDRepack/blob/e8a8ae7ee443671ac937541917b5c8fd9de9ba98/src/MahoyoHDRepack/LenZuCompressorFile.cs): input header/dispatch.
- [Managed implementation](https://github.com/nike4613/MahoyoHDRepack/blob/e8a8ae7ee443671ac937541917b5c8fd9de9ba98/src/MahoyoHDRepack/LenZuCompressorFile.Managed.cs): author-specified parameters, bitstream, Huffman/LZ77 and checksum.
- [NopEncoder](https://github.com/nike4613/MahoyoHDRepack/blob/e8a8ae7ee443671ac937541917b5c8fd9de9ba98/src/MahoyoHDRepack/LenZuCompressorFile.NopEncoder.cs): separate literal-based encoder with its own parameter/table choices.
- [RepackScriptPc.cs](https://github.com/nike4613/MahoyoHDRepack/blob/e8a8ae7ee443671ac937541917b5c8fd9de9ba98/src/MahoyoHDRepack/Verbs/RepackScriptPc.cs): compresses user-provided bytes into an HFA member, not a CTD parser/relocation specification.
- [LineBoundaryParser](https://github.com/nike4613/MahoyoHDRepack/blob/e8a8ae7ee443671ac937541917b5c8fd9de9ba98/src/MahoyoHDRepack/ScriptText/LineBoundaryParser.cs), [ScriptLineWriter](https://github.com/nike4613/MahoyoHDRepack/blob/e8a8ae7ee443671ac937541917b5c8fd9de9ba98/src/MahoyoHDRepack/ScriptText/ScriptLineWriter.cs), [SysmesText](https://github.com/nike4613/MahoyoHDRepack/blob/e8a8ae7ee443671ac937541917b5c8fd9de9ba98/src/MahoyoHDRepack/ScriptText/SysmesText.cs): inspected to distinguish other text tables from unresolved PC CTD.

The wrapper defines `USE_DECOMP` and defaults to `Attempt2` in `LenZuCompressorFile.Unsafe.cs`. Only its declared interface prefix was inspected; names/comments suggested a close relationship to decompiled code. Its implementation was not accepted, compiled or executed. No game code/EXE was loaded. The tool's GPL declaration alone does not prove every component's provenance.

[DaNike's forum notes](https://forums.nrvnqsr.com/showthread.php/9708-Mahoutsukai-no-Yoru-HD-PC-file-format-deciphering), first-post update on 3 January 2024, distinguish compression, unresolved PC text segments and separate HunexCompiledScriptVer1.00. No described hooks, memory dumps or game procedures were used; linked original assets were not downloaded.

Jannabie/HuneX-Scripting commit 3faa9861a2b65557f07c9a37277a42fc1229776b had no demonstrated license in the inspected tree/header of `ctd_tool.py`. README attributes loicfrance/mahoyo_tools and includes game-image samples. Only README/initial comment were read; no code/assets or unverified specification was adopted.

## LENZU function is separate from CTD support

The managed description uses explicit Huffman-tree parameters, literals, previous-output references and checksum. The inspected path had no external key, secret, activation, credentials, secret-dependent table mask or entitlement check. Technical inference: this specific layer is custom Huffman/LZ77 compression with integrity checking. Its name alone does not make it protected. This says nothing about other game layers or content redistribution rights.

| Offset | Size | Field |
| --- | --- | --- |
| `0x00` | 16 B | LenZuCompressor plus NUL. |
| `0x10` | 16 B | Remaining exact 32-byte prefix: `0x31`, `0x30` and zeros. |
| `0x20` | 4 B | uint32 LE output size. |
| `0x24`, `0x28` | 4 B each | Upper/lower halves of uint64 checksum, each LE. |
| `0x2C` | 4 B | Managed reader ignores it; meaning unknown. |
| `0x30` | 6 B | Huffman/copy-distance parameters; first byte ignored. |
| `0x36` | Variable | Encoded table, then MSB-first bitstream. |

Checksum is the author's rolling arithmetic sum, not CRC-64 established by another tool's label. Do not substitute an arbitrary CRC library. Source parameter bounds do not qualify every combination in the local release. A literal-only encoder does not establish an independent writer, exact no-op or native contract.

## Local header-only check

Private `probe_ctd_headers.py` used the existing HFA index reader. Of 52 archives, 50 were admitted; duplicate/limit rejections remained. Four `.ctd` members in `data00200.hfa` were found: `script_text_en/ja/zc/zt`. Each supplied at most 64 bytes, totaling 256 bytes. All matched the exact LENZU prefix, parameter vector `[6,7,7,14,7,2]` and a nonzero `0x2C`. Declared outputs were 1.58–2.02 MB.

No checksum/table was verified, no output/prose generated or asset saved. Aggregate evidence: `.artifacts/game-plugin-rewrite-20261022/woh-ctd-header-summary.json`. No claim covers the two rejected containers' payloads.

## CTD gate and next work

There is no confirmed plain CTD subset in this input. Extension alone does not identify a clear table. Expanded text structure, indices, segments, relocation and full PC controls remain unproven. SysmesText's 64-bit table and MZP offset/text pairs describe different inputs and cannot be borrowed merely because they contain text.

A separate independent bounded compression codec could be specified from facts with explicit parameters, strict budgets/checksum/EOF, generated fixtures, writer proof and exact no-op; never port `Unsafe.cs`. Only afterwards could clear CTD/relocations be qualified separately. Neither step is implemented/registered here. CHS bytecode, fonts, CBG/MZP, keys/runtime remain out of scope.
