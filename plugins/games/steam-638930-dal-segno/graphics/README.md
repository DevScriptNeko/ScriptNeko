# D.S. -Dal Segno-: CRXG graphics

Disabled GPL-3.0-only data recipe for SDK2.20 or later. Requires the independent
`vn_circus_crx:crxg`1.1.0 image wire version (provider package1.2.0) and
`vn_circus_crx:loose`1.0.0 archive codec.

The recipe selects exactly891 native graphics and891 spatial views.
Every case-sensitive relative source name is bound to a complete SHA256. Sources
with different bytes are not assumed compatible. No source assets are included.
Local platform, store and release edition remain unauthenticated.

Original/equal output is byte exact. Positive native output preserves geometry,
descriptor/palette/opaque records and all untouched RGBA pixels. Indexed targets
must use existing opaque palette colours: new colours or transparency raise a
typed nonrepresentable error. No quantization or guessed auxiliary semantics.

The graphics corpus is verified with exact source closures and representative
native edits. Ordinary import/noop/edit/fresh/shared-delta proof uses a bounded
three-source subset; it is not a whole-title filesystem-host run. The game itself
is not executed, so complete opaque-record runtime semantics remain unproved.
MES/CRM scripts, font replacement, audio and unknown variants are outside scope.

Optional title association: [VNDB v17742](https://vndb.org/v17742). This factual
association does not authenticate the user's local store or edition. No artwork,
dialogue, keys, external decoder or executable entrypoint is distributed.
