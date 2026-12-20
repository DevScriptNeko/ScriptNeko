# Hakuoki fixed native controls

Independent ScriptNeko code, GPL-3.0-only. This additive format leaves the existing DW_PACK provider unchanged.

- Parses fixed `#IT` and `#n` prefixes using statically verified current Edo PC renderer behavior. Bracketed `#Name[...]` and `#Color[...]` are preserved. Existing `@` source separators stay protected.
- Exposes alphabetic words attached to `#IT` or `#n`; inserts no whitespace and does not change native command tokens. Unknown hash syntax fails closed.
- Appends replacement native literals and changes only the corresponding source pointer words. Names, bytecode, exports and opaque source data remain intact.
- The original fixed-control format leaves speaker fields empty. Its contract stays available for frozen workspaces. The new edition-pinned Edo format exposes source display labels on the scoped ordinary-dialogue path and leaves other speaker fields empty. It preserves native name literals and all original noneditable bytes.
- No game executable, DLL or original game asset is distributed. Fonts, SMSG language selection and the full game profile remain separate qualifications.

Format: `vn_hakuoki_fixed_controls:dialogue`, version `2.0.0`; config variant `hakuoki-stcm2l-fixed-native-controls-v2`.

The additive format is `vn_hakuoki_fixed_controls:edo-display-labels`, version `1.0.0`, with variant `edo-steam-en-adjacent-display-labels-v1`. `speaker_scope` accepts `ordinary_dialogue` or `omit`. The admission index records 56 original script hashes, byte sizes and original numeric message pointer cells. For an edited script, the format reconstructs and verifies the original digest before comparing the supplied bytes against the canonical text-only writer. Admission metadata has no original text, character names or asset contents.

The byte-identical project-owned `native_stcm.py` helper comes from ScriptNeko `plugins/engines/vn_dwpack/dialogue.py` (SHA-256 `46fd80cc5c663fca5d4fd39905bb767cf0a426ef21c2ce202b3d095ffa601c15`), under GPL-3.0-only. The included `LICENSE` contains the full terms. Native semantic facts were established by data-only static inspection of the user-owned current Edo executable; its code and resources are not included.

The Kyoto format `vn_hakuoki_fixed_controls:kyoto-source-labels` 1.0.0 uses the same fixed-control configuration and canonical writer. It projects 11,785 exact source labels from 54 unique roster entries in the reviewed English STORY. Runtime name display remains outside qualification. The packaged Edo and Kyoto admission modules contain only generated hashes and numeric metadata.
