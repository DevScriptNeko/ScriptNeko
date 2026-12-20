# ADR 0037 — Conditional recipe writes in an atomic record

Status: accepted, 26.09.2026, M04ah.2.

K02b update, 01.10.2026: historical adoption during normal reads
was replaced by a [startup migration to the single V2 format](../development/RECIPE_STORAGE_MIGRATION.md).
The CAS, receipt and tombstone rules remain.

## Problem

The recipe file was atomic, but update/delete had no revisions. A second form
could overwrite fresh changes, and a lost response left the write outcome unresolved.
TemplateManager's separate scan and the independent RecipeStore used different validation.

## Decision

[Recipes/v1](../development/RECIPES.md) separates transport, authorization/validation
and the file adapter. One store per instance supplies the catalog and runtime parsers.
The recipe, sample, random revision and latest receipt form one atomically published
record. Deletion leaves a content-free tombstone. The create ID history protects
against delayed recreation. CAS applies to every update/delete; create
requires the absence of a live object. The latest receipt can replay the result after a restart;
commands superseded by a later mutation produce a conflict. There is no force overwrite.

We do not add a second source of truth in SQLite or a transaction spanning two
files. Existing plain JSON and sidecars are read without writes, and the first
update adopts them into the new record. The storage envelope does not leak into
the recipe export for authors. Old endpoints are removed after consumers migrate.

## Consequences

A bounded scan and validation can explicitly reject a damaged/oversized catalog,
rather than suppressing the error or returning partial results. Tombstones consume space;
they are neither an indefinite archive of all results nor an erasure guarantee.
We do not delete historical sidecars as a second effect of an atomic write.
File operations are serialized within the instance; the launcher excludes a second process.
We do not guarantee consistency with a concurrent manual editor or a power failure;
offline changes require a backup and a stopped server.
