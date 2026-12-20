# Unity WEE XML row literals (experimental)

Optional provider, disabled by default. This independent local format provider accepts only explicitly pinned TextAsset shapes from Unity 2018.4.36f1 and 2018.4.0f1. Game profiles pin exact source fingerprints, member IDs, engine version and source language. Select EN or JA manually; matching the same game fingerprint does not determine the intended language.

Only strict plain `row/translation` fields are editable. Suspected markup and controls, character labels, other XML fields, other languages and opaque objects are excluded. No EN/JA correspondence is inferred. Native no-op preserves bytes; edited output retains the name, BOM, unchanged XML bytes and unrelated archive objects. It does not access the network or ship game content.

Some observed TextAssets are UTF-8 bytes despite an XML declaration saying UTF-16. Parsing uses strict UTF-8 text and preserves the original declaration unchanged. No-op and synthetic edit/reparse tests pass, but the game loader's behavior with modified text, game integrity checks and font coverage are **not verified**. Do not assume generated output is playable. Back up game files before testing.

## Format evidence and licensing

The independent field projection was checked against [Unity's Text Asset manual](https://docs.unity3d.com/2018.4/Documentation/Manual/class-TextAsset.html), observations of user-owned files, and format concepts in [AssetStudio's TextAsset reader](https://github.com/Perfare/AssetStudio/blob/d158e864b556b5970709c2a52e47944d53aa98a2/AssetStudio/Classes/TextAsset.cs) ([MIT license](https://github.com/Perfare/AssetStudio/blob/d158e864b556b5970709c2a52e47944d53aa98a2/LICENSE)). The Unity manual is not a wire-format specification; the implementation does not copy or distribute that reader. XML is parsed with Python's Expat binding, with DTD and entity declarations refused.

The new provider is GPL-3.0-only. It includes no game files, game code, protected transforms, keys, or third-party source. This does not establish rights to redistribute game assets or guarantee game compatibility.

## Verification

Synthetic checks exercise both explicit Unity variants, Unicode and escaping, equal and empty no-op, changed and forged snapshots, bounded input/output, unsupported XML and cancellation. Private source-copy qualification checks all selected XML documents by parsing and representative edits; host and patch delta checks apply only to reported samples. Separate profiles carry edition-specific limitations. No game was executed.
