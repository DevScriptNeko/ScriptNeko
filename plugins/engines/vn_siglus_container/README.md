# Siglus: opaque Scene directory transport

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

Own package **1.0.0**, SDK **2.20**, disabled by default. It registers only
`vn_siglus_container:scene-opaque` **1.0.0**, configuration
`{"variant":"siglus-scene-header92-opaque-v1"}`.

This is a foundation for native format work: bounded metadata inspection,
stable scene ordinals, stored-byte member reads and exact archive no-op.
Member names end in `.scene-raw`; bytes are not decrypted or decompressed.
Empty/equal replacement streams preserve the full original archive, including
gaps and suffixes. Different replacements fail before output is written.
The `can_write` capability describes that restricted rebuild operation.

No dialogue format or game profile is registered. This package does not
enable translating Siglus scripts, expose keys, query a key database, read
EXEs/Gameexe, change flags, execute game code or bypass protections. Both
supported secondary-flag values are retained as opaque metadata; neither
grants plaintext access. Additional scene transformations remain unqualified.

The independent code uses only the public ScriptNeko SDK. Accepted metadata
is strict UTF-16LE with portable names, consistent counts, bounded ordered
tables and nonoverlapping stored member extents. Original property/command
record bytes are preserved without interpreting their internal fields.
Canonical typed snapshots are privately captured before cancellation hooks.
Input/output aliases, unsafe names, unknown keys, malformed streams and
changes to source metadata are refused. Host-owned source streams must be
immutable; this is not a file-lock implementation or Python sandbox.

Budgets: 16 GiB source, 32 MiB metadata, 100000 records per table, 256 MiB
per stored member, 4096 UTF-16 code units per metadata name and 65536-byte
I/O blocks. Other headers, signed-negative addressing and unsupported flags
are rejected. Local transport tests do not certify a game runtime.

See [SCENE_OPAQUE_FORMAT_FACTS](SCENE_OPAQUE_FORMAT_FACTS.md) for primary
pins, license findings, precise constraints and the deliberately restricted
rebuild. No foreign implementation, original game data, fonts or secret
material are included. The MIT license covers this original code and owned
tests, not game resources or permissions to distribute modified games.

Qualification on 2026-10-23: owned synthetic SDK and adversarial tests, plus
local raw transport checks of 168 SceneEN members and 33 SceneES members.
All 201 stored spans matched independent addressed hash reads. Both complete
archives passed empty and three-selected-equal no-op SHA checks. Source
SHA/stat stayed exact; results used bounded hash-only sinks, with no saved
payload files, text/pixel decoding, EXE access or game execution. This proves
transport and preservation only. The archive flag was not altered.
