# ADR 0006 — Format snapshots, project languages and reviewed imports

Date: 12.09.2026. Status: accepted (E05).

## Problem

The central parser dispatcher mixed reading, mutation and writing. Some errors
became empty results; ZIP export could omit a file or replace an empty target
with source text. Sources/output could diverge from DB revisions. A fixed EN→PL
prompt and memory without an explicit language pair prevented safe use of other
languages.

## Decision

1. Format API 1 is an application-local registry. Parsers/renderers operate on
   bytes and snapshots; I/O and atomic replacement belong to the file adapter.
   A V1 recipe chooses the parser and its selectors. An unknown variant requires
   an adapter or explicit selection; import does not resolve ambiguity by scoring.
2. Source/target locales and prompt rules belong to the project. Keep the old
   preset for migrated en→pl projects; new projects are neutral. Do not change
   the languages of dialogues already imported. TM/glossary and provider requests
   carry the language pair.
3. An import plan binds the actor, file/recipe hashes and DB revisions. Apply
   rechecks everything and delegates edits to E04 in the same transaction.
   An approved keep does not recur on every sync; users can reopen the full preview.
4. Export creates an immutable artifact and text provenance map. A full download
   uses the DB; automatic partial projection preserves other output values.
   Failure never replaces a valid file with an incomplete result.

## Consequences

More small modules replace two large parsers and reduce dependencies. Round-trip
guarantees cover the semantics of foreign data, IDs and the format's contract,
not identical JSON/XML/CSV typography after editing. Strict errors may expose
damaged files that were previously skipped silently. Code and data-dir stay
local; multiprocess writes and distributed file–DB transactions are outside
the profile. Retention belongs to E06/E10, and a public plugin capability for
registering formats belongs to E07. The existence of FormatRegistry alone does
not complete these boundaries.

Contract, author example and limitations: [FORMATS](../development/FORMATS.md).
