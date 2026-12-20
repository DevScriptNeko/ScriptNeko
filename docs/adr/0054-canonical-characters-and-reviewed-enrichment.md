# ADR 0054: canonical characters and reviewed project enrichment

Date: 2026-10-08. Status: accepted.

## Problem

Names in dialogue files identify source speakers, not people. Name-owned image
files and name-only character rows cannot safely support alternate spellings,
external catalogues, collaborative imports or conditional image changes.
Plugins also need to import several resources without partial persistence.

## Decision

The host owns one Character model, in `_configuration` version 3. Each character
has a stable local ID, display name, grammatical hint, approved description,
aliases, exact source-speaker mappings and generic external references. The
approved `story_context` is distinct from presentation-only project information.
Every source speaker belongs to at most one character; an empty speaker can map
to the narrator. Display names and aliases can collide and do not infer mappings.

Portraits are SQLite blobs owned by project/character IDs. Their monotonic version,
content and operation receipt are committed together. Deleting a character
tombstones its portrait rather than resetting the clock. The former source-name
avatar API is removed. Original filesystem assets are retained migration evidence.

Migration 36 upgrades existing version-2 rows transactionally and preserves
duplicate names. Ambiguous mappings remain unassigned with a durable report. The
bootstrap bridge decodes previous speaker images before a write transaction,
preserves existing canonical decisions, creates explicit image-owner characters
when necessary, and records a once-only per-project adoption marker.

The public enrichment service accepts a source-neutral, selected proposal. It
validates images before taking a write lock and stages a bound preview in core
SQLite. A preview belongs to one actor, project and plugin, expires after 24 hours,
and binds the context clock, cover and portrait versions. Apply requires that
preview and a stable operation ID. Configuration, glossary, image blobs, source
provenance and receipts publish in one transaction; callbacks and network never
run inside it. Receipt replay survives lost acknowledgement and staging cleanup.

Refreshes compare the previous imported values with current local values. Local
edits, including deliberate clearing, remain intact; explicit replacement is a
reviewed selection. Imports never delete missing upstream characters. Context
revisions include a monotonic clock for metadata and provenance changes, so
edit/restore and source-only imports cannot revive a stale import preview.
Every provenance commit advances the clock in the same SQLite transaction,
including an import that preserves all core values because of a conflict.

Aliases and speaker mappings keep separate source, source-owned and approved
lists in their baseline. Initial merging retains local entries without claiming
them. Refreshes remove only unchanged entries owned by that source, preserving
entries owned by other sources. Any local change to the approved list, including
clearing it, requires explicit replacement before the source can update it.
Explicit replacement replaces the full list and records the source's ownership.

## Consequences

Providers such as VNDB own transport, source-specific normalization and cache.
The host has no provider-specific columns or private plugin dependencies. Approved
context remains useful when its source plugin is disabled. All host clients and
SDK contracts use the same model; old rows and routes are not compatibility APIs.

Core SQLite is larger because images and bounded temporary previews live there.
Images are limited to 5 MiB each, an import to 32 MiB, pending image staging to
128 MiB per actor/512 MiB globally, and pending previews to 20 per actor. Expired
staging is cleaned when preparing another preview; completed staging is deleted
inside the successful application transaction. Backups must include the database.

## Verification

`test_project_enrichment.py` checks actor/source binding, conditional concurrent
writes, rollback, lost acknowledgement, repeat imports, local edits/clearing,
existing-target list ownership, shared source contributions, source-only CAS,
provenance ABA, portrait tombstones and duplicate/narrator migration using disposable databases
and locally generated images. `test_speaker_avatars.py` checks the canonical HTTP
surface, ACL, revoked access, CSRF, multipart validation and removed old routes.
