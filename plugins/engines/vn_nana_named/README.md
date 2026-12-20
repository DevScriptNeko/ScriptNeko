# Silky MES and AKB codecs for Nanairo

`vn_nana_named` depends on `vn_silky_nana`. Use the profile for Windows Steam 751450 with the exact source hashes listed in its manifest.

## Indexed scenarios

`indexed-en` validates the message and choice tables, walks native instructions and checks branch destinations against instruction boundaries. Only text operands become editable. The writer relocates both tables and the four supported branch types, then parses the result again and checks the text, speaker links and destinations. The archive writer regenerates changes from the original and rejects other byte differences.

Replacement text must be printable ASCII. The characters percent, at sign, backslash, square brackets and angle brackets are reserved. Each native literal is limited to 2,048 bytes including any preserved formatting. The older `fixed-en` codec keeps its fixed-width behaviour.

Names come from the validated name call in the same indexed message. An explicit continuation may retain that label. A new message clears it. Hidden labels (`???`), adjacent lines, voice files and sprites never supply a guessed identity.

## Graphics

`layer` delegates standard AKB rectangles to the base codec. The 11 additional BGRX images preserve their fourth byte plane. The two solid backgrounds store a single colour. Dimensions and layout are checked before rebuilding the archive.

## Verification and references

Run `tests/test_nanairo_indexed.py` with unittest. Local installation checks live in `staging/nowe_nanairo` under `verify_indexed.py`, `verify_images.py` and `verify_picker.py`. They do not execute the game.

Independent GPL-3.0-only implementation. Format references only, with no imported code or game assets.

- [MES opcode reference](https://github.com/TesterTesterov/AI6WINScriptTool/blob/main/ai6win_mes.py)
- [AKB layout reference](https://github.com/morkt/GARbro/blob/master/ArcFormats/Silky/ImageAKB.cs)
