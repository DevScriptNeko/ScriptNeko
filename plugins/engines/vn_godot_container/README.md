# Godot — exact plain PCK and loader-first color textures

Disabled independent GPL-3.0-only provider. Enable explicitly after review.
SDK 2.23 or later is required for bounded archive-batch transactions. Package
1.1.0, archive wire 1.2.0 and image wire 1.0.0 are separate identities.

## Plain archive transport

`vn_godot_container:pck` accepts the explicit standalone editor16 Godot 4.1.4
plain PCK v2 variants. `pck-v2-godot-4.1.4-editor16-plain-v1` uses bounded
`projection_suffixes`; the `-exact-v1` counterpart uses `projection_names`.
The unchanged reader/writer validates the full directory, source freshness,
names, flags, extents, checksums and padding. Encrypted or embedded packs and
unknown layout/flags refuse. No runtime, keys or activation are accessed.

Unchanged output is byte exact. Changed payloads append after the original
body; only typed directory offsets, sizes and MD5 fields are updated. Unknown
resources stay opaque. The optional batch reader prehashes and verifies every
requested body and closes source/member identities after callbacks. Consumer
effects stay provisional until the complete transaction succeeds. Ordinary
single-member access remains available with repeated metadata cost.

## Distinct loader-first image contract

`vn_godot_container:gst2-loader-first-mip-views` requires explicit variant
`gst2-rgb8-rgba8-loader-first-per-level-mips-v1`. Every declared PNG/WebP level
is completely decoded and framed before a view policy is chosen. STREAM must
be disabled so mip0 is the engine's first loaded level. Descriptor 4 remains
strict native RGB with opaque pixels. Descriptor 5 uses the first actual
native channel format: first RGBA permits RGB children promoted to opaque
RGBA; first RGB requires every decoded level already opaque. Genuine alpha
loss, unsupported modes, unknown metadata and excess resource sizes refuse.

Compatible color-box chains expose established base/spatial views; other
valid chains expose each mip independently. The box policy is an explicitly
verified representability rule, not an assertion of every game's filter.
Every first/per-level native storage channel is captured and preserved on
export. Selected or derived RGB targets must remain opaque. A channel-vector,
view-policy or frame-set change refuses with `nonrepresentable`. Independent
edits preserve every unselected encoded mip byte for byte. All rebuilt
selected/unselected effective pixels, native metadata and fresh frames are
verified before success. Arbitrary lossy or alpha-changing edits are not
promised.

## Evidence and limits

The exact Until Then graphics profile joins 54,934 historical accepted WebP
resources / 54,951 views through a separately reviewed conditional source,
guard and STREAM-false theorem, plus 335 actual new-CID native resources /
2,795 views. All 335 have positive exact-pixel native edit/fresh proofs. This
is 55,269 qualified CTEX resources / 57,746 views; 68 exact literal exclusions
remain opaque. It is not a new actual 54,934-body replay, proof that every
possible target is representable, a whole-gallery filesystem host run, a
complete game translation or a game runtime test. Actual ordinary host/delta
evidence is bounded to its historical and owned cases. No game resources or
dialogue are shipped. Compiled Ink/scenario localization is excluded.

The implementation is original ScriptNeko GPL code based on primary MIT Godot
format facts. No external implementation, game assets, font artwork or keys
are included. See FORMAT-FACTS.md. Public source licenses do not settle every
game-specific modding or patch-distribution right; review those separately.
