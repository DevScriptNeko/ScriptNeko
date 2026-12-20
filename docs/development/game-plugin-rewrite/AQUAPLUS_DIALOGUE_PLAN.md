# AQUAPLUS BIN: independent dialogue qualification plan

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Date: **23 October 2026**. Scope: `D:/Gry3/1149551/6086398` and `D:/Gry3/1151451/6150670`. This plan does not declare dialogue support.

1. Verify the public CSTS/STSC/DBD author sources, exact commit, notices and license scope before implementation. Do not adapt old ScriptNeko implementations.
2. Use only the admitted independent clear-SDAT reader. Identify non-font BIN records through index metadata, never extension-based dialogue guesses. Rejected archives remain rejected.
3. Limit the initial census to 64 header bytes per record, counters, sizes and name hashes. Record full physical-source SHA/stat values before and after; save no game prose or payloads.
4. Stop at unknown transforms. Do not reverse XOR, encryption or protection, seek keys or execute EXEs. Unknown does not automatically mean protected or corrupt.
5. Admit further bounded reads only for proven structures. Never infer string/instruction boundaries from pointer-like values or UTF-8 candidates; fixed length does not prove dialogue semantics.
6. Implement an independent narrow adapter only with a complete proven variant, canonical snapshot, alias/control checks and exact no-op. Without relocation, writing needs separate fixed-span proof. Otherwise expose bounded metadata diagnostics only, without dialogue registration or editing promises.
7. Generated tests cover little-/big-endian headers, truncation, wrong magic, limits, cancellation, types and reports without prose. Adapters additionally need no-op, edits, controls, aliases and bad-reference cases.
8. Report the census separately from actual support. Originals remain identical; publish no assets, patches, EXEs or fonts.

Private evidence: `.artifacts/game-plugin-rewrite-gry3-followup-20261023/aquaplus-dialogue/`. Registration/profile integration belongs to the main work. See [recorded findings](AQUAPLUS_DIALOGUE_FACTS.md).
