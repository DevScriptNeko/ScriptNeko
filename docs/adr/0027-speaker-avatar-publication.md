# ADR 0027 — Speaker identity and avatar publication

## Current reading — 2026-10-27

This records the original name-addressed avatar publication design. Current
`Speakers` maps source names to canonical character identities and returns their
portrait descriptors. Character portrait writes use revisions and operation
receipts, with bounded image decoding. The former last-upload-wins/no-receipt
description below is historical; use
[ADR 0054](0054-canonical-characters-and-reviewed-enrichment.md) and the current
[portrait contract](../development/SPEAKER_AVATARS.md).

Status: accepted, 25.09.2026 (M04y).

## Problem

Folder-based endpoints coupled HTTP to DB/storage. Speaker names in URL paths
made slashes, Unicode and reserved names difficult to handle. Checking
administrator authority before reading an upload did not protect against
permission changes during I/O.

## Decision

Speakers uses the durable project ID and SHA-256 of the exact speaker name,
consistent with existing file mapping. Names and files still have no separate
table; dialogue entries supply the list. Reads neither normalize names nor
migrate files. Old endpoints are removed without aliases.

The adapter prepares a bounded image outside the DB transaction. Before
os.replace, the service opens BEGIN IMMEDIATE and checks current administrator
authority, project and speaker existence. Publication does not change the DB;
rename is the file's commit point. Ending the transaction releases the lock
against permission changes. No fictitious DB+filesystem atomicity or second
image store is added.

## Consequences

Reads recheck access after I/O. Images are limited to 5 MiB and use
no-store/nosniff. Old v2 and unambiguous aliases remain readable. The last
successful replacement wins; there is no CAS or receipt. The file may have
been published even if the response was lost. A manual retry may replace a
newer upload; clients do not retry automatically. Process failure may leave
staging files, but the resolver does not serve them. A full image decoder and
physical-phone acceptance remain outside this stage.
[Contract](../development/SPEAKER_AVATARS.md).
