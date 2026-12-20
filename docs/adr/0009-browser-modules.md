# ADR 0009: HTTP boundary and browser modules

## Current reading — 2026-10-27

The HTTP client, controller/draft ownership and explicit module boundaries
remain. Theme API 3 compatibility described below belongs to the E08 checkpoint.
The current appearance registry accepts Web API 4, with optional DOM contract 2;
follow [APPEARANCE](../APPEARANCE.md) for present package compatibility.

Status: accepted in E08, 20.09.2026.

## Problem

The editor contained more than 5,000 lines of JavaScript inside Jinja. Each view
interpreted HTTP differently, and constructing a network error could invalidate
an uncertain receipt. Changing dialogues did not protect every panel against
late results. External authors need an entry point that does not depend on
parsing that template or copying private state.

## Decision

- One testable HTTP client provides JSON/result and raw Response adapters.
  Timeout/abort does not mean rollback. Request ID and operation ID are distinct.
- JSON bootstrap is separate from executable code. Page logic and module factories
  belong to host static assets; Neko still owns presentation.
- DialogueController owns selection, debounce and response validity. EditDrafts
  owns revisions, receipts and drafts. Views do not create a second state source.
- Tasks, comments/history, glossary, suggestions and settings receive explicit
  dependencies. Global-state mutation is reduced gradually, retaining names used
  by existing inline handlers in API 3 themes.
- Shared modal/form/select behavior needs no custom framework. Mobile uses one
  focus/inert coordinator for the existing drawers.
- ScriptNeko SDK is the public extension API. Host controllers and historical
  handler names do not become SDK APIs merely by moving into separate files.

## Consequences and compatibility

No bundler is required when starting the server. Scripts have an explicit load
order; factories do not request data during import. The old `script.js`,
`script2.js`, `editor.js` and `advanced_features.js` entry points and
`templates/runtime` wrappers remain. E08 does not require theme migration.

The legacy fetch/form bridge is a named API 3 adapter. It supplies CSRF and
request ID while leaving Response and upload/download length under the existing
view's control. New code uses request/result. Removing the bridge requires a
new theme-contract version, migration of all calls and compatibility tests.
The remaining entry-point panels can be separated by function without rewriting
the application into a framework or changing URLs in bulk.

No data-schema change is introduced. Verification covers Node, real HTTP and
Chromium with fixtures. The native Windows renderer, games and distribution
have separate stages.
