# ADR 0023 — Consistent dialogue-read pages

Status: accepted, M04l, 25.09.2026.

## Problem

Document reads fetched up to 100000 entries without limit validation, search
queues stopped at 5000 results, and some responses read counts separately from
rows. Offsets alone can omit entries after concurrent data changes.

## Decision

One DialogueQueries service and transaction cover current ACLs, change clock,
count and page. Use explicit project_id/document_id and at most 500 records.
A snapshot token binds the data version and criteria. Subsequent pages require
the token; changes produce 409 and require restarting from the first page.

SQLite V10 adds a counter updated by triggers on every table affecting results.
It also protects writes not yet migrated from legacy code. Global invalidation
is conservative and deliberately simple: operations in another project may
require a refresh. No transaction or copy of a complete result remains open
between HTTP requests. Rollback includes data and counter.

Clients collect the complete file/filter/queue before accepting the result.
After one automatic restart, they expose a conflict instead of retrying forever.
Interactive search pagination offers explicit refresh.

## Alternatives and consequences

Offset/limit and total comparison alone cannot detect changes with the same row
count. An ID cursor neither preserves file/position order nor protects against
changes to criteria or earlier pages. Hashing complete results for every page
would reread the whole set. Snapshot caches/open transactions introduce lifecycle
and locking that a local host does not require.

The selected check does not provide historical reads. Under continuous
multi-user work, large sets may need retries. A project-scoped clock can be
introduced separately after measurements, retaining coverage of every write.
Client memory still depends on entry count; pagination bounds the HTTP response.

Old routes and eight facades are removed after caller migration. Data, IDs,
authors and text are not rewritten. Returning from V10 requires a compatible
code/DB backup. [Contract and tests](../development/DIALOGUE_QUERIES.md).
