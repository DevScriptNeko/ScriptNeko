# Plain GMDv2 text subset

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

Independent API 2 / SDK 2.20.0 plugin, disabled by default. It registers
`vn_mt_gmd:plain` version `1.0.0` with explicit configuration:

```json
{"variant": "gmd2-le-label32-bucket64-plain-v1"}
```

It also registers the public SDK `SingleFileArchiveCodec` as `vn_mt_gmd:loose`
version `1.0.0`; its config is exactly `{"member_name":"example.gmd"}`. A
separate data-only package supplies edition-specific fingerprints and rules.
The codec contains no game profile, assets, keys, command table or font data.
It does not claim complete scenario, platform or game support.

## Primary sources and independent design

Reviewed Kuriimu2 at commit `6babcdc3562975f445f258f0b7f1d9bd8e5e2a83`:

- [`GmdSupport.cs`](https://github.com/FanTranslatorsInternational/Kuriimu2/blob/6babcdc3562975f445f258f0b7f1d9bd8e5e2a83/plugins/Capcom/plugin_mt_framework/Texts/GmdSupport.cs)
  for version/header/record facts and the explicit untransformed stream branch.
- [`Gmdv2.cs`](https://github.com/FanTranslatorsInternational/Kuriimu2/blob/6babcdc3562975f445f258f0b7f1d9bd8e5e2a83/plugins/Capcom/plugin_mt_framework/Texts/Gmdv2.cs),
  [`GmdState.cs`](https://github.com/FanTranslatorsInternational/Kuriimu2/blob/6babcdc3562975f445f258f0b7f1d9bd8e5e2a83/plugins/Capcom/plugin_mt_framework/Texts/GmdState.cs)
  and [`GmdPlugin.cs`](https://github.com/FanTranslatorsInternational/Kuriimu2/blob/6babcdc3562975f445f258f0b7f1d9bd8e5e2a83/plugins/Capcom/plugin_mt_framework/Texts/GmdPlugin.cs)
  for section, label-pool and layout facts.
- [`GmdCharacterParser.cs`](https://github.com/FanTranslatorsInternational/Kuriimu2/blob/6babcdc3562975f445f258f0b7f1d9bd8e5e2a83/plugins/Capcom/plugin_mt_framework_preview/Texts/GmdCharacterParser.cs)
  for angle control delimiters: a nonempty body between `<` and `>`, without
  nested `<`; spaces separate its arguments. No command names or argument
  semantics are implemented here.
- The root [GPLv3 LICENSE.md](https://github.com/FanTranslatorsInternational/Kuriimu2/blob/6babcdc3562975f445f258f0b7f1d9bd8e5e2a83/LICENSE.md)
  was checked. These source files have no separate notice. That license covers
  the referenced implementation; no code was copied, translated, linked or
  vendored. No XOR key, transformation, command database or old ScriptNeko
  plugin was incorporated. This independently written implementation and owned
  synthetic fixtures are covered by the accompanying MIT license.

## Explicit accepted layout

Numbers are little-endian. The 40-byte header has `GMD\0`, version `0x10302`,
a uint32 language value, eight opaque bytes, then signed int32 label count,
section count, label-pool length, section-block length and name length. The
name and its NUL follow. Each 32-byte label record contains a section index,
two opaque uint32 hashes, four opaque padding bytes, and int64 pool offset and
link. A nonempty label directory has 256 int64 buckets (2048 bytes), followed
by the label pool and the final block of sequential NUL-terminated UTF-8
sections. All declared lengths must exactly consume the file.

The source calls this layout its mobile branch, but the local PC files match
it. The variant name describes the structure rather than guessing a platform
from that branch name. The 20-byte-record/32-bit-bucket layout, big-endian data,
other versions and trailing bytes are refused.

The reviewed source selects its plain branch when the last byte is NUL and
then returns the original subsection stream. This is a heuristic, not a
cryptographic identification flag. This codec additionally requires every
section terminator, section count, exact layout, label/bucket bound and strict
UTF-8 check to succeed on the original bytes. It never tries a key, detects a
key pair, reverses XOR or falls back to another encoding. Unknown or transformed
data that fails these conditions is refused.

Limits are 16 MiB per file, 100000 sections and 1 MiB per UTF-8 section. Labels
are unique by section index and all pool/link/bucket references are bounded.
ASCII binary control characters other than tab/CR/LF are refused. Cancellation
is checked during metadata, section and render work.

## Editable sections and preservation

Keys are the original section indices, for example `section-000042`; skipped
sections do not renumber later units. Blank and control-only sections remain
unchanged and produce an informational `non_dialogue` diagnostic. Unbalanced,
nested or empty angle markup is retained with `unsupported_markup` and no
editable unit. Recognized raw angle tokens must survive a translation exactly,
in the original order. Adding, removing, changing or reordering a control,
including introducing one into previously plain text, is rejected. Controls
are never executed. An explicit empty target removes visible dialogue while
retaining every raw control token and the physical NUL section. Its extracted
unit disappears, but later section keys remain stable. Other nonempty targets
must retain visible text as well as the controls.

The writer reparses its original snapshot and validates selected stable keys.
It preserves the header, name, labels, hashes, buckets, padding and unselected
sections byte for byte. Only changed UTF-8 sections and the header's section
byte length change. No-op and same-value translations return the original
bytes. No native game launch or font/runtime acceptance is asserted.

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -p test_rewrite_gmd.py -v
```

Synthetic tests cover layout/bounds, plain admission, source identity,
exact no-op, Unicode edits, unchanged metadata, stable keys and skipped units,
command injection/change/order, explicit empty targets through the public SDK
harness, invalid UTF-8/NUL, budgets, cancellation and
disabled plugin registration. No original assets or network are involved.

The local read-only check passed 121 loose files and 2832 sections: 2196
editable units (1489 without controls, 707 with protected controls), and 636
blank/control-only sections skipped. All same-value outputs were byte-identical;
no text was printed or copied into fixtures. Only metadata and aggregate results
were saved under excluded `.artifacts/game-plugin-rewrite-20261022/`. This
evidence covers those loose files, not GMD members inside archives or a complete
game scenario.
