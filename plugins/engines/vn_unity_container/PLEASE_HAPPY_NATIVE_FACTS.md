# Please Be Happy native format facts

## Scope

Steam application **844670**, one hash-qualified Windows installation using
Naninovel and Unity **2021.3.40f1**. Installed player file version is
`2021.3.40.51895`. Depot provenance is not certified.

The complete profile selects English source assets. It exposes **14,245 editable
literal fragments**, with **6,956 explicit native AuthorId links**, and **3,013
images /3,128 views**:

- 13,364 native PrintText commands, 17 choice summaries and 14 toast messages;
  rich text and other controls split these into 13,734 editable literal runs.
- 309 managed-text runs from native English resource aliases and 202 initial
  uGUI/TMP text runs. Expressions, identifiers and metadata are immutable.
- All 2,946 positive Texture2D objects /3,061 native views, plus 67 runtime
  StreamingAssets PNGs. Zero-sized procedural textures contain no source pixels
  and remain unchanged.

Select **English** in game when using this exported English-source translation.
No new game language entry or target font is installed. Other language scripts
remain unchanged.

## Native source graph

The main package owns 477 physical files: 466 native bundle groups, the local
catalogue and ten pinned loader/settings files. Runtime loose PNGs are separate
single-file sources. No physical input is owned twice.

A whole-installation census inspected all 635 native containers. Main
`data.unity3d` contains multiple SerializedFiles and shared resource nodes;
these are rebuilt as one physical owner. English scripts are in 159 local
Addressables bundles. The 620 embedded Script objects belong to Japanese,
Korean, Simplified Chinese and Traditional Chinese, 155 per locale, as proved
by native ResourceManager aliases. They are preserved rather than guessed to
be English fallback text.

The 2,043 main-bundle MonoBehaviours were resolved through native MonoScript
references with no unresolved PPtr. English managed tables are selected by
native `naninovel/text/` aliases, not asset-name or prose heuristics. Initial UI
text is restricted to exact reviewed uGUI/TMP script references and layouts.

## Typed text and controls

The bounded reader uses embedded Unity type trees and managed reference
registry version 2. It follows native script-line/command references. Only typed
`PrintText.Text`, `AddChoice.ChoiceSummary` and `ShowToastUI.Text` literal
parameters are editable. AuthorId links require explicit literal values;
unknown or dynamic authors remain blank. Recorded native playback positions
confirm that serialized display-command order matches playback order.

Markup, expression tokens, variables, line separators, actor IDs, command
fields, custom build placeholders and all unknown data remain unchanged.
ManagedTextRecord's native constructor replaces exactly `\n`; it does not
consume the following word. The table reader keeps keys, comments and physical
line endings. No Ruby, CLR code, script expression or game command is executed.

Native field layouts were checked using inert metadata and static IL from the
exact pinned assemblies. Full diagnostic IL and original resources are private
test inputs, not redistributed implementations.

## Graphics

The native image census found Alpha8, RGB24, RGBA32, BC1, BC3 and BC7. All real
mip views are bounded and exposed. Alpha masks retain their channel semantics;
RGB24 remains opaque. Changed BC images can use arbitrary translated RGBA
pixels through native format-4 RGBA32 promotion, preserving geometry, mip
identity and all unrelated descriptor fields. Existing palettes do not limit
translated colors.

Every original native image carrier was checked for byte-exact no-op, arbitrary
representable pixel edits and fresh full-pixel decode. Unchanged assets retain
original bytes. Native storage grows only through the reviewed append writer;
no global size limits or legacy format guards are relaxed.

## Local Addressables integrity

The exact settings declare **Addressables 1.19.19**, local StandaloneWindows
paths and `m_UseUWRForLocalBundles=false`. All 633 original bundle CRCs and
catalogued sizes were independently recomputed and matched.

Primary implementation facts were checked in Unity's official
[Addressables 1.19.19 package](https://packages.unity.com/com.unity.addressables/-/com.unity.addressables-1.19.19.tgz):
`AssetBundleProvider.cs`, `ContentCatalogData.cs`, `SerializationUtilities.cs`
and `ResourceManagerConfig.cs`. These carry the Unity Companion License;
only format/loader facts were used, with no Unity implementation incorporated.
The installed loader was inspected inertly, never loaded or invoked.

For this local branch, the loader passes CRC to `AssetBundle.LoadFromFileAsync`.
The bundle Hash value is a web-request cache token, not the local file check.
The exporter preserves Hash and all other options, keeps CRC checks enabled and
regenerates CRC/size for each changed bundle. Only owned option records append;
subsequent exports compact that owned tail while retaining the original opaque
metadata prefix. Unknown appended metadata is rejected. No checksum is zeroed
or bypassed.

The main bundle has no external Addressables CRC record. Its native UnityFS
metadata, node bounds and decoded data are validated directly. Source info hashes
are zero in all 466 reviewed groups; nonzero unknown info hashes are rejected.
Original audio streams are not modified or bundled as translation assets.

## Primary public references

- [Naninovel command API](https://naninovel.com/api/): display text, authors,
  choices and toast command roles. Exact field names/layouts come from the
  installed managed metadata and native type trees.
- [Naninovel text printers](https://naninovel.netlify.app/guide/text-printers):
  rich text and protected formatting.
- [Naninovel managed text](https://pre.naninovel.com/guide/managed-text): managed
  UI categories and keys; exact parsing behavior was checked in the installed
  reader without execution.
- Unity's official pinned package above: local provider and catalogue wire
  contracts. Package sources are research references, not plugin dependencies.

The implementation is independent GPL-3.0-only code using existing ScriptNeko
SDK services. It contains no original game assets, fonts, dialogue or keys.
This qualification concerns native file contracts; it does not certify a
playthrough, translation quality, target glyph coverage or typography.
