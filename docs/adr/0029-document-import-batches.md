# ADR 0029 — Explicit import plans and batched synchronization

Status: accepted, M04aa, 25.09.2026.

## Problem

The folder-based API processed a whole project in one request. Import had a
durable plan and receipt, but clients did not protect decisions after a lost
acknowledgement. Plans did not validate languages or another baseline write,
and delayed refresh could reopen the previous file.

## Decision

DocumentImports uses existing DocumentTransfers through a port. The new API
binds operations to project ID and document ID; source_key discovers a source
without DB identity. Preview is POST because it persists a plan/document. Plan
ID identifies apply and binds immutable choices. The complete project/baseline
context is a precondition for new writes; current ACLs also apply to retries.

Sync includes up to 25 explicit sources, each with an independent result and
transaction. The browser controls the next batch and can stop the queue between
batches. Only new units are applied automatically. Concurrent or repeated sync
reads current state; identical results for a complete batch are not promised.

## Consequences

Small batches permit partial reports and stopping without pretending that
AbortController rolls back work. Parsing one file may still take a long time;
a durable background job would need separate checkpoint and ACL semantics.
Existing parser, history, TM and outbox are not duplicated. The new JSON structure
fits DB V11; old unbound plans require another preview. The client freezes
uncertain intent in tab memory and protects view generation.

[Contract and limitations](../development/DOCUMENT_IMPORTS.md).
