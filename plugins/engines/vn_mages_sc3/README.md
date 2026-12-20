# Explicit-map MAGES SC3 text

Independent SC3 string-table and literal-run adapter. Private release candidate with closed native qualification for the two exact local script archives described below. Not installed or enabled.

- Explicit format: `vn_mages_sc3:sc3`, version1.0.0, Format API1.
- Requires a local ordered Unicode charset and exact duplicate/PUA policies. No map is bundled or guessed. See the configuration below.
- Preserves the command region, every control/expression, old body bytes, gaps and trailers. Changed strings append at EOF; only selected index words and formerly empty EOF aliases relocate. Duplicate index aliases stay linked.
- PUA glyphs appear as protected `⟦SC3:XXXX⟧` native-code placeholders. Retain their ordered sequence. Unknown or unavailable glyphs are refused clearly. No automatic fullwidth, space or case conversion.
- Literal-run keys use original minimum alias slot and control ordinal. Speakers and gender stay unknown; the adapter does not invent character identities from arbitrary strings.
- Does not execute games, expressions or commands; no MES, keys, filters, protective transforms, fonts or font patching. Native structural round trips do not certify game runtime or visual rendering.

Configuration keys:

```json
{
  "variant": "sc3-explicit-charset-append-v1",
  "charset": "<explicit ordered local Unicode characters>",
  "duplicate_policy": "last-code-v1",
  "pua_policy": "opaque-native-code-v1"
}
```

Charset position0 represents native code0x8000. Equal targets keep original bytes even when Unicode assignments are duplicated. Changes use the declared last-code policy. The charset must contain only valid non-control Unicode scalars, at most32,512 entries and64,000 UTF-8 bytes; PUA scalars are retained as opaque native codes. Unsupported characters require a different explicitly qualified map/font workflow.

Original implementation: GPL-3.0-only. Format facts reference CommitteeOfZero/sc3tools commit2945fe1a65e9e69c9c39eabcf729fd3895c4998f. Required reference notices are retained; no external implementation, game scripts, font artwork or character-map data is bundled. External map provenance and runtime applicability need separate review.

Native evidence: 211 genuine public archive/text reads and empty/equal no-ops; 71,696 literal runs, 199 longer edits and 12 unitless native files. Two representative two-script ordinary filesystem-host edit/fresh/delta cases passed. Source full SHA/API/stat closed. This is structural/native-format evidence, not game runtime certification.

The explicit `sc3-explicit-charset-speakers-v1` variant preserves the leading
native NameStart/literal/LineStart prefix and assigns its decoded name only to
the following text runs in that same string. The original append-only variant
retains its original projection. The token meanings were checked against the
pinned CommitteeOfZero sc3tools source cited above.
