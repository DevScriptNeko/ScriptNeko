# ADR 0034 — Explicit preparation and canonical review reads

Status: accepted, 26.09.2026. Scope: M04af.

## Problem

Legacy POST /review/get_data combined source/output parsing, new-entry adoption
and unlimited complete reads. Moving reads alone would lose output-file
adoption. Duplicating the importer would create a second mechanism for
conflicts, format, history and plugin validators.

## Decision

ReviewDocuments coordinates a separate preparation POST and a pure GET by
project/document ID. Preparation uses DocumentTransfers and EditService,
automatically adding only new units while retaining and exposing differences
in existing entries. Optional explicit recipe selection persists in the shared
baseline. The review surface requires membership after I/O and during apply.

Reads use bounded pagination and a snapshot of canonical revisions/metadata,
without retaining historical page copies. The UI displays only complete sets;
page conflicts require reload and preserve drafts. The existing
write/CAS/sessionStorage controller still owns unsaved changes.

## Consequences

No new parser, DB schema, broker or alternative target-write path is added.
Removed legacy HTTP has no alias. Retrying preparation recalculates rather
than replays an identical added count. A commit may survive a lost response,
closed view or later revocation. Limits, formats and full-table/metadata costs
are explicit. DOM virtualization, external file locks and the recipe wizard's
source browser are outside this decision.

[Contract and boundaries](../development/REVIEW_DOCUMENTS.md).
