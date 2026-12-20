# Nurse Love Addiction — English

For Windows Steam 485040, enable the **HyPack local English tables and art** engine and this profile. Choose English as source and retain all six exact input archives. Export to a separate directory. Keep a stock copy because edited archives have different hashes.

## Text and speaker context

The script bundle contains 101 SA10 KGO members. The 100 populated final text sections yield 33,875 separate, editable UTF-8 fields. One eyecatch script has no text. Scene.tbl contains 113 technical scene identifiers. The Japanese dictionary, animation control tables and build information do not belong to this English script selection.

| Field type | Count |
| --- | ---: |
| Printed text fragments | 24,257 |
| Explicit bracketed display labels | 9,546 |
| Selectable answers | 72 |

The parser checks the ordered literal arguments of PRINT and SELECT against all field IDs. It retains every function body and reconstructs lengths and alignment for the final string section. Native line breaks are outside text spans. Preserve escaped percent signs. For names edit only the text inside the label. The brackets are restored automatically. Do not add a new label to a line or enter line breaks in a single field.

There are 60 distinct English display labels. Each precedes a printed line through a native newline instruction. Context continues across direct newline or inline color controls, giving 12,368 linked text fragments. That count includes 81 fragments with the source label “???”. The 11,889 other fragments include narration and unlabeled lines. No person is inferred from voice order, scene route, punctuation or a previous text window. A label is display text and may itself describe a group or a narrative role. The editor keeps the original speaker identifier when the on-screen label is translated.

## Pictures and movies

The six selected files supply 2,492 PNGs and 27 BMPs. Preserve dimensions. Some BMPs are transition masks with a fixed palette. The movie inventory is separate and covers six standalone WMV files with audio, previewed locally through FFmpeg. Game execution and runtime rendering were not tested.
