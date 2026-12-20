# ADR 0030 — Durable chat commands and explicit read boundaries

- Status: accepted
- Date: 2026-09-26
- Scope: M04ab

## Context

DM exists in the database without a project, while groups belong to projects.
Old endpoints combined SQL, rules and event emission. History GET marked an
entire conversation read, so racing with a new message could hide unseen
content. Missing receipts risked duplicates after lost responses, and group
updates did not detect concurrent writes.

## Decision

Introduce Chat, a repository/unit of work and session-based HTTP v1. Preserve
global DMs and project-owned groups. GET has no side effects; history uses
bounded keyset pages, and PUT read-state monotonically commits a specific ID
boundary. Groups have revisions; names and membership change in one transaction.
The creator remains a member.

Send/create/update/delete save receipts and outbox records in the same
transaction. Replay requires current authorization. Events are repeatable
notifications, while GET is the source of truth. Queue delivery and existing
sockets independently recheck current access/membership. No broker or separate
service is added.

SQLite V12 preserves history and adds only revisions, receipts and outbox.
Clients retain unresolved commands in sessionStorage and offer explicit retry;
they do not create a second ID for the same intent. Old entry points are removed
without aliases, as the owner decided.

## Consequences

Write consistency and repeatable commands do not guarantee delivery to a
disconnected client or exactly-once event emission. Reconnect reads current
state, and the UI deduplicates IDs. Receipt/outbox retention belongs to the DB;
manual deletion violates guarantees. SessionStorage is tab-scoped; unsent drafts
are memory-only. Group/contact lists remain unpaginated; history has bounded
pages. Physical mobile devices and heavy load need separate acceptance.
Details: [chat contract](../development/CHAT.md).
