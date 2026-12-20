# Danganronpa: Trigger Happy Havoc — fixed-byte LIN2 literal subset

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

This data-only SDK 2.20 recipe pins `vn_agar:wad` 1.0.0 and
`vn_agar:lin2-fixed-text` 1.1.0. It has no Python entrypoint or game contents.
Enable the independently implemented `vn_agar` package (1.2.0 or later).

The single exact fingerprinted source is `dr1_data_us.wad`, 1,306,210,055 bytes,
from the local Windows selection `413411/1312478`. The source rule
`Dr1/data/us/script/*.lin` matches 1871 direct WAD members; there is no nested
PAK traversal. Every selected LIN passed the explicit
`lin2-utf16-terminal-fixed-bytes-v1` variant and exact no-op. It includes 19,320
selected simple literal spans, 32,102 opaque rows and 291 empty tables. Those
spans are unclassified text, without dialogue/speaker inference. The host's
generic `dialogue` rule kind selects its text pipeline; it does not establish
the semantic role of each literal. Distribution and VNDB identity are
unverified, so no VNDB ID is guessed. Unknown sources fail the full WAD SHA-256.

Every target must have exactly the same UTF16 byte length as its selected span.
Boundary CR/LF remain outside the edit. Internal line breaks, CLT/other markup
and unknown syntax keep the whole row opaque. Targets cannot introduce controls
or markup. Prefix/bytecode, BOM, terminators, offsets, native file length and all
other spans stay fixed. Longer/shorter translations and relocation are refused.
The full instruction set is not interpreted; fixed offsets avoid assuming that
unknown instructions are relocatable.

The actual PluginManager lazy wrappers and current host workspace pipeline
imported all 1871 direct native documents, exported the complete WAD as an exact
no-op, applied one synthetic equal-byte literal replacement, and verified every
rebuilt member against its expected native bytes. The host changed exactly one
member. Its delta encode/decode reconstructed the edited WAD SHA-256 exactly;
the original installation WAD retained its full source SHA-256. The private
proof completed in 326.88 seconds and removed all temporary
native copies, documents, changed archives and delta payloads after checking the
task-owned cleanup path. Only format tokens, hashes, counts and booleans survive
in `.artifacts/game-plugin-rewrite-gry2-20261022/dr1-host-verification.json`.

This is a narrow text subset. Other WADs, PAK/PakText text, images, fonts, audio,
animation, internal controls, complete bytecode semantics and game runtime
acceptance are excluded. No executable was run, database/server changed,
installation file modified, original string published or upstream code copied.
See `vn_agar/README.md` for reviewed primary format-source provenance. This
original recipe uses MIT (LICENSE), separate from rights in game contents or
external format sources. Fingerprints confer no redistribution rights.
