# Corpse Factory native scope

The separate recipe selects the exact Windows Unity **2020.3.22f1** files
associated with app **1414250**. Store/depot provenance is unverified. No game,
managed assembly, installer or script command was executed.

## Dialogue and UI

- All **23** native `Naninovel.Script` objects were surveyed. Their version1
  managed-reference registry contains **34,267 PrintText** and **26 AddChoice**
  commands. **34,075** print fields and all26 choice summaries contain literal
  text; the other192 print fields consist entirely of protected tokens.
- **44,568** script literal runs retain **17,648** explicit native `AuthorId`
  associations across40 IDs. These are source IDs, without invented aliases.
- Two dynamic print fields retain their native expression arrays and brace
  tokens byte-for-byte. Only surrounding literal text is editable.
- All **192 ManagedTextProvider.defaultValue** strings are projected. Category,
  key and complete `OnValueChanged` event bytes stay immutable.
- **329** uGUI/TMP initial text objects contain **1,049** literal runs. These
  include physical duplicates and initial/sample text, not additional dialogue
  lines. Three objects have no literal text.

The native DLL metadata establishes the field order independently of text
content: `Nullable<T>.value/hasValue`, `DynamicValue.PlaybackSpot/ValueText/
Expressions`, base `Command` fields, `PrintText.Text/PrinterId/AuthorId`, and
`AddChoice.ChoiceSummary`. Inert metadata also identifies the precise serialized
uGUI `Graphic`, `MaskableGraphic`, `FontData`, `Text.m_Text` and `TMP_Text.m_text`
fields. All reviewed cull events have zero calls. Native script PPtrs, known
suffix extents and original source fingerprints remain required.

Markup, expressions, control delimiters, speaker IDs, object references, event
bytes and every unselected native byte are retained. No expression is evaluated.
The original plain-print provider remains unchanged.

## Graphics and storage

All **731 positive game Texture2D objects /763 mip views** are selected:730 use
the native resource stream and one is inline. Eight empty game placeholders
and41 stock Unity textures are excluded. The reviewed game families are Alpha8,
RGB24, RGBA32, BC1, BC3 and BC7.

Edited BC mip chains use ordinary lossless RGBA32 storage. Every selected and
unselected mip/tile is checked against its exact RGBA pixels. Alpha8 retains
white-RGB mask semantics; RGB24 retains opaque alpha. The native descriptor stays
streamed, the original resource prefix is preserved, and changed pixels append.
Only known format/complete-size/stream-offset/stream-size fields change.

The single physical asset pair is guarded together with the exact UnityPlayer,
Naninovel/Common/game assemblies, MonoScript metadata asset and original audio
resource. Loader/metadata/audio files remain read-only. Only that exact audio
resource has a separate512MiB bound; DLLs keep the64MiB bound. No catalog, CRC,
activation or protection setting is disabled.

## Primary references

- [Naninovel custom commands](https://naninovel.com/guide/custom-commands):
  generic text produces print commands and localizable command parameters.
- [Naninovel text printers](https://naninovel.com/guide/text-printers): authored
  messages use character actor IDs.
- [Naninovel managed text](https://naninovel.com/guide/managed-text): provider
  category/key/default values and UI text bindings.
- [Unity uGUI](https://github.com/Unity-Technologies/uGUI): public serialized
  text field definitions, corroborated against the pinned native DLL metadata.
- [AssetStudio](https://github.com/Perfare/AssetStudio), MIT, commit
  `d158e864b556b5970709c2a52e47944d53aa98a2`: previously qualified structural
  format facts for SerializedFile and Texture2D. No implementation was copied.

Only original implementation and metadata-only scope facts are distributed.
Original resources, native assemblies and test workspaces are not deliverables.
Windows native-data qualification does not establish game rendering, fonts,
Linux actual-corpus execution or legal permission for every distribution.
