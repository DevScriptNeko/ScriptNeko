# Editable-only compiled literal projection

`vn_renpy_container:rpyc-editable` version 1.0.0 is an additive Format API 1
facade. It accepts the same explicit dialect configurations as the unchanged
`vn_renpy_container:rpyc` parent. Native framing, inert instruction grammar,
literal roles and writer are unchanged. No new native format is inferred.

The full parent projection may contain `read_only_literal` units for inspection
and context. Format API 1 Unit has no editability flag, and ordinary managed
project import/AI selection uses every returned unit. Consequently this facade
returns only the parent units whose corresponding private span has
`editable=True`. Parent keys and order are retained, without renumbering.
Original native bytes and all diagnostics remain in the document. Hidden
literal instructions stay opaque and byte-exact rather than becoming ordinary
untranslated app entries. The full parent remains registered separately.

Render freshly parses the full parent and reconstructs the exact filtered
snapshot. Captured bounded builtin fields/configuration/targets authorize only
exposed keys. It delegates the admitted target map to the unchanged full
canonical writer, then rejects mutations to the caller snapshot. The physical
RPYC/RPY pair verifier still uses the full parent and requires its original
opaque instructions, inactive slot, source digest and unchanged RPY dependency.

This is deterministic import-policy filtering over already-qualified native
facts. Existing saved native proofs remain historical and retain their actual
positive/no-op/host scopes; no original game replay is implied. New owned tests
cover mixed editable/read-only snapshots, filesystem host/delta and disposable
managed app import/AI candidate enumeration. No core/Unit/DB/UI contract change,
script execution, unpickling, decompilation or provider call is required.

New facade implementation and documentation are original GPL-3.0-only. Original
MIT LICENSE and GPL COPYING.md are retained verbatim. Primary native dialect
and loader references remain in the existing format fact documents; this
facade adds no external implementation or game resource.
