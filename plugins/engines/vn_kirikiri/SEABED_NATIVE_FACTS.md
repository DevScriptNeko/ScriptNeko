# SeaBed native English text

The native Windows source uses UTF-16LE KAG-like scripts inside aligned Unity
TextAsset fields. The exact profile fingerprints the complete `scenario` bundle.
No game, TJS script or target assembly is executed during qualification.

## Editable fields

- **19,849 story units** from complete explicit English language branches.
- **492 literal English title attributes**, making **20,341 total units**.
- 261 native TextAssets, with 238 nonempty projected documents.

The story branch contract is unchanged. The native `fbfstoretitle` macro maps its
`eng` attribute to `f.engPageName`; corresponding language attributes remain
untouched. The original `FBFMacro` object remains SHA-256 pinned and read-only
inside the same scenario source owner. No macro implementation is included in
the plugin.

Title changes are bounded quoted literals. Static native argument-parser facts
confirm both single and double delimiters, with no backslash-unescape operation.
The writer selects a safe native delimiter when the text contains the other
quote kind. Values containing both delimiters, backslashes, bracket injection,
expression markers or line breaks are rejected. Unsupported escapes are not
invented or silently removed.

The code-only `first` script has no complete English text branch or selected
title. It stays read-only, including its unmatched generic code block. Other
language branches, command arguments, source labels and native TextAsset names
remain unchanged. Supplementary Unicode is encoded as ordinary UTF-16LE pairs.

## Native archive budget

The explicitly opted-in complete scenario archive has a **128 MiB** physical and
native-node budget, below the unchanged generic 256 MiB member limit. It supports
the original CAB plus append-only replacements for every translated object.
The legacy 32 MiB variant remains separate and unchanged.

Full filesystem SDK qualification verifies byte-identical native no-op, changes
to every story/title field, complete fresh native reimport, unchanged original
sources, alternate quote delimiters and supplementary Unicode. Owned SDK tests
reject modifications to ignored code, macro names and non-English title data.

## Speaker information

No qualified native dialogue-to-actor field is present in the inspected source.
The observed `name` attributes identify macros, the window title and a wait
trigger. The `rolechange1` macro performs a background transition; the old
`rolechange2` source is commented out. Neither is used to infer a speaker.

Quotes, prose, portraits and background filenames are not treated as character
identities. Native speaker links remain unavailable rather than fabricated.
Manual or AI inference is a separate application feature, not source metadata.

## Local loader facts

The game uses plain IL2CPP metadata version 29.1 and an x86 PE GameAssembly. A
private MIT-licensed metadata tool was built with target `LoadLibrary` fallback
removed. Only file bytes and inert metadata/disassembly were inspected.

Both local AssetbundleManager paths call Unity's one-string-argument
`LoadFromFile`/`LoadFromFileAsync` APIs. Their native wrappers supply literal zero
CRC and offset defaults. The plugin does not patch these wrappers, change an
integrity setting or alter the original manifest/updater files. This is a
qualification of those observed local loading paths, not a claim about every
future build, platform or online feature.

Game and library implementations, extracted source, disassembly and assets are
not distributed with this adapter. Runtime gameplay, font coverage and rendering
still require user-side verification. Legal or binary-release approval is not
implied by the native source tests.
