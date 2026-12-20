# Circus: explicit CRXG graphics

Independent GPL-3.0-only local image provider for ScriptNeko SDK2.20 or later.
Disabled by default. This source contains no game resources, scripts, fonts,
keys, executable code or external decoder implementation.

The loose archive codec is `vn_circus_crx:loose`1.0.0. Its image codec is
`vn_circus_crx:crxg`1.1.0. Select one exact `variant` in the image configuration:

| Variant | Exact subset |
| --- | --- |
| `crxg-comp2-flags1-direct-mode0-v1` | Compression2, flags1, direct24/32-bit, mode0 |
| `crxg-comp2-flags1-index256-mode0-v1` | Compression2, flags1,256RGB entries, mode0 |
| `crxg-comp3-flags17-count1-opaque-compressed-direct-mode0-v1` | Compression3, flags17, direct24/32-bit, mode0, one opaque16-byte record and exact compressed-length word |
| `crxg-comp3-flags17-count1-opaque-compressed-index258-mode0-v1` | Same auxiliary contract,256four-byte palette entries, colour selector258 |

No automatic variant guessing. Ordinary RFC1950 DEFLATE must pass its Adler
checksum and exact EOF, with no dictionary, transform, trailing bytes or second
stream. The five direct-colour row predictors and the separate unfiltered
indexed plane are independently implemented. All20 descriptor bytes, palette
bytes and opaque auxiliary bytes are preserved; only a proved compressed-length
word changes when necessary. Low flag1 and auxiliary semantics are not invented.

Indexed output preserves palette bytes and unchanged native indices, including
duplicate colours. Edits must use existing displayed opaque palette colours;
new colours or transparency raise `nonrepresentable`. No quantization occurs.
The author reader's explicit magenta-to-white display rule is supported; a
fourth palette byte stays opaque and is not interpreted as alpha.

Sources are limited to32MiB and64million pixels. Large canvases use stable2048px
views rather than dropping assets; aggregate PNGs and view counts are bounded.
Native empty/equal exports are byte exact. Positive writes reparse and verify
every requested RGBA pixel plus untouched views. Filesystem workspaces and shared
delta packaging use the normal SDK path. Game runtime rendering is not executed
by these tests, so complete runtime semantics of opaque metadata remain unproved.

Format facts were reviewed from MIT-licensed author sources:

- [morkt/GARbro ImageCRX](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Circus/ImageCRX.cs).
- [crskycode/GARbro ImageCRX](https://github.com/crskycode/GARbro/blob/698ccc57d766f4afab5be4ec9a1936dd830dac12/ArcFormats/Circus/ImageCRX.cs).

These references were not copied, imported or executed. The fork's distinct
zero-record/total-file-length writer form is not selected by these variants.
The separate MES provider supports the exact Nightshade 0x0871 and Dal Segno 0xA29A layouts. Only selected message operands are editable. The independent parser verifies directory offsets, flags, and ordered label IDs. It preserves the second header table, unrelated commands, speaker and voice operands. The byte shifts are fixed field serialization in the loose scenario inputs, with no credential, activation or loader interaction.

MES format facts were compared with the [MesTextTool author's GPL-3.0 repository](https://github.com/cokkeijigen/MesTextTool) and validated against local installations. The implementation was written separately. No external source or game assets are bundled.
