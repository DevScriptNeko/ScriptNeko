# GNOSIA English tables

Enable `vn_unity_container`, `vn_gnosia_tables` and the GNOSIA game profile. Select English as the source language. These formats apply to the Windows Steam build 20264817, depot 1608291.

Version 1.2 uses two paired player sources and a third source with 17
UnityFS bundles and four catalogue files. Earlier profiles pair only the
shared assets and their resource stream. Use the local artwork profile
for all 1,025 nonempty game textures.

The bundle adapter reads the native 2019.4.17f1 texture layout. It uses
the existing internal Exocolonist image envelope only for SDK pixel
conversion. Native metadata stays in the original CAB. Changes are
restricted to validated pixel ranges and matching catalogue data.

## English with roles

Use `vn_gnosia_tables:english-roles` with variant `gnosia-2019-en-roles-v1` for `english/*.object`. All 9,544 nonempty English fields in the 22 three-language entity tables are editable. This includes 5,763 scenario fields, 3,286 character fields and 495 other fields. Japanese, Chinese, blank cells, group names and order stay intact. Retain the sequence of numbered braces, percent signs, backslash escapes and line breaks. A vertical bar would split the speech and is rejected.

| Label | Rows | Interpretation |
| --- | ---: | --- |
| Fixed name | 430 | A fixed character index or a direct name slot resolves to one of 14 names. |
| `[Template · …]` | 3,076 | The named character owns the template. The game selects templates at runtime. |
| `[actionData.…]`, `[scenarioData.…]` | 3,022 | The indicated field supplies the active participant. |
| Unnamed or masked slots | 562 | The interface clears the name for mainChara 0 or −1, shows a question-mark mask for −3, or can substitute a name for character index 2. |
| Variable slots | 9 | Selection depends on runtime state or control flow. Slash-separated labels record alternatives. |
| Blank | 2,445 | No proven dialogue role, including interface text, action names, journal entries and unrelated metadata. |

Only fixed labels identify a single speaker. Keep bracketed labels separate from individual people when linking characters. A row is a table entry, not a count of spoken lines or unique voice clips.

The role index is based on offline inspection of data references and argument flow for the pinned build. It checks each table against the untouched columns, structure and control sequences. It does not read the game executable or managed assemblies at runtime. The earlier `english` and `english-verified-speakers` formats retain their original attribution rules.

## Scope

Verification covers the English entity tables. The plugin does not change compiled literals or font files. One managed type has 12 literal uses with no direct external references in the inspected metadata. Dynamic use cannot be ruled out. No game code was run. Actual in-game rendering, translated glyphs and speaker visibility during play remain unverified.
