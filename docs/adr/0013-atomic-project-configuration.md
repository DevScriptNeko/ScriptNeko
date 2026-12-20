# ADR 0013 — Atomic project configuration

## Current reading — 2026-10-27

The aggregate revision and conditional write decision remain. The V2 aggregate
and continuous-seed discussion below is migration history. Current
`ProjectConfiguration` requires aggregate version 3, containing prompt,
characters and story context; the shared language-pair glossary has its own
service. Use [PROJECT_CONFIGURATION](../development/PROJECT_CONFIGURATION.md)
and [ADR 0054](0054-canonical-characters-and-reviewed-enrichment.md) for current
context and character identity behavior.

Status: accepted, 24.09.2026. Scope: M03d, local/team.

K05b update, 01.10.2026: continuous seed reads and the archive inside the active
aggregate were superseded by a one-time
[context migration](../development/CONTEXT_MIGRATION.md). Active aggregates are
version 2; SQLite V24 stores migration evidence separately. The original
rationale follows.

## Problem

Metadata, prompts, glossary and characters were written to separate files
without a shared transaction. Failure could leave partial settings, and a
second form could overwrite newer changes. The translator read these elements
independently.

## Decision

ProjectConfiguration owns configuration writes. Prompts, characters and
language-pair dictionaries join recipes, provider, languages and preset in a
versioned `_configuration` inside the existing SQLite metadata JSON. One
transaction checks the current role, compares the revision and commits the whole
aggregate. Use the existing store rather than a multifile transaction protocol.
No tables are added because these data form a small configuration aggregate
without a need to search its individual rows independently.

The revision is a content hash. It detects an overwrite of different
configuration without recording event history/ABA. An identical retry with the
same target content succeeds. A 409 preserves the draft; rereading is explicit.
The translator composes each provider request from one snapshot.

## Migration and consequences

Prompt/CSV files provide initial values until the first write; they are neither
removed nor updated. Dictionaries are adopted separately for each pair. An
unknown object version blocks the operation. Editing old files manually after
adoption does not change configuration; users import CSV through the form.
Backup and downgrade must include the DB, files and compatible code. File reads
before adoption are not atomic with external processes.

The three superseded project routes are removed; all their callers use Projects
API v1 by ID. There are no aliases. Plugin SDK, theme DOM and DDL versions are
unchanged. Merging the translator dictionary with the editor dictionary is not
part of this decision. Details, limitations and evidence:
[PROJECT_CONFIGURATION](../development/PROJECT_CONFIGURATION.md).
